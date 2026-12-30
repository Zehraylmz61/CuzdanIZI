"""Compare archived and current deployment on identical, immutable benchmarks."""
import hashlib
import json

import joblib
from sklearn.metrics import accuracy_score,precision_recall_fscore_support,classification_report

from scripts.prepare_data import build_rows
from src.config import ROOT,MODELS,REPORTS
from src.text import normalize

def score(truth,prediction,labels):
    p,r,f,_=precision_recall_fscore_support(truth,prediction,labels=labels,average='macro',zero_division=0)
    return {'accuracy':float(accuracy_score(truth,prediction)),'precision':float(p),'recall':float(r),'f1':float(f)}

def main():
    from scripts.ensure_probability_model import main as ensure_probability
    ensure_probability()
    folder=REPORTS/'hulusiaa-v4'
    baseline=json.loads((folder/'baseline.json').read_text(encoding='utf-8'))
    before=joblib.load(MODELS/'archive/before-hulusiaa-v4.joblib')
    after=joblib.load(MODELS/'classifier.joblib')
    rows=build_rows()
    report=json.loads((REPORTS/'classification.json').read_text(encoding='utf-8'))
    def predict(bundle,records):
        texts=[r['description'] for r in records]
        # Always use real inference. Dynamic quantization can depend on batch padding;
        # cached training vectors are not interchangeable with deployment predictions.
        return bundle['pipeline'].predict(texts)
    fixed=[json.loads(s) for s in (ROOT/'data/evaluation/reference-v3/test.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
    added=[r for r in rows if r['split']=='test' and r['source'].startswith('Hulusiaa/')]
    trained={normalize(r['description']) for r in rows if r['split']!='test'}
    comparisons={}
    for name,records in {'original_fixed_test':fixed,'new_product_family_test':added}.items():
        assert not trained.intersection(normalize(r['description']) for r in records),'Test leakage'
        digest=hashlib.sha256(json.dumps(records,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
        assert digest==baseline['benchmarks'][name]['sha256'],'Frozen benchmark changed'
        truth=[r['category'] for r in records];labels=sorted(set(truth))
        previous=predict(before,records);current=predict(after,records)
        comparisons[name]={'rows':len(records),'sha256':digest,'macro_labels':labels,
                          'before':score(truth,previous,labels),'after':score(truth,current,labels),
                          'classification_report':classification_report(truth,current,labels=labels,output_dict=True,zero_division=0)}
        baseline['benchmarks'][name]['metrics']=comparisons[name]['before']
        baseline['benchmarks'][name]['macro_labels']=labels
        with (folder/(name+'-predictions.jsonl')).open('w',encoding='utf-8') as file:
            for row,p,c in zip(records,previous,current):
                file.write(json.dumps({'description':row['description'],'source':row['source'],'expected':row['category'],
                                       'before':str(p),'after':str(c)},ensure_ascii=False)+'\n')
    comparison={'before_model':before['name'],'after_model':after['name'],'comparisons':comparisons,
                'scope':'Aynı testler, arşivli önceki dağıtım modeli ve yeni dağıtım modeli; sözlük/feedback kapalı. Macro etiket listesi her test için sabittir. Eski test çoğunlukla sentetik; yeni ürün etiketleri insan tarafından bağımsız doğrulanmış değildir. Market bağımsızlığı bilinmiyor.'}
    baseline['macro_policy']='Fixed labels present in each benchmark truth, identical for both models.'
    (folder/'baseline.json').write_text(json.dumps(baseline,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'comparison.json').write_text(json.dumps(comparison,ensure_ascii=False,indent=2),encoding='utf-8')
    report['hulusiaa_comparison']=comparison
    report['same_test_comparison']={k:v for k,v in comparisons['original_fixed_test'].items() if k in {'rows','before','after'}}
    report['same_test_comparison']['scope']=comparison['scope']
    report['hulusiaa_data']=json.loads((REPORTS/'hulusiaa-data.json').read_text(encoding='utf-8'))
    for path in [REPORTS/'classification.json',folder/'classification.json']:
        path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({name:{k:v for k,v in result.items() if k in {'rows','before','after'}} for name,result in comparisons.items()},ensure_ascii=False),flush=True)
    return comparison

if __name__=='__main__':main()
