import hashlib
import json
import sqlite3
import uuid
from contextlib import asynccontextmanager
from datetime import date
from typing import Literal

from fastapi import FastAPI, File, HTTPException, UploadFile, Query,Depends,Request
from fastapi.responses import FileResponse,Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, field_validator

from src.config import ROOT, MODELS, REPORTS, CATEGORIES
from src.classification import Classifier
from src.receipts import parse_receipt, extract_text
from src.store import initialize, connect, all_expenses, save_feedback,save_receipt_alias
from src.receipt_roles import line_role
from src.anomaly import detect
from src.analytics import summary
from src.assistant import answer, assistant_configuration
from src.auth import router as auth_router,current_user

classifier = None


@asynccontextmanager
async def lifespan(app):
    global classifier
    initialize()
    if not (MODELS / "classifier.joblib").exists():
        from scripts.train import train
        train()
    classifier = Classifier()
    if classifier.bundle.get("version", 1) < 2:
        from scripts.train import train
        train()
        classifier.reload()
    yield


app = FastAPI(title="FinTrack AI", version="1.0.0", lifespan=lifespan)
app.include_router(auth_router)


@app.middleware('http')
async def private_responses(request:Request,call_next):
    response=await call_next(request)
    if request.url.path.startswith('/api/'):
        response.headers['Cache-Control']='no-store'
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='same-origin'
    return response


class ClassificationInput(BaseModel):
    description: str = Field(min_length=2, max_length=500)
    engine: Literal["classical", "lora"] = "classical"
    merchant: str = Field(default='',max_length=200)
    document_type: Literal['unknown','restaurant']='unknown'


class TextReceipt(BaseModel):
    text: str = Field(min_length=5, max_length=100000)


class Item(BaseModel):
    description: str = Field(min_length=2, max_length=500)
    amount_cents: int = Field(gt=0, le=10000000000, strict=True)
    category: str
    user_corrected: bool = False
    raw_description: str | None = Field(default=None,min_length=2,max_length=500)

    @field_validator("category")
    @classmethod
    def known_category(cls, value):
        if value not in CATEGORIES:
            raise ValueError("Geçersiz kategori")
        return value


class ConfirmReceipt(BaseModel):
    merchant: str = Field(min_length=1, max_length=200)
    date: date
    text: str = Field(default="", max_length=100000)
    items: list[Item] = Field(min_length=1, max_length=300)
    document_total_cents: int | None = Field(default=None, ge=0, le=10000000000)
    accept_mismatch: bool = False
    remember_product_names: bool = False
    document_type: Literal['unknown','restaurant']='unknown'


class Question(BaseModel):
    question: str = Field(min_length=3, max_length=1500)


class CategoryCorrection(BaseModel):
    category: str

    @field_validator("category")
    @classmethod
    def known_category(cls,value):
        if value not in CATEGORIES:
            raise ValueError("Geçersiz kategori")
        return value


@app.get("/api/health")
def health():
    import os
    from src.ocr_backends import selected_engine
    provider, ready = assistant_configuration()
    return {"status": "ok", "ocr_backend":selected_engine(), "classifier": classifier.bundle["name"] if classifier else None, "assistant_provider": provider if ready else "local", "openai_enabled": provider == "openai" and ready, "gemini_enabled": provider == "gemini" and ready, "rag_backend": os.getenv("RAG_BACKEND", "tfidf"), "lora_available": (MODELS / "lora/adapter_config.json").exists()}


@app.get("/api/categories")
def categories(user=Depends(current_user)):
    return CATEGORIES


@app.post("/api/classify")
def classify(body: ClassificationInput,user=Depends(current_user)):
    if body.engine == "lora":
        try:
            from src.finetuned import predict
            return predict(body.description)
        except (ImportError, OSError, ValueError) as exc:
            raise HTTPException(503, "LoRA modeli hazır değil. ML imajında önce fine-tuning çalıştırın.") from exc
    return classifier.predict(body.description,merchant=body.merchant,document_type=body.document_type,user_id=user['id'])


def preview(text,layout_issues=None,user_id=None):
    result = parse_receipt(text,layout_issues=layout_issues)
    ordered=list(zip(result['item_line_indices'],result['items']))
    # Fiyatı eşleşmeyen satırlar tanılama bilgisinde kalır; otomatik ürün değildir.
    result['items']=[item for index,item in sorted(ordered,key=lambda pair:pair[0])]
    for item in result["items"]:
        amount_reason=item.get('reason') if item.get('needs_amount_review') else None
        item.update(classifier.predict(item["description"],merchant=result['merchant'],document_type=result['document_type'],user_id=user_id))
        if amount_reason:item['reason']=amount_reason+' '+item.get('reason','')
    return result


@app.patch("/api/expenses/{expense_id}/category")
def correct_category(expense_id: int, body: CategoryCorrection,user=Depends(current_user)):
    # Açıklama/tutar istemciden değiştirilmez; yalnızca kayıtlı kalemin kategorisi.
    with connect() as db:
        item = db.execute("SELECT e.*,d.date FROM expenses e JOIN documents d ON d.id=e.document_id WHERE e.id=? AND d.user_id=?",(expense_id,user['id'])).fetchone()
        if not item:
            raise HTTPException(404,"Harcama bulunamadı.")
        history = [r[0] for r in db.execute("SELECT e.amount_cents FROM expenses e JOIN documents d ON d.id=e.document_id WHERE e.category=? AND d.date<=? AND e.document_id<>? AND d.user_id=?",(body.category,item["date"],item["document_id"],user['id']))]
        anomaly = detect(item["amount_cents"],history)
        db.execute("UPDATE expenses SET category=?,confidence=NULL,corrected=1,anomaly=? WHERE id=?",(body.category,json.dumps(anomaly,ensure_ascii=False),expense_id))
        save_feedback(db,item["description"],body.category,user_id=user['id'])
    return {"id":expense_id,"category":body.category}


@app.post("/api/receipts/preview-text")
def preview_text(body: TextReceipt,user=Depends(current_user)):
    return preview(body.text,user_id=user['id'])


@app.post("/api/receipts/preview")
def preview_file(file: UploadFile = File(...), ocr_engine: Literal['paddleocr','tesseract'] | None = Query(default=None),
                 retry_regions:bool | None=Query(default=None),ocr_profile:Literal['auto','base','adapted'] | None=Query(default=None),user=Depends(current_user)):
    content = file.file.read(12 * 1024 * 1024 + 1)
    if len(content) > 12 * 1024 * 1024:
        raise HTTPException(413, "Dosya en fazla 12 MB olabilir.")
    try:
        from src.receipts import extract_document
        document = extract_document(content, file.filename or "",ocr_engine,retry_regions=retry_regions,profile=ocr_profile)
        text = document["text"]
        if len(text) > 100000:
            raise ValueError("Belgeden çok fazla metin çıkarıldı.")
        result = preview(text,(document.get('ocr') or {}).get('layout_issues'),user_id=user['id'])
        result["ocr"] = document.get("ocr")
        result['source_sha256']=hashlib.sha256(content).hexdigest()
        result['source_filename']=file.filename or ''
        result["warnings"].extend(document.get("warnings",[]))
        return result
    except (ValueError, UnicodeError, RuntimeError, OSError) as exc:
        raise HTTPException(422, f"Belge okunamadı: {str(exc)[:250]}") from exc


@app.post("/api/receipts/confirm", status_code=201)
def confirm(body: ConfirmReceipt,user=Depends(current_user)):
    for item in body.items:
        if body.text.strip() and line_role(item.description)[0] in {'payment','subtotal','total','discount','tax','quantity','header'}:
            raise HTTPException(422,'Belge bilgileri, ödeme, toplam, indirim ve vergi satırları ürün olarak kaydedilemez.')
    document_type=parse_receipt(body.text)['document_type'] if body.text.strip() else body.document_type
    total = sum(i.amount_cents for i in body.items)
    if body.document_total_cents is not None and total != body.document_total_cents and not body.accept_mismatch:
        raise HTTPException(422, "Belge toplamı ve kalem toplamı farklı. Tutarları düzeltin veya farkı açıkça onaylayın.")
    fingerprint = hashlib.sha256(body.text.strip().encode()).hexdigest() if body.text.strip() else str(uuid.uuid4())
    try:
        with connect() as db:
            doc_id = db.execute("INSERT INTO documents(user_id,fingerprint,merchant,date,text) VALUES(?,?,?,?,?)", (user['id'],fingerprint, body.merchant, body.date.isoformat(), body.text or "\n".join(f"{i.description}: {i.amount_cents/100:.2f} TL" for i in body.items))).lastrowid
            for item in body.items:
                prediction = classifier.predict(item.description,merchant=body.merchant,document_type=document_type,user_id=user['id'])
                # Bu belgenin kalemleri geçmişe katılmaz; gelecek tarihli kayıtlar da kullanılmaz.
                history = [r[0] for r in db.execute("SELECT e.amount_cents FROM expenses e JOIN documents d ON d.id=e.document_id WHERE e.category=? AND d.date<=? AND d.id<>? AND d.user_id=?", (item.category, body.date.isoformat(), doc_id,user['id']))]
                anomaly = detect(item.amount_cents, history)
                db.execute("INSERT INTO expenses(document_id,description,amount_cents,category,confidence,corrected,anomaly) VALUES(?,?,?,?,?,?,?)", (doc_id, item.description, item.amount_cents, item.category, prediction["confidence"], int(item.user_corrected or prediction["category"] != item.category), json.dumps(anomaly, ensure_ascii=False)))
                if body.remember_product_names and (item.user_corrected or (item.raw_description and item.raw_description!=item.description)):
                    save_receipt_alias(db,item.raw_description or item.description,item.description,item.category,body.merchant,document_type,user_id=user['id'])
    except sqlite3.IntegrityError as exc:
        raise HTTPException(409, "Bu belge metni daha önce kaydedilmiş.") from exc
    return {"document_id": doc_id, "total_cents": total, "items": len(body.items)}


@app.get('/api/training-data/export')
def export_training_aliases(user=Depends(current_user)):
    with connect() as db:
        rows=db.execute('SELECT * FROM receipt_alias_feedback WHERE user_id=? ORDER BY merchant_key,alias_key',(user['id'],)).fetchall()
    records=[{'schema_version':1,'source':'user_confirmed_alias','merchant':r['merchant_key'],'document_type':r['document_type'],
              'raw_description':r['raw_description'],'canonical_description':r['canonical_description'],'category':r['category'],
              'reviewed':True,'image_path':None,'word_boxes':None} for r in rows]
    content=''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in records)
    return Response(content,media_type='application/x-ndjson',headers={'Content-Disposition':'attachment; filename="fintrack-reviewed-aliases.jsonl"'})


@app.get("/api/expenses")
def expenses(user=Depends(current_user)):
    return all_expenses(user_id=user['id'])


@app.delete("/api/documents/{document_id}")
def delete_document(document_id: int,user=Depends(current_user)):
    with connect() as db:
        cursor = db.execute("DELETE FROM documents WHERE id=? AND user_id=?", (document_id,user['id']))
        if not cursor.rowcount:
            raise HTTPException(404, "Belge bulunamadı.")
    return {"deleted": document_id}


@app.get("/api/summary")
def get_summary(start: date | None = None, end: date | None = None, category: str | None = None,user=Depends(current_user)):
    if start and end and start > end:
        raise HTTPException(422, "Başlangıç tarihi bitişten sonra olamaz.")
    if category and category not in CATEGORIES:
        raise HTTPException(422, "Geçersiz kategori")
    return summary(start.isoformat() if start else None, end.isoformat() if end else None, category,user_id=user['id'])


@app.post("/api/chat")
def chat(body: Question,user=Depends(current_user)):
    try:
        return answer(body.question,user_id=user['id'])
    except (ImportError, OSError) as exc:
        raise HTTPException(503, "Semantik model yüklenemedi. ML imajını kullanın veya RAG_BACKEND=tfidf seçin.") from exc


@app.get("/api/documents/{document_id}")
def get_document(document_id: int,user=Depends(current_user)):
    with connect() as db:
        row = db.execute("SELECT id,merchant,date,text FROM documents WHERE id=? AND user_id=?", (document_id,user['id'])).fetchone()
    if not row:
        raise HTTPException(404, "Belge bulunamadı.")
    return dict(row)


@app.get("/api/reports")
def reports(user=Depends(current_user)):
    result = {}
    for name in ("classification", "anomaly", "rag", "finetuning", "ocr"):
        path = REPORTS / f"{name}.json"
        result[name] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else None
    reference_path=REPORTS/'reference-data.json'
    result['reference_data']=json.loads(reference_path.read_text(encoding='utf-8')) if reference_path.exists() else None
    comparison_path=REPORTS/'ocr-comparison.json'
    result['ocr_comparison']=json.loads(comparison_path.read_text(encoding='utf-8')) if comparison_path.exists() else None
    for name in ['ocr-finetuning','ocr-upgrade','ocr-finetuning-v7','real-receipt-v7']:
        path=REPORTS/(name+'.json')
        result[name.replace('-','_')]=json.loads(path.read_text(encoding='utf-8')) if path.exists() else None
    return result


app.mount("/static", StaticFiles(directory=ROOT / "frontend"), name="static")


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(ROOT / "frontend/index.html")
