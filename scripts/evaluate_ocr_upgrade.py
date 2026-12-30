"""Mevcut altı fişte bölgesel okuma ve OCR uyarlamasını ayrı ayrı ölçer."""
import hashlib
import argparse
import json
import time
from datetime import datetime,timezone

from scripts.compare_ocr import amount_counts
from src.config import ROOT,REPORTS
from src.receipts import extract_document,parse_receipt
from src.text import money_cents


def assess(case,gold,text,seconds,ocr=None):
    parsed=parse_receipt(text);expected=amount_counts(gold.get('item_list',[]),'amount');actual=amount_counts(parsed['items'],'amount_cents')
    expected_date=datetime.strptime(gold['date'],'%d-%m-%Y').date().isoformat()
    return {'image':case['image'],'sha256':case['sha256'],'expected_total_cents':money_cents(gold['total_amount']),
            'predicted_total_cents':parsed['document_total_cents'],'total_match':money_cents(gold['total_amount'])==parsed['document_total_cents'],
            'expected_date':expected_date,'predicted_date':parsed['date'],'date_match':expected_date==parsed['date'],
            'expected_items':sum(expected.values()),'parsed_items':sum(actual.values()),'matched_item_amounts':sum((expected&actual).values()),
            'seconds':seconds,'retried_regions':(ocr or {}).get('retried_regions',0),'corrected_regions':(ocr or {}).get('corrected_regions',0)}


def aggregate(cases):
    matched=sum(c['matched_item_amounts'] for c in cases);expected=sum(c['expected_items'] for c in cases);actual=sum(c['parsed_items'] for c in cases)
    precision=matched/actual if actual else 0;recall=matched/expected if expected else 0
    return {'sample_size':len(cases),'total_exact_match':sum(c['total_match'] for c in cases)/len(cases),'date_exact_match':sum(c['date_match'] for c in cases)/len(cases),
            'item_amount_precision':precision,'item_amount_recall':recall,'item_amount_f1':2*precision*recall/(precision+recall) if precision+recall else 0,
            'matched_item_amounts':matched,'expected_items':expected,'parsed_items':actual,'mean_seconds':sum(c['seconds'] for c in cases)/len(cases),
            'retried_regions':sum(c['retried_regions'] for c in cases),'corrected_regions':sum(c['corrected_regions'] for c in cases),'cases':cases}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--reparse',action='store_true',help='Kaydedilmiş ham OCR metinlerini güncel ortak ayrıştırıcıyla değerlendir.')
    args=parser.parse_args()
    source=ROOT/'data/raw/turkish-receipts';manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    baseline=json.loads((REPORTS/'ocr-comparison.json').read_text(encoding='utf-8'))['engines']['paddleocr']
    old={r['image']:r for r in baseline['cases']}
    previous_path=REPORTS/'ocr-upgrade.json'
    previous=json.loads(previous_path.read_text(encoding='utf-8')) if args.reparse else None
    if previous:
        archive=REPORTS/'ocr-upgrade-before-parser-guards.json'
        if not archive.exists():archive.write_text(json.dumps(previous,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'created_at':datetime.now(timezone.utc).isoformat(),'source':manifest['source'],'commit':manifest['commit'],
            'profiles':{},'status':'running','parser_sha256':hashlib.sha256((ROOT/'src/receipt_parser.py').read_bytes()).hexdigest(),
            'limitation':'Altı fişlik keşif kontrolüdür. Tüm motorların kaydedilen ham OCR metinleri aynı güncel ayrıştırıcıyla değerlendirilir; süreler metinlerin üretildiği çalışmadan gelir. TOP ödeme/toplam doğrulaması ve k9 birim fiyat filtresi tüm yöntemlere eşit uygulanır. Ayrıştırma düzeltmesi OCR harf okuma iyileşmesi diye sunulmaz. Satır eşleşmesi yalnız tutarla ölçülür. Fine-tuning kırpımları aynı genel kaynaktan geldiğinden bu tam fişler bağımsız yeni-market testi sayılmaz. Tam sayfa CER/WER hesaplanmaz.'}
    report['evaluation_mode']='cached_text_reparse' if args.reparse else 'inference'
    base_cases=[]
    for case in manifest['cases']:
        content=(source/case['image']).read_bytes()
        if hashlib.sha256(content).hexdigest()!=case['sha256'] or old[case['image']]['sha256']!=case['sha256']:raise ValueError('Görüntü değişmiş.')
        gold=json.loads((source/case['annotation']).read_text(encoding='utf-8'))
        text=(REPORTS/'ocr-comparison/paddleocr'/(case['image']+'.txt')).read_text(encoding='utf-8')
        base_cases.append(assess(case,gold,text,old[case['image']]['seconds']))
    report['profiles']['Başlangıç PaddleOCR']=aggregate(base_cases)
    for name,profile in [('Bölgesel okuma','base'),('Bölgesel + uyarlanmış OCR','adapted')]:
        directory=REPORTS/'ocr-upgrade'/profile;directory.mkdir(parents=True,exist_ok=True);cases=[]
        for case in manifest['cases']:
            path=source/case['image'];gold=json.loads((source/case['annotation']).read_text(encoding='utf-8'))
            if args.reparse:
                document=json.loads((directory/(path.name+'.json')).read_text(encoding='utf-8'))['document']
                seconds=next(r['seconds'] for r in previous['profiles'][name]['cases'] if r['image']==path.name)
            else:
                started=time.monotonic();document=extract_document(path.read_bytes(),path.name,'paddleocr',retry_regions=True,profile=profile)
                seconds=round(time.monotonic()-started,3)
            result=assess(case,gold,document['text'],seconds,document['ocr']);cases.append(result)
            (directory/(path.name+'.json')).write_text(json.dumps({'document':document,'parsed':parse_receipt(document['text'])},ensure_ascii=False,indent=2),encoding='utf-8')
            print(json.dumps({'profile':name,**result},ensure_ascii=False),flush=True)
        report['profiles'][name]=aggregate(cases)
        (REPORTS/'ocr-upgrade.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    report['status']='complete';(REPORTS/'ocr-upgrade.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    deployment=json.loads((ROOT/'models/ocr-adaptation/deployment.json').read_text(encoding='utf-8'))
    active='Bölgesel + uyarlanmış OCR' if deployment['accepted'] else 'Bölgesel okuma'
    (REPORTS/'ocr.json').write_text(json.dumps({**report['profiles'][active],'source':manifest['source'],'cer':None,'wer':None,
        'synthetic_only':False,'active_profile':active,'evaluation_type':'exploratory_field_extraction','limitation':report['limitation']},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:{field:value for field,value in v.items() if field!='cases'} for k,v in report['profiles'].items()},ensure_ascii=False,indent=2))


if __name__=='__main__':main()
