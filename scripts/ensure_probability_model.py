"""Promote the best validation model usable with the existing abstention policy.

Migration for a training job started before the probability eligibility guard.
Raw LinearSVC remains in the benchmark; it cannot auto-label through Classifier.
"""
import json

import joblib
import numpy as np
from scipy.sparse import csr_matrix,hstack
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline

from scripts.prepare_data import build_rows
from src.classification import candidates,feature_transformer
from src.config import ROOT,MODELS,REPORTS
from src.embeddings import SentenceEncoder,HybridEncoder

def main():
    bundle=joblib.load(MODELS/'classifier.joblib')
    if hasattr(bundle['pipeline'],'predict_proba'):return
    report=json.loads((REPORTS/'classification.json').read_text(encoding='utf-8'))
    classical=candidates()
    eligible=[name for name in report['models'] if name not in classical or hasattr(classical[name],'predict_proba')]
    winner=max(eligible,key=lambda name:report['models'][name]['validation']['f1'])
    rows=build_rows();selected=[i for i,r in enumerate(rows) if r['split'] in {'train','validation'}]
    records=[rows[i] for i in selected];texts=[r['description'] for r in records];truth=[r['category'] for r in records]
    print(f'Best probability-capable model by validation: {winner}',flush=True)
    if winner in classical:
        pipeline=classical[winner]
        if winner=='calibrated_svm':
            pipeline.named_steps['model'].cv=list(StratifiedGroupKFold(3,shuffle=True,random_state=42).split(texts,truth,[r['group'] for r in records]))
        pipeline.fit(texts,truth);references=feature_transformer(pipeline).transform(texts)
        encoder_name='word + character TF-IDF'
    else:
        prefix='e5' if winner.startswith(('hybrid','e5')) else 'minilm'
        model_dir='models/embedding-e5' if prefix=='e5' else 'models/embedding'
        if winner.startswith('hybrid'):
            weight=int(winner.split('_w')[1].split('_')[0]);encoder=HybridEncoder(semantic_weight=weight).fit(texts)
        else:encoder=SentenceEncoder(model_dir=model_dir,prefix='query: ' if prefix=='e5' else '')
        with np.load(ROOT/f'data/processed/embedding-{prefix}.npz',allow_pickle=False) as data:
            assert str(data['fingerprint'])==bundle['dataset_sha256']
            references=data['vectors'][selected]
        if winner.startswith('hybrid'):
            references=hstack([encoder.lexical_.transform(texts),csr_matrix(references*encoder.semantic_weight)],format='csr')
        estimator=LogisticRegression(C=int(winner.rsplit('_c',1)[1]),max_iter=2000,random_state=42).fit(references,truth)
        pipeline=Pipeline([('embedding',encoder),('model',estimator)]);encoder_name=model_dir
    report['unconstrained_winner']=report['winner'];report['winner']=winner
    report['selection']='validation macro F1 among models supporting predict_proba (required for abstention)'
    report['deployment']['encoder']=encoder_name
    bundle.update(pipeline=pipeline,name=winner,reference_vectors=references)
    pending=MODELS/'classifier.pending.joblib';joblib.dump(bundle,pending);pending.replace(MODELS/'classifier.joblib')
    (REPORTS/'classification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':main()
