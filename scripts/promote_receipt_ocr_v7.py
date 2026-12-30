"""Select the candidate only after exported recognition and real-photo guards."""
import hashlib
import json
import shutil
from datetime import datetime,timezone

from src.config import ROOT,MODELS,REPORTS


def main():
    folder=MODELS/'ocr-adaptation-v7';path=folder/'deployment.json'
    deployment=json.loads(path.read_text(encoding='utf-8'))
    report=json.loads((REPORTS/'ocr-finetuning-v7.json').read_text(encoding='utf-8'))
    real=json.loads((REPORTS/'real-receipt-v7.json').read_text(encoding='utf-8'))
    actual=hashlib.sha256((folder/'inference/inference.pdiparams').read_bytes()).hexdigest()
    if not deployment.get('export_verified') or deployment.get('inference_sha256')!=actual:
        raise ValueError('Unverified candidate export')
    if real['models']['candidate']['weights_sha256']!=actual:raise ValueError('Full-photo test used different weights')
    current_sha=hashlib.sha256((MODELS/'ocr-adaptation/inference/inference.pdiparams').read_bytes()).hexdigest()
    if real['models']['current']['weights_sha256']!=current_sha:raise ValueError('Baseline weights changed')
    recognition_accepted=all(deployment['acceptance_gates'].values())
    selected=recognition_accepted and real['passed']
    deployment.update(accepted=selected,export_validation_accepted=recognition_accepted,
                      real_receipt_gates=real['gates'],production_selected=selected)
    report.update(deployment=deployment,production_selected=selected,full_receipt_regression=real)
    decision={'created_at':datetime.now(timezone.utc).isoformat(),'selected':selected,
              'recognition_gates':deployment['acceptance_gates'],'full_receipt_gates':real['gates'],
              'model_sha256':actual,'active_model_directory':'ocr-adaptation-v7' if selected else 'ocr-adaptation'}
    if selected:
        compose=ROOT/'compose.yaml';text=compose.read_text(encoding='utf-8')
        old='${FINTRACK_OCR_MODEL_ROOT:-/app/models/ocr-adaptation}'
        new='${FINTRACK_OCR_MODEL_ROOT:-/app/models/ocr-adaptation-v7}'
        if old not in text and new not in text:raise ValueError('OCR model configuration was changed externally')
        archive=REPORTS/'context-v7/before-ocr-finetuning.json'
        if not archive.exists():shutil.copy2(REPORTS/'ocr-finetuning.json',archive)
        compose.write_text(text.replace(old,new),encoding='utf-8')
        (REPORTS/'ocr-finetuning.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    path.write_text(json.dumps(deployment,ensure_ascii=False,indent=2),encoding='utf-8')
    (REPORTS/'ocr-finetuning-v7.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (REPORTS/'ocr-v7-promotion.json').write_text(json.dumps(decision,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(decision,ensure_ascii=True),flush=True)


if __name__=='__main__':main()
