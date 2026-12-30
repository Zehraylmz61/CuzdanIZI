"""Check learned v7 predictions with a generic minimum-information OOD guard."""
import argparse
import json
import shutil
import csv

import joblib

from src.config import ROOT,MODELS,REPORTS
from src.contextual import accepted_predictions
from scripts.context_data import text_key
from scripts.compare_hulusiaa import score


def main(deploy):
    path=REPORTS/'context-v7/classification.json';report=json.loads(path.read_text(encoding='utf-8'))
    bundle=joblib.load(MODELS/'context-v7.joblib')
    bundle['confidence_policy']['minimum_letters']=3
    rows=report['diagnostics']
    labels,confidence,margin,similarity,accepted=accepted_predictions(bundle,[r['description'] for r in rows])
    for i,row in enumerate(rows):
        row.update(predicted_category=str(labels[i]) if accepted[i] else None,confidence=float(confidence[i]),similarity=float(similarity[i]))
        row['passed']=row['predicted_category']==row['category']
    report['acceptance_gates']['unknowns_abstain']=all(r['passed'] for r in rows if r['kind']=='unknown')
    report['acceptance_gates']['new_categories_correct']=all(r['passed'] for r in rows if r['kind']=='user_category_policy')
    report['acceptance_gates']['bread_contexts_preserved']=all(rows[i]['passed'] for i in [0,1,4])
    report['confidence_policy']['minimum_letters']=3
    report['confidence_policy']['guard_note']='Automatic ML requires at least three alphabetic characters; shorter reviewed product aliases still use the existing fallback. Validation threshold statistics precede this stricter guard.'
    # Fix the macro label set for each source in both sides of the comparison.
    original=list(csv.DictReader((ROOT/'data/processed/expenses.csv').open(encoding='utf-8')))
    known={text_key(r['description']) for r in original if r['split']!='test'}
    current=list(csv.DictReader((ROOT/'data/processed/additional-v7/expenses.csv').open(encoding='utf-8')))
    before=joblib.load(MODELS/'archive/before-additional-v7.joblib')
    for name,source in [('new_ner','gururaser/turkish-ecommerce-ner-dataset'),('new_coru','Timokerr/CORU')]:
        selected=[r for r in current if r['source']==source and r['split']=='test' and text_key(r['description']) not in known]
        truth=[r['category'] for r in selected];questions=[r['description'] for r in selected];labels=sorted(set(truth))
        report['comparisons'][name].update(before=score(truth,before['pipeline'].predict(questions),labels),
            after=score(truth,bundle['pipeline'].predict(questions),labels),macro_labels=labels)
    joblib.dump(bundle,MODELS/'context-v7.joblib')
    if deploy and all(report['acceptance_gates'].values()):
        candidate=MODELS/'classifier.pending.joblib';shutil.copy2(MODELS/'context-v7.joblib',candidate);candidate.replace(MODELS/'classifier.joblib')
        report['deployed']=True
        (REPORTS/'classification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'deployed':report['deployed'],'gates':report['acceptance_gates']},ensure_ascii=True))
    if deploy and not report['deployed']:raise SystemExit('Deployment gates failed')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--deploy',action='store_true');args=parser.parse_args();main(args.deploy)
