"""Dış kaynak tutarlarıyla kaynak/kategori ölçeğinden bağımsız anomali modeli."""
import csv
import json
from collections import defaultdict
from datetime import datetime

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_fscore_support,roc_auc_score

from src.config import ROOT,MODELS,REPORTS


def normalize_amounts(history,amounts):
    logs=np.log(np.maximum(np.asarray(history,dtype=float),1e-8))
    center=float(np.median(logs))
    scale=max(float(np.median(np.abs(logs-center)))*1.4826,.20)
    return ((np.log(np.maximum(np.asarray(amounts,dtype=float),1e-8))-center)/scale).reshape(-1,1)


def parse_reference_date(value):
    for pattern in ['%m/%d/%Y','%m/%d/%Y %H:%M','%Y-%m-%d %H:%M:%S %z']:
        try:return datetime.strptime(value,pattern).replace(tzinfo=None)
        except ValueError:pass
    return datetime.fromisoformat(value).replace(tzinfo=None)


def main():
    groups=defaultdict(list)
    with (ROOT/'data/processed/reference-amounts.csv').open(encoding='utf-8',newline='') as file:
        for row in csv.DictReader(file):groups[(row['source'],row['original_category'],row['currency'])].append(row)
    training=[];validation=[];testing=[];cohorts=[]
    for key,rows in sorted(groups.items()):
        if len(rows)<15:continue
        # Kaynak içindeki tarihler: ISO için sözlüksel; diğerleri gerçek parse.
        rows.sort(key=lambda r:parse_reference_date(r['date']))
        n=len(rows); a=max(8,int(n*.6)); b=max(a+1,int(n*.8))
        train=[float(r['amount']) for r in rows[:a]]
        val=[float(r['amount']) for r in rows[a:b]]
        test=[float(r['amount']) for r in rows[b:]]
        if not val or not test:continue
        training.extend(normalize_amounts(train,train).ravel())
        validation.extend(normalize_amounts(train,val).ravel())
        testing.extend(normalize_amounts(train,test).ravel())
        cohorts.append({'source':key[0],'category':key[1],'currency':key[2],'train':len(train),'validation':len(val),'test':len(test)})
    x=np.array(training).reshape(-1,1); val=np.array(validation).reshape(-1,1);test=np.array(testing).reshape(-1,1)
    if len(x)<50:raise ValueError('Anomali eğitimi için yeterli kohort yok.')
    # Gerçek kayıtlarda anomali etiketi yok. Ayrı, kontrollü uç-tutar deneyinde
    # eşik seçilir; bu etiketler gerçek dolandırıcılık/anomali etiketi değildir.
    rng=np.random.default_rng(42)
    def benchmark(values):
        selected=values[np.abs(values[:,0])<2.5][:300]
        injected=rng.uniform(7,12,size=(max(20,len(selected)//5),1))
        return np.r_[selected,injected],np.r_[np.zeros(len(selected)),np.ones(len(injected))]
    vx,vy=benchmark(val);tx,ty=benchmark(test)
    experiments={};models={}
    for contamination in [.02,.03,.05]:
        model=IsolationForest(n_estimators=200,contamination=contamination,random_state=42).fit(x)
        pred=(model.predict(vx)==-1).astype(int)
        p,r,f,_=precision_recall_fscore_support(vy,pred,average='binary',zero_division=0)
        experiments[str(contamination)]={'precision':float(p),'recall':float(r),'f1':float(f)};models[str(contamination)]=model
    best=max(experiments,key=lambda c:experiments[c]['f1']);model=models[best]
    pred=(model.predict(tx)==-1).astype(int)
    p,r,f,_=precision_recall_fscore_support(ty,pred,average='binary',zero_division=0)
    MODELS.mkdir(exist_ok=True)
    joblib.dump({'model':model,'version':3,'feature':'source/category robust log z-score','min_history':15},MODELS/'anomaly.joblib')
    report={'training_sources':sorted({c['source'] for c in cohorts}),'training_rows':len(x),'validation_rows':len(val),'test_rows':len(test),'cohorts':cohorts,
            'validation_experiments':experiments,'selected_contamination':float(best),'test':{'precision':float(p),'recall':float(r),'f1':float(f),'roc_auc':float(roc_auc_score(ty,-model.score_samples(tx)))},
            'evaluation_type':'controlled_extreme_z_injection','unlabeled_source_test_outlier_rate':float(np.mean(model.predict(test)==-1)),
            'limitation':'Model dört Kaggle kaynağının kaynak/kategori/para birimi içinde normalize edilmiş tutarlarıyla eğitildi. Kaynakların tamamının gerçek olduğu doğrulanmadı. P/R/F1/AUC yalnız kontrollü z-puanı enjeksiyonuna aittir; gerçek anomali doğruluğu değildir. Ham döviz tutarları TRY ile birleştirilmez.'}
    (REPORTS/'anomaly.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (REPORTS/'reference-v3').mkdir(exist_ok=True)
    (REPORTS/'reference-v3/anomaly.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['training_sources','training_rows','validation_rows','test_rows','test']},ensure_ascii=False))


if __name__=='__main__':main()
