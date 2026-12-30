"""Learned word/character context for noisy Turkish receipt descriptions."""
import re

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.pipeline import FeatureUnion,Pipeline
from sklearn.linear_model import LogisticRegression
from sklearn.metrics.pairwise import cosine_similarity

from src.text import normalize


def receipt_text(text):
    # Category-independent normalization. No product words or category rules.
    text=normalize(text)
    text=re.sub(r'\d+(?:[.,]\d+)?',' ',text)
    return re.sub(r'\s+',' ',re.sub(r'[^a-z ]',' ',text)).strip()


def contextual_pipeline(c=4):
    features=FeatureUnion([
        ('chars',TfidfVectorizer(preprocessor=receipt_text,analyzer='char',ngram_range=(3,6),
                               min_df=2,max_features=160000,sublinear_tf=True,dtype=np.float32)),
        ('words',TfidfVectorizer(preprocessor=receipt_text,ngram_range=(1,2),min_df=1,
                               max_features=70000,sublinear_tf=True,dtype=np.float32)),
    ],transformer_weights={'chars':1.0,'words':1.0})
    return Pipeline([('tfidf',features),('model',LogisticRegression(
        C=c,solver='liblinear',class_weight='balanced',max_iter=400,random_state=42))])


def model_evidence(bundle,texts):
    """One feature pass serves probabilities and out-of-distribution evidence."""
    pipeline=bundle['pipeline'];vectors=pipeline.named_steps['tfidf'].transform(texts)
    probabilities=pipeline.named_steps['model'].predict_proba(vectors)
    order=np.argsort(probabilities,axis=1)
    best=order[:,-1];runner_up=order[:,-2]
    confidence=probabilities[np.arange(len(texts)),best]
    margin=confidence-probabilities[np.arange(len(texts)),runner_up]
    similarities=[]
    for offset in range(0,len(texts),64):
        similarities.extend(cosine_similarity(vectors[offset:offset+64],bundle['reference_vectors']).max(axis=1))
    classes=pipeline.named_steps['model'].classes_
    return classes[best],confidence,margin,np.asarray(similarities)


def accepted_predictions(bundle,texts):
    labels,confidence,margin,similarity=model_evidence(bundle,texts)
    policy=bundle['confidence_policy']
    accepted=(confidence>=policy['probability']) & (margin>=policy['margin']) & (similarity>=policy['similarity'])
    minimum=policy.get('minimum_letters',0)
    if minimum:
        accepted &= np.asarray([sum(c.isalpha() for c in receipt_text(t))>=minimum for t in texts])
    return labels,confidence,margin,similarity,accepted
