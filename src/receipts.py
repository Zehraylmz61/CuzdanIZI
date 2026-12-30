import io
from src.receipt_parser import parse_receipt


def extract_document(content: bytes, filename: str, engine=None, *, retry_regions=None,profile=None):
    from PIL import Image, UnidentifiedImageError
    from src.ocr_backends import recognize, selected_engine
    selected_engine(engine)
    suffix = filename.lower().rsplit(".",1)[-1]
    if suffix == "txt":
        return {"text":content.decode("utf-8-sig"),"ocr":None,"warnings":[]}
    if suffix == "pdf":
        import fitz
        with fitz.open(stream=content,filetype="pdf") as document:
            if document.is_encrypted or len(document)>10:
                raise ValueError("Şifresiz ve en fazla 10 sayfalık PDF yükleyin.")
            pages = []
            for page in document:
                if page.rect.width*page.rect.height*4>25_000_000:
                    raise ValueError("PDF sayfa boyutu çok büyük.")
                text = page.get_text()
                parsed = parse_receipt(text)
                # Metin katmanı olan ama ürünleri okunamayan PDF de OCR ile denenir.
                if len(text.strip())<25 or not parsed["items"]:
                    pix = page.get_pixmap(matrix=fitz.Matrix(2,2))
                    with Image.open(io.BytesIO(pix.tobytes("png"))) as image:
                        result = recognize(image,engine,retry_regions=retry_regions,profile=profile)
                    if len(text.strip())>=25 and parsed["document_total_cents"] is not None and not parse_receipt(result["text"])["items"]:
                        result = {"text":text,"ocr":None,"warnings":[]}
                else:
                    result = {"text":text,"ocr":None,"warnings":[]}
                pages.append(result)
        return {"text":"\n".join(p["text"] for p in pages),"ocr":{"engine":"pdf","pages":[p["ocr"] for p in pages]},"warnings":list(dict.fromkeys(w for p in pages for w in p.get("warnings",[])))}
    if suffix not in {"jpg","jpeg","png","webp"}:
        raise ValueError("PNG, JPEG, WEBP, PDF veya UTF-8 TXT yükleyin.")
    try:
        with Image.open(io.BytesIO(content)) as image:
            return recognize(image,engine,retry_regions=retry_regions,profile=profile)
    except (UnidentifiedImageError,Image.DecompressionBombError) as exc:
        raise ValueError("Görsel okunamadı veya çok büyük.") from exc


def extract_text(content: bytes, filename: str, engine=None,**ocr_options):
    return extract_document(content,filename,engine,**ocr_options)["text"]


