"""Train v7 on mapped sources; compare against the preserved v6 deployment."""
import argparse
import csv
import hashlib
import json
import shutil
from collections import Counter
from datetime import datetime,timezone

import joblib
import numpy as np
from sklearn.metrics import classification_report

from scripts.context_data import ocr_variant,prepare_context_rows,text_key
from scripts.train import metrics
from scripts.compare_hulusiaa import score
from src.config import ROOT,MODELS,REPORTS,CATEGORIES
from src.contextual import contextual_pipeline,model_evidence,accepted_predictions


def main(deploy):
    folder=REPORTS/'context-v7';folder.mkdir(exist_ok=True,parents=True)
    archive=MODELS/'archive/before-additional-v7.joblib'
    if not archive.exists():
        shutil.copy2(MODELS/'classifier.joblib',archive)
        shutil.copy2(REPORTS/'classification.json',folder/'before-classification.json')
    before=joblib.load(archive)
    source=ROOT/'data/processed/additional-v7/expenses.csv';base=list(csv.DictReader(source.open(encoding='utf-8')))
    subsets={s:[r for r in base if r['split']==s] for s in ['train','validation','test']}
    extra=[]
    for family in json.loads((ROOT/'data/training/context-v6.json').read_text(encoding='utf-8')):
        extra.extend({'description':t,'category':family['category'],'group':'context:'+family['group'],
                      'source':'fintrack-human-authored-context-v6','synthetic':True,'split':'train'} for t in family['descriptions'])
    for family in json.loads((ROOT/'data/receipt_aliases.json').read_text(encoding='utf-8')):
        extra.extend({'description':t,'category':family.get('category') or 'Diğer','group':'alias:'+family['canonical'],
                      'source':'fintrack-approved-alias-training-v6','synthetic':True,'split':'train'} for t in family['aliases'])
    extra.extend({'description':t,'category':'Sağlık','group':'cosmetic-policy-v7','source':'fintrack-human-policy-v7','synthetic':True,'split':'train'}
                 for t in ['kozmetik makyaj ürünü','likit mat ruj','cilt bakım serumu','nemlendirici yüz kremi','fondöten kapatıcı','saç bakım şampuanı'])
    text=lambda rows:[r['description'] for r in rows]
    target=lambda rows:[r['category'] for r in rows]
    def weights(rows):
        return np.asarray([6 if r['source'].startswith(('fintrack-human','fintrack-approved')) else
                           .6 if r['source'].endswith('::ocr_aug') else 1 for r in rows])
    training,quarantine=prepare_context_rows(base,extra)
    fingerprint=hashlib.sha256(json.dumps(training,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    fitted={};results={};validation=text(subsets['validation']);validation_ocr=[ocr_variant(t,1) for t in validation]
    for c in [2,8]:
        name=f'context_v7_logistic_c{c}'
        print(f'Training {name}: {len(training)} rows',flush=True)
        model=contextual_pipeline(c).fit(text(training),target(training),model__sample_weight=weights(training))
        results[name]={'validation':metrics(target(subsets['validation']),model.predict(validation)),
                       'validation_ocr':metrics(target(subsets['validation']),model.predict(validation_ocr))}
        results[name]['selection_score']=(results[name]['validation']['f1']+results[name]['validation_ocr']['f1'])/2
        fitted[name]=model;print(name,json.dumps(results[name]),flush=True)
    winner=max(results,key=lambda n:results[n]['selection_score']);model=fitted[winner]
    references=list(dict.fromkeys(r['description'] for r in training if not r['source'].endswith('::ocr_aug')))
    temporary={'pipeline':model,'reference_vectors':model.named_steps['tfidf'].transform(references)}
    prediction,probability,margin,similarity=model_evidence(temporary,validation+validation_ocr)
    truth=np.asarray(target(subsets['validation'])*2);policies=[]
    for p in [.60,.65,.70,.75,.80,.85,.90]:
        enough_text=np.asarray([sum(c.isalpha() for c in q)>=3 for q in validation+validation_ocr])
        selected=(probability>=p)&(margin>=.15)&(similarity>=.25)&enough_text
        policies.append({'probability':p,'margin':.15,'similarity':.25,'coverage':float(selected.mean()),
                         'accepted_accuracy':float((prediction[selected]==truth[selected]).mean()) if selected.any() else 0})
    eligible=[p for p in policies if p['accepted_accuracy']>=.975]
    policy=max(eligible,key=lambda p:p['coverage']) if eligible else max(policies,key=lambda p:p['accepted_accuracy'])
    deployment_base=[{**r,'split':'train' if r['split']=='validation' else r['split']} for r in base]
    deployed_rows,_=prepare_context_rows(deployment_base,extra)
    print(f'Final refit {winner}: {len(deployed_rows)} variants',flush=True)
    final=contextual_pipeline(model.named_steps['model'].C).fit(text(deployed_rows),target(deployed_rows),model__sample_weight=weights(deployed_rows))
    references=list(dict.fromkeys(r['description'] for r in deployed_rows if not r['source'].endswith('::ocr_aug')))
    bundle={'pipeline':final,'name':winner,'version':7,'labels':CATEGORIES,'dataset_sha256':fingerprint,'contextual':True,
            'reference_vectors':final.named_steps['tfidf'].transform(references),
            'confidence_policy':{k:policy[k] for k in ['probability','margin','similarity']}}
    bundle['confidence_policy']['minimum_letters']=3
    original=list(csv.DictReader((ROOT/'data/processed/expenses.csv').open(encoding='utf-8')))
    old_test={text_key(r['description']) for r in original if r['split']=='test'}
    old_train={text_key(r['description']) for r in original if r['split']!='test'}
    legacy=[r for r in subsets['test'] if text_key(r['description']) in old_test and text_key(r['description']) not in old_train]
    new_ner=[r for r in subsets['test'] if r['source'].startswith('gururaser/') and text_key(r['description']) not in old_train]
    new_coru=[r for r in subsets['test'] if r['source']=='Timokerr/CORU' and text_key(r['description']) not in old_train]
    comparisons={}
    for name,rows in [('original_text',legacy),('ocr_stress',legacy),('new_ner',new_ner),('new_coru',new_coru)]:
        questions=text(rows);truth=target(rows)
        if name=='ocr_stress':questions=[ocr_variant(t,1) for t in questions]
        if not rows:raise ValueError('Empty independent benchmark: '+name)
        macro_labels=sorted(set(truth))
        comparisons[name]={'rows':len(rows),'before':score(truth,before['pipeline'].predict(questions),macro_labels),
                           'after':score(truth,final.predict(questions),macro_labels),'macro_labels':macro_labels,
                           'sha256':hashlib.sha256(json.dumps(list(zip(questions,truth)),ensure_ascii=False).encode()).hexdigest()}
        print(name,json.dumps(comparisons[name]),flush=True)
    diagnostics=json.loads((ROOT/'data/evaluation/context-v6/diagnostics.json').read_text(encoding='utf-8'))
    diagnostics.extend({'description':t,'category':c,'kind':'user_category_policy'} for t,c in [
        ('Adidas Ultraboost kadın koşu ayakkabısı 39','Giyim'),('Su geçirmez outdoor dağcı botu 43','Giyim'),
        ('Maybelline mat likit ruj 6 ml','Sağlık'),('Loreal fondöten 30 ml','Sağlık'),('Cilt bakım nemlendirici yüz kremi','Sağlık')])
    dy,dc,dm,ds,accepted=accepted_predictions(bundle,[r['description'] for r in diagnostics])
    for i,row in enumerate(diagnostics):
        row.update(predicted_category=str(dy[i]) if accepted[i] else None,confidence=float(dc[i]),similarity=float(ds[i]))
        row['passed']=row['predicted_category']==row['category']
    gates={'fixed_accuracy_no_regression':comparisons['original_text']['after']['accuracy']>=comparisons['original_text']['before']['accuracy']-.005,
           'fixed_f1_no_regression':comparisons['original_text']['after']['f1']>=comparisons['original_text']['before']['f1']-.01,
           'ocr_stress_no_regression':comparisons['ocr_stress']['after']['accuracy']>=comparisons['ocr_stress']['before']['accuracy']-.005,
           'ner_improves':comparisons['new_ner']['after']['accuracy']>comparisons['new_ner']['before']['accuracy'],
           'new_categories_correct':all(r['passed'] for r in diagnostics if r['kind']=='user_category_policy'),
           'bread_contexts_preserved':all(diagnostics[i]['passed'] for i in [0,1,4]),
           'unknowns_abstain':all(r['passed'] for r in diagnostics if r['kind']=='unknown')}
    result=results[winner];result['test']=metrics(target(subsets['test']),final.predict(text(subsets['test'])))
    result['classification_report']=classification_report(target(subsets['test']),final.predict(text(subsets['test'])),labels=CATEGORIES,zero_division=0,output_dict=True)
    report={'created_at':datetime.now(timezone.utc).isoformat(),'winner':winner,'labels':CATEGORIES,'version':7,
            'dataset_sha256':fingerprint,'split_counts':{s:len(r) for s,r in subsets.items()},'source_counts':dict(Counter(r['source'] for r in base)),
            'training_rows_with_augmentation':len(training),'deployment_rows_with_augmentation':len(deployed_rows),
            'synthetic_only':False,'models':{winner:result},'candidate_validation':results,'comparisons':comparisons,
            'diagnostics':diagnostics,'confidence_policy':policy,'acceptance_gates':gates,'deployed':False,
            'selection':'Mean original/OCR validation macro F1; no test-based selection. Final refit train+validation only.',
            'label_policy':'Fixed 12 labels; footwear=Giyim, cosmetics=Sağlık. Original cosmetic labels migrated from source category paths.',
            'additional_data':json.loads((REPORTS/'additional-data-v7.json').read_text(encoding='utf-8')),
            'taxonomy_change':'12 kategori korunur; kozmetik ve saç/cilt bakım kaynak etiketleri Sağlık olarak güncellendi.',
            'deployment':{'version':7,'training_splits':['train','validation'],'reference_count':len(references),'encoder':'word/character TF-IDF + logistic regression'},
            'limitation':'Source labels are not independently verified; NER is synthetic. CORU classifier input is Latin-only. OCR stress is synthetic text, not full-photo accuracy. Policy thresholds selected before final refit are not calibrated afterward. Comparisons share the same updated category labels; do not compare directly to historical v6 scores with older cosmetic labels.'}
    (folder/'classification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    joblib.dump(bundle,MODELS/'context-v7.joblib')
    if deploy and all(gates.values()):
        path=MODELS/'classifier.pending.joblib';shutil.copy2(MODELS/'context-v7.joblib',path);path.replace(MODELS/'classifier.joblib')
        report['deployed']=True
        for p in [folder/'classification.json',REPORTS/'classification.json']:p.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'gates':gates,'deployed':report['deployed'],'diagnostics':diagnostics},ensure_ascii=False),flush=True)
    if deploy and not all(gates.values()):raise SystemExit('Candidate not deployed: acceptance gates failed')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--deploy',action='store_true');args=parser.parse_args();main(args.deploy)
