"""Train and evaluate context/OCR features without product-specific inference rules."""
import argparse
import csv
import hashlib
import json
import shutil
import time
from collections import Counter
from datetime import datetime,timezone

import joblib
import numpy as np
from sklearn.metrics import classification_report

from scripts.context_data import ocr_variant,prepare_context_rows
from scripts.train import metrics
from src.config import ROOT,MODELS,REPORTS,CATEGORIES
from src.contextual import contextual_pipeline,model_evidence,accepted_predictions


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--deploy',action='store_true')
    parser.add_argument('--reuse-selection',action='store_true',help='Reuse the fingerprint-matched train-only candidate; final refit still runs.')
    args=parser.parse_args()
    started=time.monotonic();folder=REPORTS/'context-v6';folder.mkdir(parents=True,exist_ok=True)
    source=ROOT/'data/processed/expenses.csv'
    base=list(csv.DictReader(source.open(encoding='utf-8')))
    subsets={s:[r for r in base if r['split']==s] for s in ['train','validation','test']}
    extra=[]
    for family in json.loads((ROOT/'data/training/context-v6.json').read_text(encoding='utf-8')):
        for text in family['descriptions']:
            extra.append({'description':text,'category':family['category'],'group':'context:'+family['group'],
                          'source':'fintrack-human-authored-context-v6','synthetic':True,'split':'train'})
    # Curated abbreviations become labelled training examples, not runtime tests.
    for family in json.loads((ROOT/'data/receipt_aliases.json').read_text(encoding='utf-8')):
        for text in family['aliases']:
            extra.append({'description':text,'category':family.get('category') or 'Diğer','group':'alias:'+family['canonical'],
                          'source':'fintrack-approved-alias-training-v6','synthetic':True,'split':'train'})
    training,quarantine=prepare_context_rows(base,extra)
    (folder/'quarantined.json').write_text(json.dumps(quarantine,ensure_ascii=False,indent=2),encoding='utf-8')
    fingerprint=hashlib.sha256(json.dumps(training,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    (folder/'training-manifest.json').write_text(json.dumps({'sha256':fingerprint,'base_csv_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
        'training_rows':len(training),'base_split_counts':{s:len(r) for s,r in subsets.items()},
        'training_sources':dict(Counter(r['source'] for r in training))},ensure_ascii=False,indent=2),encoding='utf-8')
    texts=lambda rows:[r['description'] for r in rows]
    labels=lambda rows:[r['category'] for r in rows]
    train_x=texts(training);train_y=labels(training)
    weights=np.array([6.0 if r['source'].startswith('fintrack-human') or r['source'].startswith('fintrack-approved')
                      else .6 if r['source'].endswith('::ocr_aug') else 1.0 for r in training])
    validation_x=texts(subsets['validation'])
    validation_ocr=[ocr_variant(t,1) for t in validation_x]
    fitted={};results={}
    previous_report=None
    if args.reuse_selection:
        previous_report=json.loads((folder/'classification.json').read_text(encoding='utf-8'))
        if previous_report['dataset_sha256']!=fingerprint:raise ValueError('Cached candidate training fingerprint differs')
        candidate=joblib.load(MODELS/'context-v6.joblib')
        if candidate['dataset_sha256']!=fingerprint:raise ValueError('Cached model fingerprint differs')
        results=previous_report['candidate_validation'];fitted[previous_report['winner']]=candidate['pipeline']
    for c in ([] if args.reuse_selection else [2,8]):
        name=f'context_char_word_logistic_c{c}'
        print(f'Training {name}: {len(training)} rows',flush=True)
        pipeline=contextual_pipeline(c)
        pipeline.fit(train_x,train_y,model__sample_weight=weights)
        result={'validation':metrics(labels(subsets['validation']),pipeline.predict(validation_x)),
                'validation_ocr':metrics(labels(subsets['validation']),pipeline.predict(validation_ocr))}
        result['selection_score']=(result['validation']['f1']+result['validation_ocr']['f1'])/2
        fitted[name]=pipeline;results[name]=result
        print(name,json.dumps(result),flush=True)
    winner=max(results,key=lambda n:results[n]['selection_score']);pipeline=fitted[winner]
    # References are training data only; use original descriptions rather than
    # all noisy duplicates, keeping inference evidence small and auditable.
    references=[r['description'] for r in training if not r['source'].endswith('::ocr_aug')]
    references=list(dict.fromkeys(references))
    reference_vectors=pipeline.named_steps['tfidf'].transform(references)
    bundle={'pipeline':pipeline,'name':winner,'version':6,'labels':CATEGORIES,'dataset_sha256':fingerprint,
            'reference_vectors':reference_vectors,'contextual':True}
    print('Selecting confidence policy on validation only',flush=True)
    vy,vc,vm,vs=model_evidence(bundle,validation_x+validation_ocr)
    truth=np.asarray(labels(subsets['validation'])*2)
    policies=[]
    for probability in [.60,.65,.70,.75,.80,.85,.90]:
        selected=(vc>=probability)&(vm>=.15)&(vs>=.25)
        count=int(selected.sum())
        policies.append({'probability':probability,'margin':.15,'similarity':.25,'coverage':float(selected.mean()),
                         'accepted_accuracy':float((vy[selected]==truth[selected]).mean()) if count else 0,'accepted':count})
    eligible=[p for p in policies if p['accepted_accuracy']>=.975]
    policy=max(eligible,key=lambda p:p['coverage']) if eligible else max(policies,key=lambda p:p['accepted_accuracy'])
    bundle['confidence_policy']={k:policy[k] for k in ['probability','margin','similarity']}
    print('Chosen policy',json.dumps(policy),flush=True)
    # Standard final refit: hyperparameters and rejection thresholds have frozen
    # on validation. Match the v5 deployment's train+validation data budget.
    # The policy is a development heuristic, not a calibrated probability claim.
    deploy_base=[{**row,'split':'train' if row['split']=='validation' else row['split']} for row in base]
    deploy_rows,deploy_quarantine=prepare_context_rows(deploy_base,extra)
    deployed_fingerprint=hashlib.sha256(json.dumps(deploy_rows,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    print(f'Final refit {winner}: {len(deploy_rows)} train+validation variants; test excluded',flush=True)
    deploy_weights=np.array([6.0 if r['source'].startswith('fintrack-human') or r['source'].startswith('fintrack-approved')
                            else .6 if r['source'].endswith('::ocr_aug') else 1.0 for r in deploy_rows])
    final=contextual_pipeline(fitted[winner].named_steps['model'].C)
    final.fit(texts(deploy_rows),labels(deploy_rows),model__sample_weight=deploy_weights)
    references=list(dict.fromkeys(r['description'] for r in deploy_rows if not r['source'].endswith('::ocr_aug')))
    bundle.update(pipeline=final,reference_vectors=final.named_steps['tfidf'].transform(references),
                  deployment_dataset_sha256=deployed_fingerprint)
    pipeline=final
    archive=MODELS/'archive/before-context-v6.joblib';archive.parent.mkdir(exist_ok=True)
    if not archive.exists():
        shutil.copy2(MODELS/'classifier.joblib',archive)
        shutil.copy2(REPORTS/'classification.json',folder/'before-classification.json')
    before=joblib.load(archive)
    test_x=texts(subsets['test']);test_y=labels(subsets['test']);test_ocr=[ocr_variant(t,1) for t in test_x]
    comparisons={}
    # Independent test evaluation begins only after model and thresholds freeze.
    for key,questions in [('original_text',test_x),('ocr_stress',test_ocr)]:
        prediction=pipeline.predict(questions);previous=before['pipeline'].predict(questions)
        comparisons[key]={'rows':len(questions),'before':metrics(test_y,previous),'after':metrics(test_y,prediction),
                          'sha256':hashlib.sha256(json.dumps(questions,ensure_ascii=False).encode()).hexdigest()}
        print(key,json.dumps(comparisons[key]),flush=True)
    chosen=results[winner]
    chosen['test']=comparisons['original_text']['after']
    chosen['test_ocr']=comparisons['ocr_stress']['after']
    chosen['classification_report']=classification_report(test_y,pipeline.predict(test_x),labels=CATEGORIES,zero_division=0,output_dict=True)
    diagnostic=json.loads((ROOT/'data/evaluation/context-v6/diagnostics.json').read_text(encoding='utf-8'))
    dy,dc,dm,ds,accepted=accepted_predictions(bundle,[r['description'] for r in diagnostic])
    for i,row in enumerate(diagnostic):
        row.update(predicted_category=str(dy[i]) if accepted[i] else None,suggested_category=str(dy[i]),
                   confidence=float(dc[i]),margin=float(dm[i]),similarity=float(ds[i]),
                   seen_exact_in_training=row['description'] in set(texts(deploy_rows)))
        row['passed']=row['predicted_category']==row['category']
    gates={'raw_test_accuracy':comparisons['original_text']['after']['accuracy']>=comparisons['original_text']['before']['accuracy']-.015,
           'ocr_test_improves':comparisons['ocr_stress']['after']['f1']>comparisons['ocr_stress']['before']['f1']+.02,
           'user_spelling_is_food':diagnostic[0]['predicted_category']=='Gıda',
           'bread_knife_context':diagnostic[4]['predicted_category']=='Ev ve temizlik',
           'unknowns_abstain':all(r['passed'] for r in diagnostic if r['kind']=='unknown')}
    report={'created_at':datetime.now(timezone.utc).isoformat(),'winner':winner,'labels':CATEGORIES,
            'selection':'Mean of original-text and synthetic OCR validation macro F1; test never selects candidates or thresholds.',
            'dataset_sha256':fingerprint,'split_counts':{s:len(r) for s,r in subsets.items()},
            'source_counts':dict(Counter(r['source'] for r in training)),'synthetic_only':False,
            'training_rows_with_augmentation':len(training),'deployment_rows_with_augmentation':len(deploy_rows),
            'deployment_dataset_sha256':deployed_fingerprint,'models':{winner:chosen},'candidate_validation':results,
            'confidence_policy':policy,'confidence_policy_candidates':policies,'comparisons':comparisons,
            'diagnostics':diagnostic,'acceptance_gates':gates,'deployed':False,
            'taxonomy_change':json.loads((folder/'before-classification.json').read_text(encoding='utf-8')).get('taxonomy_change'),
            'deployment':{'version':6,'encoder':'learned character 3-6grams and word 1-2grams + balanced logistic regression',
                          'training_splits':['train','validation'],'reference_count':len(references),'product_catalog':'metadata/fallback only; model runs first'},
            'limitation':'Base source labels are not independently verified. OCR stress is synthetic text corruption, not photo OCR. Diagnostics are regressions with potentially familiar product families, not an independent test. Encoder is learned TF-IDF, not a fine-tuned language transformer. Both deployed models fit train+validation; candidate validation scores use train only. Thresholds were selected before final refit, not independently calibrated afterward.',
            'seconds':round(time.monotonic()-started,2)}
    output=folder/'classification.json';output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    pending=MODELS/'context-v6.joblib';joblib.dump(bundle,pending)
    if args.deploy and all(gates.values()):
        temporary=MODELS/'classifier.pending.joblib';shutil.copy2(pending,temporary);temporary.replace(MODELS/'classifier.joblib')
        report['deployed']=True
        for path in [output,REPORTS/'classification.json']:
            path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'winner':winner,'gates':gates,'deployed':report['deployed'],'diagnostics':diagnostic},ensure_ascii=False),flush=True)
    if args.deploy and not all(gates.values()):raise SystemExit('Candidate retained for review; deployment gates failed')


if __name__=='__main__':main()
