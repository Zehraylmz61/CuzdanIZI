"""Dışa aktarılan ağırlıkları gerçek PaddleX ön işleme/çözümleme hattında doğrular."""
import json
import hashlib

from paddleocr import TextRecognition

from scripts.finetune_ocr import distance
from src.config import ROOT,MODELS,REPORTS


def evaluate(model,rows,source):
    predictions=[]
    for index,result in enumerate(model.predict([str(source/r['image']) for r in rows],batch_size=8)):
        data=result.json;data=data.get('res',data)
        predictions.append({'truth':rows[index]['text'],'prediction':str(data['rec_text'])})
    if len(predictions)!=len(rows):raise ValueError('Eksik model sonucu.')
    return {'samples':len(rows),'accuracy':sum(r['truth']==r['prediction'] for r in predictions)/len(rows),
            'cer':sum(distance(r['truth'],r['prediction']) for r in predictions)/sum(len(r['truth']) for r in predictions),
            'wer':sum(distance(r['truth'].split(),r['prediction'].split()) for r in predictions)/sum(len(r['truth'].split()) for r in predictions)}


def main():
    source=ROOT/'data/raw/ocr-adaptation';folder=MODELS/'ocr-adaptation'
    report=json.loads((REPORTS/'ocr-finetuning.json').read_text(encoding='utf-8'))
    unsupported={r['image'] for r in report['unsupported_labels']}
    models={'baseline':TextRecognition(model_name='latin_PP-OCRv5_mobile_rec',device='cpu',cpu_threads=2,enable_mkldnn=False),
            'adapted':TextRecognition(model_name='latin_PP-OCRv5_mobile_rec',model_dir=str(folder/'inference'),device='cpu',cpu_threads=2,enable_mkldnn=False)}
    metrics={}
    for split in ['validation','test']:
        rows=[json.loads(line) for line in (source/(split+'.jsonl')).read_text(encoding='utf-8').splitlines()]
        rows=[r for r in rows if r['image'] not in unsupported]
        metrics[split]={}
        for name,model in models.items():
            metrics[split][name]=evaluate(model,rows,source)
            print(json.dumps({'split':split,'model':name,**metrics[split][name]}),flush=True)
    validation=metrics['validation']
    deployment=json.loads((folder/'deployment.json').read_text(encoding='utf-8'))
    deployment['export_verified']=True;deployment['export_validation']=validation
    deployment.setdefault('feature_validation',{'baseline':deployment['baseline_validation'],'adapted':deployment['adapted_validation']})
    deployment['baseline_validation']=validation['baseline'];deployment['adapted_validation']=validation['adapted']
    deployment['inference_sha256']=hashlib.sha256((folder/'inference/inference.pdiparams').read_bytes()).hexdigest()
    deployment['accepted']=validation['adapted']['cer']<validation['baseline']['cer'] and validation['adapted']['accuracy']>=validation['baseline']['accuracy']-.01
    (folder/'deployment.json').write_text(json.dumps(deployment,ensure_ascii=False,indent=2),encoding='utf-8')
    report.setdefault('feature_evaluation',{k:report[k] for k in ['baseline_validation','adapted_validation','baseline_test','adapted_test']})
    report.update(baseline_validation=validation['baseline'],adapted_validation=validation['adapted'],
                  baseline_test=metrics['test']['baseline'],adapted_test=metrics['test']['adapted'],deployment=deployment,
                  exported_evaluation=metrics,evaluation_pipeline='Exported PaddleOCR TextRecognition / PaddleX; batch size 8')
    (REPORTS/'ocr-finetuning.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
