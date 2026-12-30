"""Aynı mevcut görüntülerde iki OCR motorunu ölçer; yeni veri toplamaz/eğitmez."""
import hashlib
import argparse
import json
import time
from collections import Counter
from datetime import datetime, timezone

from src.config import ROOT, REPORTS
from src.receipts import extract_document, parse_receipt
from src.text import money_cents


def amount_counts(items, amount_key):
    return Counter(money_cents(i[amount_key]) if amount_key=='amount' else i[amount_key] for i in items if i.get(amount_key) not in ('', None))


def evaluate_engine(engine, manifest, directory):
    output = REPORTS/'ocr-comparison'/engine
    output.mkdir(parents=True, exist_ok=True)
    cases = []; matched = predicted_count = expected_count = 0
    for case in manifest['cases']:
        path = directory/case['image']; content = path.read_bytes()
        if hashlib.sha256(content).hexdigest()!=case['sha256']:
            raise ValueError(f'Karşılaştırma görüntüsü değişmiş: {path.name}')
        gold = json.loads((directory/case['annotation']).read_text(encoding='utf-8'))
        started = time.monotonic()
        document = extract_document(content, path.name, engine=engine,retry_regions=False,profile='base')
        seconds = time.monotonic()-started
        parsed = parse_receipt(document['text'])
        (output/(path.name+'.txt')).write_text(document['text'], encoding='utf-8')
        (output/(path.name+'.json')).write_text(json.dumps({'document':document,'parsed':parsed}, ensure_ascii=False, indent=2), encoding='utf-8')
        expected_date = datetime.strptime(gold['date'], '%d-%m-%Y').date().isoformat()
        gold_amounts = amount_counts(gold.get('item_list', []), 'amount')
        actual_amounts = amount_counts(parsed['items'], 'amount_cents')
        matches = sum((gold_amounts & actual_amounts).values())
        matched += matches; predicted_count += sum(actual_amounts.values()); expected_count += sum(gold_amounts.values())
        result = {'image':path.name, 'sha256':case['sha256'], 'expected_total_cents':money_cents(gold['total_amount']),
                  'predicted_total_cents':parsed['document_total_cents'], 'total_match':money_cents(gold['total_amount'])==parsed['document_total_cents'],
                  'expected_date':expected_date, 'predicted_date':parsed['date'], 'date_match':expected_date==parsed['date'],
                  'annotated_items':sum(gold_amounts.values()), 'parsed_items':len(parsed['items']), 'matched_item_amounts':matches, 'seconds':round(seconds, 3)}
        cases.append(result)
        print(json.dumps({'engine':engine, **result}, ensure_ascii=False), flush=True)
    precision = matched/predicted_count if predicted_count else 0
    recall = matched/expected_count if expected_count else 0
    return {'engine':engine, 'sample_size':len(cases), 'total_exact_match':sum(c['total_match'] for c in cases)/len(cases),
            'date_exact_match':sum(c['date_match'] for c in cases)/len(cases),
            'item_amount_precision':precision, 'item_amount_recall':recall, 'item_amount_f1':2*precision*recall/(precision+recall) if precision+recall else 0,
            'matched_item_amounts':matched, 'expected_items':expected_count, 'parsed_items':predicted_count,
            'mean_seconds':sum(c['seconds'] for c in cases)/len(cases), 'cer':None, 'wer':None, 'cases':cases}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--resume',action='store_true',help='Aynı görüntülerde tamamlanmış motor ölçümlerini koru.')
    args=parser.parse_args()
    directory = ROOT/'data/raw/turkish-receipts'
    manifest = json.loads((directory/'manifest.json').read_text(encoding='utf-8'))
    limitation = 'Mevcut altı gerçek fişte keşif karşılaştırmasıdır; bağımsız büyük benchmark değildir. Ürün eşleşmesi yalnız satır tutarlarının çoklu kümesine göre ölçülür; doğru ürün adı okunduğunu kanıtlamaz. Tam transkript olmadığı için CER/WER hesaplanmadı. İlk okuma ısınma maliyeti içerebilir. İki motor aynı ayrıştırıcıyı kullanır.'
    report = {'created_at':datetime.now(timezone.utc).isoformat(), 'source':manifest['source'], 'commit':manifest['commit'],
              'sample_size':len(manifest['cases']), 'evaluation_type':'same_images_same_parser', 'synthetic_only':False,
              'models':{'paddleocr':'PaddleOCR 3.3.2 / PP-OCRv5_server_det + latin_PP-OCRv5_mobile_rec (CPU)', 'tesseract':'tur+eng / OpenCV multi-candidate'},
              'limitation':limitation, 'engines':{}}
    REPORTS.mkdir(exist_ok=True)
    report_path=REPORTS/'ocr-comparison.json'
    if args.resume and report_path.exists():
        previous=json.loads(report_path.read_text(encoding='utf-8'))
        if previous.get('commit')!=manifest['commit'] or previous.get('models')!=report['models']:
            raise ValueError('Önceki karşılaştırmanın kaynak/model sürümü farklı.')
        expected={c['image']:c['sha256'] for c in manifest['cases']}
        for engine,result in previous.get('engines',{}).items():
            actual={c['image']:c['sha256'] for c in result['cases']}
            if actual!=expected:raise ValueError('Önceki ölçümün görüntüleri farklı.')
            report['engines'][engine]=result
        report['resumed_from']=previous['created_at']
    for engine in ['tesseract', 'paddleocr']:
        if engine in report['engines']:continue
        report['engines'][engine] = evaluate_engine(engine, manifest, directory)
        (REPORTS/'ocr-comparison.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    active_report = {**report['engines']['paddleocr'], 'source':manifest['source'], 'commit':manifest['commit'],
                     'evaluation_type':'exploratory_field_extraction', 'synthetic_only':False, 'limitation':limitation}
    (REPORTS/'ocr.json').write_text(json.dumps(active_report, ensure_ascii=False, indent=2), encoding='utf-8')
    report['status']='complete'
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({engine:{k:v for k,v in result.items() if k!='cases'} for engine,result in report['engines'].items()}, ensure_ascii=False, indent=2), flush=True)


if __name__=='__main__':main()
