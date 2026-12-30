import json
import os
from collections import Counter
from datetime import datetime, timezone

import joblib
import numpy as np
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.metrics import accuracy_score, precision_recall_fscore_support, classification_report, confusion_matrix

from scripts.prepare_data import prepare
from src.classification import candidates,feature_transformer,text_features
from src.config import MODELS, REPORTS, CATEGORIES,ROOT


def metrics(y, prediction):
    p, r, f, _ = precision_recall_fscore_support(y, prediction, average="macro", zero_division=0)
    return dict(accuracy=accuracy_score(y, prediction), precision=float(p), recall=float(r), f1=float(f))


def train():
    run_name=os.getenv('FINTRACK_TRAINING_RUN','reference-v3')
    version=4 if run_name=='hulusiaa-v4' else 3
    rows, fingerprint = prepare()
    subsets = {split: [r for r in rows if r["split"] == split] for split in ("train", "validation", "test")}
    fitted, results = {}, {}
    for name, pipeline in candidates().items():
        print(f'Training {name}: {len(subsets["train"])} rows',flush=True)
        if name=='calibrated_svm':
            records=subsets['train']
            pipeline.named_steps['model'].cv=list(StratifiedGroupKFold(3,shuffle=True,random_state=42).split([r['description'] for r in records],[r['category'] for r in records],[r['group'] for r in records]))
        pipeline.fit([r["description"] for r in subsets["train"]], [r["category"] for r in subsets["train"]])
        results[name] = {"validation": metrics([r["category"] for r in subsets["validation"]], pipeline.predict([r["description"] for r in subsets["validation"]]))}
        fitted[name] = pipeline
        print(name,results[name],flush=True)
    vector_sets={}
    indices={s:np.array([i for i,r in enumerate(rows) if r['split']==s]) for s in subsets}
    for model_dir,prefix,name_prefix in [('models/embedding','','minilm'),('models/embedding-e5','query: ','e5')]:
        if not (ROOT/model_dir/'model.onnx').exists():continue
        from src.embeddings import SentenceEncoder
        encoder=SentenceEncoder(model_dir=model_dir,prefix=prefix)
        embedding_vectors=None
        cache=ROOT/f'data/processed/embedding-{name_prefix}.npz'
        if cache.exists():
            with np.load(cache,allow_pickle=False) as data:
                if str(data['fingerprint'])==fingerprint:embedding_vectors=data['vectors']
        if embedding_vectors is None:
            print(f'{name_prefix}: çok dilli eğitim özellikleri hesaplanıyor…',flush=True)
            embedding_vectors=encoder.transform([r['description'] for r in rows])
            np.savez_compressed(cache,fingerprint=np.array(fingerprint),vectors=embedding_vectors)
        vector_sets[model_dir]=embedding_vectors
        for c in [1,3,10]:
            name=f'{name_prefix}_logistic_c{c}'
            print(f'Training {name}',flush=True)
            estimator=LogisticRegression(C=c,max_iter=2000,random_state=42)
            estimator.fit(embedding_vectors[indices['train']],[r['category'] for r in subsets['train']])
            pipeline=Pipeline([('embedding',encoder),('model',estimator)])
            results[name]={'validation':metrics([r['category'] for r in subsets['validation']],estimator.predict(embedding_vectors[indices['validation']]))}
            fitted[name]=pipeline
            print(name,results[name],flush=True)
    if 'models/embedding-e5' in vector_sets:
        from src.embeddings import HybridEncoder
        from scipy.sparse import hstack,csr_matrix
        train_texts=[r['description'] for r in subsets['train']]
        lexical=text_features().fit(train_texts)
        lexical_vectors=lexical.transform([r['description'] for r in rows])
        for weight in [1,2,4]:
            encoder=HybridEncoder(semantic_weight=weight)
            encoder.lexical_=lexical
            combined=hstack([lexical_vectors,csr_matrix(vector_sets['models/embedding-e5']*weight)],format='csr')
            vector_sets[encoder.vector_key]=combined
            for c in [3,10,30]:
                name=f'hybrid_e5_w{weight}_c{c}'
                print(f'Training {name}',flush=True)
                estimator=LogisticRegression(C=c,max_iter=2000,random_state=42)
                estimator.fit(combined[indices['train']],[r['category'] for r in subsets['train']])
                fitted[name]=Pipeline([('embedding',encoder),('model',estimator)])
                results[name]={'validation':metrics([r['category'] for r in subsets['validation']],estimator.predict(combined[indices['validation']]))}
                print(name,results[name],flush=True)
    # Automatic labelling abstains without a probability; raw SVM remains a benchmark.
    eligible=[name for name in results if hasattr(fitted[name],'predict_proba')]
    winner = max(eligible, key=lambda k: results[k]["validation"]["f1"])
    row_indices={id(row):i for i,row in enumerate(rows)}
    def predict_records(pipeline,records):
        if 'embedding' in pipeline.named_steps:
            selected=[row_indices[id(row)] for row in records]
            vectors=vector_sets[pipeline.named_steps['embedding'].vector_key]
            return pipeline.named_steps['model'].predict(vectors[selected])
        return pipeline.predict([r['description'] for r in records])
    # Test seti yalnızca seçim tamamlandıktan sonra değerlendirilir.
    for name, pipeline in fitted.items():
        truth = [r["category"] for r in subsets["test"]]
        prediction = predict_records(pipeline,subsets['test'])
        results[name]["test"] = metrics(truth, prediction)
        results[name]["classification_report"] = classification_report(truth, prediction, zero_division=0, output_dict=True)
        results[name]["confusion_matrix"] = confusion_matrix(truth, prediction, labels=CATEGORIES).tolist()
        results[name]["by_source"] = {}
        for source in sorted({r["source"] for r in subsets["test"]}):
            selected = [r for r in subsets["test"] if r["source"] == source]
            results[name]["by_source"][source] = metrics([r["category"] for r in selected], predict_records(pipeline,selected))
    # Değerlendirilen ağırlıklar kaydedilir; test kümesi eğitime dahil edilmez.
    MODELS.mkdir(exist_ok=True)
    REPORTS.mkdir(exist_ok=True)
    # Dağıtım için train+validation; bağımsız test yine eğitim dışında kalır.
    deployment_rows = subsets["train"] + subsets["validation"]
    texts = [r["description"] for r in deployment_rows]
    if 'embedding' in fitted[winner].named_steps:
        encoder=fitted[winner].named_steps['embedding']
        c=fitted[winner].named_steps['model'].C
        estimator=LogisticRegression(C=c,max_iter=2000,random_state=42)
        deployment_indices=np.r_[indices['train'],indices['validation']]
        if hasattr(encoder,'semantic_weight'):
            deployed_encoder=HybridEncoder(semantic_weight=encoder.semantic_weight).fit(texts)
            reference_vectors=hstack([deployed_encoder.lexical_.transform(texts),csr_matrix(vector_sets[encoder.model_dir][deployment_indices]*encoder.semantic_weight)],format='csr')
            encoder=deployed_encoder
        else:reference_vectors=vector_sets[encoder.model_dir][deployment_indices]
        estimator.fit(reference_vectors,[r['category'] for r in deployment_rows])
        deployed=Pipeline([('embedding',encoder),('model',estimator)])
    else:
        deployed = candidates()[winner]
        if winner=='calibrated_svm':
            deployed.named_steps['model'].cv=list(StratifiedGroupKFold(3,shuffle=True,random_state=42).split(texts,[r['category'] for r in deployment_rows],[r['group'] for r in deployment_rows]))
        deployed.fit(texts, [r["category"] for r in deployment_rows])
        reference_vectors=feature_transformer(deployed).transform(texts)
    bundle={"pipeline":deployed,"name":winner,"version":version,"dataset_sha256":fingerprint,"reference_vectors":reference_vectors}
    fixed_path=ROOT/'data/evaluation/reference-v3/test.jsonl'
    comparison=None
    if fixed_path.exists() and (MODELS/'archive/before-reference-v3.joblib').exists():
        frozen=[json.loads(line) for line in fixed_path.read_text(encoding='utf-8').splitlines() if line.strip()]
        train_descriptions={r['description'] for r in deployment_rows}
        if any(r['description'] in train_descriptions for r in frozen):raise ValueError('Sabit test eğitim verisine sızdı.')
        before=joblib.load(MODELS/'archive/before-reference-v3.joblib')['pipeline']
        questions=[r['description'] for r in frozen];truth=[r['category'] for r in frozen]
        comparison={'rows':len(frozen),'before':metrics(truth,before.predict(questions)),'after':metrics(truth,deployed.predict(questions)),
                    'scope':'Aynı sabit test; her iki dağıtım modeli train+validation ile eğitildi. Sözlük ve kişisel düzeltmeler kapalıdır. Başlangıç testinin çoğunluğu sentetiktir.'}
    temporary=MODELS/'classifier.pending.joblib'
    joblib.dump(bundle,temporary);temporary.replace(MODELS/'classifier.joblib')
    report = {"created_at": datetime.now(timezone.utc).isoformat(), "winner": winner, "selection": "validation macro F1 among models supporting predict_proba (required for abstention)", "dataset_sha256": fingerprint,
              "split_counts": {k: len(v) for k, v in subsets.items()}, "source_counts": dict(Counter(r["source"] for r in rows)),
              "synthetic_only": all(r["synthetic"] for r in rows), "labels": CATEGORIES, "models": results,
              "same_test_comparison":comparison,
              "provenance_counts":dict(Counter('synthetic' if r['synthetic'] is True else 'reported_non_synthetic' if r['synthetic'] is False else 'unknown' for r in rows)),
              "deployment":{"version":version,"encoder":fitted[winner].named_steps['embedding'].model_dir if 'embedding' in fitted[winner].named_steps else 'word + character TF-IDF',"training_splits":["train","validation"],"rows":len(deployment_rows),"product_catalog":True,"abstention":True,"note":"Tablodaki test skorları yalnız train ile eğitilen ML modellerine aittir; ürün sözlüğü ve kullanıcı düzeltmeleri bu benchmarka katılmaz."},
              "limitation": "Sentetik ürün ailesi ayrımı gerçek Türkçe fiş başarısını kanıtlamaz; bağımsız gerçek fiş testi gereklidir."}
    (REPORTS / "classification.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    archive=REPORTS/run_name;archive.mkdir(exist_ok=True)
    (archive/'classification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    from scripts.evaluate import evaluate_rag,evaluate_anomaly
    evaluate_rag()
    if (ROOT/'data/processed/reference-amounts.csv').exists():
        from scripts.train_reference_anomaly import main as train_anomaly
        train_anomaly()
    else:evaluate_anomaly()
    print(json.dumps({"winner": winner, "test": results[winner]["test"], "rows": report["split_counts"]}, ensure_ascii=False))
    return report


if __name__ == "__main__":
    train()
