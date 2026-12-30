"""Archive the deployed baseline, train on audited sources, compare fixed holdouts."""
import hashlib
import json
import os
import shutil

import joblib
from scripts.prepare_data import build_rows
from scripts.train import metrics,train
from src.config import ROOT,MODELS,REPORTS
from src.text import normalize

def main():
    archive=MODELS/'archive/before-hulusiaa-v4.joblib'
    report_folder=REPORTS/'hulusiaa-v4';report_folder.mkdir(parents=True,exist_ok=True)
    if not archive.exists():
        archive.parent.mkdir(exist_ok=True)
        shutil.copy2(MODELS/'classifier.joblib',archive)
        shutil.copy2(REPORTS/'classification.json',report_folder/'before-classification.json')
    before=joblib.load(archive)
    rows=build_rows()
    fixed=[json.loads(s) for s in (ROOT/'data/evaluation/reference-v3/test.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    added=[r for r in rows if r['split']=='test' and r['source'].startswith('Hulusiaa/')]
    deployed_text={normalize(r['description']) for r in rows if r['split'] in {'train','validation'}}
    assert not deployed_text.intersection(normalize(r['description']) for r in fixed)
    benchmarks={'original_fixed_test':fixed,'new_product_family_test':added}
    baseline_path=report_folder/'baseline.json'
    if not baseline_path.exists():
        scores={}
        for name,records in benchmarks.items():
            print(f'Baseline {name}: {len(records)} rows',flush=True)
            predicted=before['pipeline'].predict([r['description'] for r in records])
            scores[name]={'rows':len(records),'sha256':hashlib.sha256(json.dumps(records,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
                          'metrics':metrics([r['category'] for r in records],predicted)}
        baseline_path.write_text(json.dumps({'model':before['name'],'model_sha256':hashlib.sha256(archive.read_bytes()).hexdigest(),'benchmarks':scores},ensure_ascii=False,indent=2),encoding='utf-8')
    os.environ['FINTRACK_TRAINING_RUN']='hulusiaa-v4'
    train()
    from scripts.compare_hulusiaa import main as compare
    compare()

if __name__=='__main__':main()
