"""Verify exported v7 recognition against the currently deployed OCR weights."""
import hashlib
import json
import argparse
import os

from paddleocr import TextRecognition

from src.config import ROOT,MODELS,REPORTS


def main(selected_models,selected_splits):
    source=ROOT/'data/raw/receipt-training-v7';folder=MODELS/'ocr-adaptation-v7'
    report_path=REPORTS/'ocr-finetuning-v7.json'
    report=json.loads(report_path.read_text(encoding='utf-8')) if report_path.exists() else {}
    if 'candidate' in selected_models and not report:raise ValueError('Candidate training report missing')
    unsupported={r['image'] for r in report.get('unsupported_labels',[])}
    paths={'current':MODELS/'ocr-adaptation','candidate':folder};models={}
    result={}
    for split in selected_splits:
        rows=[json.loads(line) for line in (source/(split+'.jsonl')).read_text(encoding='utf-8').splitlines()]
        result[split]={}
        for name in selected_models:
            fingerprint=hashlib.sha256((paths[name]/'inference/inference.pdiparams').read_bytes()+(source/(split+'.jsonl')).read_bytes()+b'PaddleOCR3.3.2-batch8-v1').hexdigest()
            cache=folder/(split+'-'+name+'-all-predictions.json');cached=json.loads(cache.read_text(encoding='utf-8')) if cache.exists() else {}
            if cached.get('fingerprint')==fingerprint:
                predictions=cached['predictions'];print(f'Reusing verified {split}/{name} predictions',flush=True)
            else:
                if name not in models:models[name]=TextRecognition(model_name='latin_PP-OCRv5_mobile_rec',model_dir=str(paths[name]/'inference'),device='cpu',cpu_threads=2,enable_mkldnn=False)
                predictions=[]
                for i,res in enumerate(models[name].predict([str(source/r['image']) for r in rows],batch_size=8)):
                    data=res.json
                    if callable(data):data=data()
                    data=data.get('res',data)
                    if data.get('input_path') and str(data['input_path'])!=str(source/rows[i]['image']):raise ValueError('Recognition output order changed')
                    predictions.append({**rows[i],'prediction':str(data['rec_text'])})
                    if (i+1)%200==0:print(f'{split}/{name}: {i+1}/{len(rows)}',flush=True)
                if len(predictions)!=len(rows):raise ValueError('Incomplete recognition output')
                temporary=cache.with_suffix(f'.{os.getpid()}.pending')
                temporary.write_text(json.dumps({'fingerprint':fingerprint,'predictions':predictions},ensure_ascii=False),encoding='utf-8')
                temporary.replace(cache)
            predictions=[r for r in predictions if r['image'] not in unsupported]
            from scripts.finetune_ocr import distance
            def measure(selected):
                return {'samples':len(selected),'accuracy':sum(r['text']==r['prediction'] for r in selected)/len(selected),
                        'cer':sum(distance(r['text'],r['prediction']) for r in selected)/max(1,sum(len(r['text']) for r in selected)),
                        'wer':sum(distance(r['text'].split(),r['prediction'].split()) for r in selected)/max(1,sum(len(r['text'].split()) for r in selected))}
            groups={'all':predictions}
            for src in ['SCU-CENG/Receipt-Dataset','Timokerr/CORU']:
                groups[src]=[r for r in predictions if r['source']==src]
            groups['legacy']=[r for r in predictions if r.get('legacy_split')==split]
            result[split][name]={key:measure(value) for key,value in groups.items() if value}
            print(json.dumps({'split':split,'model':name,'metrics':result[split][name]},ensure_ascii=True),flush=True)
            (folder/(split+'-'+name+'-predictions.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in predictions),encoding='utf-8')
    if set(selected_models)!={'current','candidate'} or set(selected_splits)!={'validation','test'}:
        print('Recognition results cached; complete comparison pending.',flush=True);return
    val=result['validation'];current=val['current'];candidate=val['candidate']
    gates={'overall_cer_improves':candidate['all']['cer']<current['all']['cer'],
           'accuracy_preserved':candidate['all']['accuracy']>=current['all']['accuracy']-.01,
           'turkish_cer_preserved':candidate['SCU-CENG/Receipt-Dataset']['cer']<=current['SCU-CENG/Receipt-Dataset']['cer']+.002,
           'legacy_cer_preserved':candidate['legacy']['cer']<=current['legacy']['cer']+.005,
           'coru_cer_preserved':candidate['Timokerr/CORU']['cer']<=current['Timokerr/CORU']['cer']+.005}
    deployment=json.loads((folder/'deployment.json').read_text(encoding='utf-8'))
    deployment.update(export_verified=True,accepted=all(gates.values()),acceptance_gates=gates,
                      inference_sha256=hashlib.sha256((folder/'inference/inference.pdiparams').read_bytes()).hexdigest(),
                      export_validation=val,baseline_validation=current['all'],adapted_validation=candidate['all'])
    (folder/'deployment.json').write_text(json.dumps(deployment,ensure_ascii=False,indent=2),encoding='utf-8')
    report.setdefault('feature_evaluation',{k:report[k] for k in ['baseline_validation','adapted_validation','baseline_test','adapted_test']})
    report.update(baseline_validation=current['all'],adapted_validation=candidate['all'],baseline_test=result['test']['current']['all'],
                  adapted_test=result['test']['candidate']['all'],deployment=deployment,exported_evaluation=result,
                  evaluation_pipeline='Exported PaddleOCR TextRecognition / PaddleX; same batch size 8 for current and candidate')
    (REPORTS/'ocr-finetuning-v7.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'gates':gates,'accepted':all(gates.values())}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--models',nargs='+',choices=['current','candidate'],default=['current','candidate'])
    parser.add_argument('--splits',nargs='+',choices=['validation','test'],default=['validation','test']);args=parser.parse_args()
    main(args.models,args.splits)
