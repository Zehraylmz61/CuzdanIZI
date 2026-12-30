"""Run unchanged full OCR/layout code on real SCU photos with both recognizers."""
import io
import argparse
import hashlib
import json
from collections import Counter
from datetime import datetime

from fastapi import UploadFile

import ocr_service.main as service
from src.config import ROOT,MODELS,REPORTS
from src.receipt_parser import parse_receipt
from src.text import money_cents


def main(selected_models):
    source=ROOT/'data/raw/real-receipt-eval-v7';manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    folder=REPORTS/'real-receipt-v7';folder.mkdir(exist_ok=True)
    fingerprint=hashlib.sha256()
    fingerprint.update((source/'manifest.json').read_bytes())
    for path in sorted((ROOT/'src').glob('*.py'))+sorted((ROOT/'ocr_service').glob('*.py')):
        fingerprint.update(path.read_bytes())
    pipeline_sha=fingerprint.hexdigest();comparisons={}
    for name,model in [('current',MODELS/'ocr-adaptation'),('candidate',MODELS/'ocr-adaptation-v7')]:
        weights_sha=hashlib.sha256((model/'inference/inference.pdiparams').read_bytes()).hexdigest() if (model/'inference/inference.pdiparams').exists() else None
        saved=folder/(name+'-summary.json')
        if name not in selected_models:
            if saved.exists():
                prior=json.loads(saved.read_text(encoding='utf-8'))
                if prior.get('pipeline_sha256')!=pipeline_sha or prior.get('weights_sha256')!=weights_sha:
                    raise ValueError('Saved baseline pipeline/weights changed; repeat '+name)
                comparisons[name]=prior
            continue
        service.MODEL_ROOT=model;service.pipelines.clear();service.readers.clear();cases=[]
        for case in manifest['cases']:
            path=source/case['image'];gold=json.loads((source/case['annotation']).read_text(encoding='utf-8-sig'))
            output=service.recognize(UploadFile(file=io.BytesIO(path.read_bytes()),filename=path.name),retry_regions=True,profile='adapted')
            parsed=parse_receipt(output['text'],layout_issues=output['ocr'].get('layout_issues'))
            expected=money_cents(gold['total_amount']);date=None
            try:date=datetime.strptime(gold['date'],'%d-%m-%Y').date().isoformat()
            except (KeyError,ValueError):pass
            true_amounts=Counter()
            for item in gold.get('item_list',[]):
                try:true_amounts[money_cents(item['amount'])]+=1
                except (ValueError,KeyError):pass
            predicted=Counter(r['amount_cents'] for r in parsed['items']);tp=sum((predicted&true_amounts).values())
            score=2*tp/max(1,sum(predicted.values())+sum(true_amounts.values()))
            result={'image':path.name,'total_match':parsed['document_total_cents']==expected,
                    'date_match':parsed['date']==date if date else None,'item_amount_f1':score,
                    'parsed_items':len(parsed['items']),'expected_items':sum(true_amounts.values()),'seconds':output['ocr']['seconds']}
            cases.append(result);print(json.dumps({'model':name,**result}),flush=True)
            (folder/(name+'-'+path.name+'.json')).write_text(json.dumps({'case':result,'extraction':parsed,'ocr':output},ensure_ascii=False,indent=2),encoding='utf-8')
        valid_dates=[r for r in cases if r['date_match'] is not None]
        comparisons[name]={'cases':cases,'total_correct':sum(r['total_match'] for r in cases),
                           'date_correct':sum(r['date_match'] for r in valid_dates),
                           'mean_item_amount_f1':sum(r['item_amount_f1'] for r in cases)/len(cases),
                           'pipeline_sha256':pipeline_sha,'weights_sha256':weights_sha}
        saved.write_text(json.dumps(comparisons[name],ensure_ascii=False,indent=2),encoding='utf-8')
    if set(comparisons)!={'current','candidate'}:
        print('Baseline saved; candidate comparison pending.',flush=True);return
    a,b=comparisons['current'],comparisons['candidate']
    before_cases={r['image']:r for r in a['cases']}
    gates={'totals_preserved':b['total_correct']>=a['total_correct'],'dates_preserved':b['date_correct']>=a['date_correct'],
           'line_amounts_preserved':b['mean_item_amount_f1']>=a['mean_item_amount_f1']-.01,
           'no_correct_total_lost':all(not before_cases[r['image']]['total_match'] or r['total_match'] for r in b['cases']),
           'no_correct_date_lost':all(before_cases[r['image']]['date_match'] is not True or r['date_match'] is True for r in b['cases'])}
    report={'source':manifest,'models':comparisons,'gates':gates,'passed':all(gates.values()),
            'limitation':manifest['limitation']+' Line F1 compares the multiset of positive item amounts, not product-name accuracy; negative return rows are excluded. Category accuracy is not measured; source item categories are unlabelled.'}
    (REPORTS/'real-receipt-v7.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'gates':gates,'passed':report['passed'],'summary':{k:{m:v for m,v in r.items() if m!='cases'} for k,r in comparisons.items()}}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--models',nargs='+',choices=['current','candidate'],default=['current','candidate'])
    main(parser.parse_args().models)
