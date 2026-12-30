import json
from datetime import datetime

from src.config import ROOT, REPORTS
from src.receipts import extract_document, parse_receipt
from src.text import money_cents


def main():
    directory = ROOT / "data/raw/turkish-receipts"
    manifest = json.loads((directory / "manifest.json").read_text(encoding="utf-8"))
    results = []
    output = REPORTS / "ocr-text"
    output.mkdir(parents=True,exist_ok=True)
    for case in manifest["cases"]:
        path = directory / case["image"]
        gold = json.loads((directory / case["annotation"]).read_text(encoding="utf-8"))
        document = extract_document(path.read_bytes(),path.name)
        text = document["text"]
        (output / (path.name+".txt")).write_text(text,encoding="utf-8")
        (output / (path.name+".json")).write_text(json.dumps(document,ensure_ascii=False,indent=2),encoding="utf-8")
        predicted = parse_receipt(text)
        try:
            expected_date = datetime.strptime(gold["date"],"%d-%m-%Y").date().isoformat()
        except ValueError:
            expected_date = None
        expected_total = money_cents(gold["total_amount"])
        result = {"image":path.name,"expected_total_cents":expected_total,"predicted_total_cents":predicted["document_total_cents"],"total_match":expected_total == predicted["document_total_cents"],"expected_date":expected_date,"predicted_date":predicted["date"],"date_match":expected_date == predicted["date"] if expected_date else None,"parsed_items":len(predicted["items"]),"annotated_items":len(gold.get("item_list",[]))}
        results.append(result)
        print(json.dumps(result,ensure_ascii=False),flush=True)
    if not results:
        raise ValueError("Örnek fiş yok.")
    date_cases = [r for r in results if r["date_match"] is not None]
    report = {"source":manifest["source"],"commit":manifest["commit"],"evaluation_type":"exploratory_field_extraction","synthetic_only":False,"sample_size":len(results),"total_exact_match":sum(r["total_match"] for r in results)/len(results),"date_exact_match":sum(r["date_match"] for r in date_cases)/len(date_cases) if date_cases else None,"cer":None,"wer":None,"limitation":"Yapılandırılmış alan etiketleriyle küçük gerçek fiş örneklemi. Tam sayfa transkripti bulunmadığından CER/WER hesaplanmadı. Ürün kategorileri kaynakta etiketli değil; sınıflandırma başarısı ölçülmedi.","cases":results}
    REPORTS.mkdir(exist_ok=True)
    (REPORTS / "ocr.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf-8")


if __name__ == "__main__":
    main()
