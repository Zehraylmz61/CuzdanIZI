"""Deterministic OCR augmentation after the original family split is frozen."""
import hashlib
import json
import random
import re

from src.contextual import receipt_text
from src.text import normalize


def ocr_variant(text,mode=0):
    rng=random.Random(int(hashlib.sha256(text.encode()).hexdigest()[:12],16)+mode)
    value=normalize(text)
    tokens=re.findall(r'[a-z]+|\d+(?:[.,]\d+)?',value)
    if mode==0:
        return ''.join(tokens).upper()
    # Missing spaces and internal vowels affect every category, not only food.
    edited=[]
    for token in tokens:
        if len(token)>6 and rng.random()<.55:
            token=''.join(c for i,c in enumerate(token) if i in (0,len(token)-1) or c not in 'aeiou' or rng.random()>.22)
        edited.append(token)
    return ''.join(token+(' ' if rng.random()<.25 else '') for token in edited).strip().upper()


def text_key(text):
    value=normalize(text)
    value=re.sub(r'(?<=[a-z])(?=\d)|(?<=\d)(?=[a-z])',' ',value)
    value=re.sub(r'\b\d+(?:[.,]\d+)?\s*(?:kg|gr|ml|lt|cl|g|l|adet|ad|li|lu)\b',' ',value)
    return receipt_text(value).replace(' ','')


def prepare_context_rows(base,extra):
    # The base CSV is an immutable input here. All derived spellings retain its
    # source/group/split; validation/test OCR variants never enter training.
    heldout={text_key(r['description']) for r in base if r['split']!='train'}
    training=[];seen={};quarantined=[]
    def add(row):
        key=receipt_text(row['description'])
        if not key or text_key(row['description']) in heldout:
            return
        if key in seen:
            if seen[key]!=row['category']:quarantined.append(row)
            return
        seen[key]=row['category'];training.append(row)
    for row in base:
        if row['split']!='train':continue
        add(dict(row))
        for mode in (0,1):
            add({**row,'description':ocr_variant(row['description'],mode),'source':row['source']+'::ocr_aug','synthetic':True})
    for row in extra:
        if row['split']!='train':continue
        add(dict(row))
        for mode in (0,1):
            add({**row,'description':ocr_variant(row['description'],mode),'synthetic':True})
    return training,quarantined
