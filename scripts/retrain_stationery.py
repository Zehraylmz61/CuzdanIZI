"""Refit the deployed NB architecture for the explicit 12-category taxonomy."""
import json
import shutil
from collections import Counter
from datetime import datetime,timezone

import joblib
from sklearn.metrics import classification_report,confusion_matrix

from scripts.prepare_data import prepare
from scripts.train import metrics
from src.classification import candidates,feature_transformer
from src.config import MODELS,REPORTS,ROOT,CATEGORIES

def main():
    archive=MODELS/'archive/before-stationery-v5.joblib'
    folder=REPORTS/'stationery-v5';folder.mkdir(parents=True,exist_ok=True)
    if not archive.exists():
        shutil.copy2(MODELS/'classifier.joblib',archive)
        shutil.copy2(REPORTS/'classification.json',folder/'before-classification.json')
    rows,fingerprint=prepare()
    subsets={s:[r for r in rows if r['split']==s] for s in ['train','validation','test']}
    name='complement_nb';pipeline=candidates()[name]
    texts=lambda records:[r['description'] for r in records]
    labels=lambda records:[r['category'] for r in records]
    print('Training existing ComplementNB for 12 labels',flush=True)
    pipeline.fit(texts(subsets['train']),labels(subsets['train']))
    result={s:metrics(labels(subsets[s]),pipeline.predict(texts(subsets[s]))) for s in ['validation','test']}
    prediction=pipeline.predict(texts(subsets['test']))
    result['classification_report']=classification_report(labels(subsets['test']),prediction,labels=CATEGORIES,zero_division=0,output_dict=True)
    result['confusion_matrix']=confusion_matrix(labels(subsets['test']),prediction,labels=CATEGORIES).tolist()
    result['by_source']={}
    for source in sorted({r['source'] for r in subsets['test']}):
        records=[r for r in subsets['test'] if r['source']==source]
        result['by_source'][source]=metrics(labels(records),pipeline.predict(texts(records)))
    deployed=subsets['train']+subsets['validation']
    pipeline=candidates()[name].fit(texts(deployed),labels(deployed))
    bundle={'pipeline':pipeline,'name':name,'version':5,'labels':CATEGORIES,'dataset_sha256':fingerprint,
            'reference_vectors':feature_transformer(pipeline).transform(texts(deployed))}
    report={'created_at':datetime.now(timezone.utc).isoformat(),'winner':name,
            'selection':'Previously deployed algorithm retained (ComplementNB alpha=0.3); refitted for the user-requested taxonomy, no new hyperparameter search.',
            'dataset_sha256':fingerprint,'split_counts':{s:len(r) for s,r in subsets.items()},
            'source_counts':dict(Counter(r['source'] for r in rows)),'synthetic_only':all(r['synthetic'] for r in rows),
            'labels':CATEGORIES,'models':{name:result},
            'hulusiaa_data':json.loads((REPORTS/'hulusiaa-data.json').read_text(encoding='utf-8')),
            'taxonomy_change':'Kırtasiye ayrı kategori oldu. Önceki Eğitim etiketli defter/kalem/etiket/yapıştırıcı ürünleri yeniden eşlendi; v4 skorları farklı etiket şeması nedeniyle doğrudan karşılaştırılmaz.',
            'deployment':{'version':5,'encoder':'word + character TF-IDF','training_splits':['train','validation'],'rows':len(deployed),'product_catalog':True,'abstention':True},
            'limitation':'Kaynak ürün metinleri ve sentetik varyantlar; OCR veya görülmemiş market başarısı ölçümü değildir.'}
    pending=MODELS/'classifier.pending.joblib';joblib.dump(bundle,pending);pending.replace(MODELS/'classifier.joblib')
    for path in [REPORTS/'classification.json',folder/'classification.json']:
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    from scripts.evaluate import evaluate_rag
    evaluate_rag()
    print(json.dumps({'rows':report['split_counts'],'metrics':{s:result[s] for s in ['validation','test']},'stationery':result['classification_report']['Kırtasiye']},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
