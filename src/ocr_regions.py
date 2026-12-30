"""Düşük güvenli fiziksel satırları sınırlı sayıda tekrar okur."""
import re
from collections import Counter
from difflib import SequenceMatcher

import cv2
import numpy as np

from src.receipt_parser import MONEY, DATE, parse_receipt
from src.receipt_roles import line_role
from src.text import normalize,money_cents
from src.ocr_layout import AMOUNTS,group_text_rows,price_token


def readable_tokens(text):
    return [token for token in re.findall(r'[a-z]+',normalize(text)) if len(token)>=4]


def preserves_readable_words(original,candidates):
    """A high score on a short crop must not erase readable product names."""
    found=readable_tokens(' '.join(w['text'] for w in candidates))
    anchors=[t for w in original if w['confidence']>=90 for t in readable_tokens(w['text'])]
    return all(any(SequenceMatcher(None,token,new).ratio()>=.72 for new in found) for token in anchors)


def preserves_description(original,candidate):
    letters=sum(c.isalpha() for c in original)
    return letters<8 or sum(c.isalpha() for c in candidate)>=max(4,letters*.45)


def physical_rows(words):
    return group_text_rows(words)


def suspect_rows(words,limit=6):
    rows=physical_rows(words)
    text='\n'.join(r['text'] for r in rows);parsed=parse_receipt(text)
    dates=set(DATE.findall(text))
    suspects=[]
    for row in rows:
        # A curved line joined by horizontal evidence cannot be safely fed as
        # one straight recognition strip. Keep its independently read boxes.
        if row.get('price_alignment')=='horizontal':continue
        reason=None
        anchors=[words[i] for i in row['indices']]
        if row['confidence']<86:reason='low_confidence'
        if len(dates)>1 and DATE.search(row['text']):reason='conflicting_dates'
        if parsed['document_total_cents'] is None and re.search(r'\btop',normalize(row['text'])):reason='missing_total'
        uncertain_money=any(w['confidence']<94 and MONEY.search(w['text']) for w in anchors)
        if uncertain_money or (row['confidence']<94 and line_role(row['text'])[0] in {'total','payment'}):
            reason=reason or 'uncertain_amount'
        if reason and row['w']>8 and row['h']>5:
            if len(anchors)>1 and row['w']>row['height']*12 and reason not in {'missing_total','conflicting_dates'}:
                # Recognition models expect one straight text strip. A wide
                # row assembled across a fold contains independently tilted
                # strips; rectify only the weak original box and retain its
                # coordinates, never replace the whole name/VAT/price row.
                for index in row['indices']:
                    word=words[index]
                    if word['confidence']>=86 and not (word['confidence']<94 and MONEY.search(word['text'])):continue
                    fragment=physical_rows([word])[0]
                    fragment['indices']=[index]
                    field='vat' if re.fullmatch(r'\s*[%#]\s*\d{1,2}\s*',word['text']) else 'price' if price_token(word['text']) else 'description'
                    suspects.append({**fragment,'retry_field':field,
                                     'retry_reason':'uncertain_amount' if MONEY.search(word['text']) else 'low_confidence'})
            else:suspects.append({**row,'retry_reason':reason})
    if parsed['document_total_cents'] is not None and parsed['item_total_cents']!=parsed['document_total_cents']:
        # A confidently read 9,00 may actually be a clipped 59,00. The total
        # only triggers a bounded visual check; it never supplies a new digit.
        covered={i for candidate in suspects for i in candidate['indices']}
        checks=[]
        for row in rows:
            if line_role(row['text'])[0]!='product' or not any(c.isalpha() for c in row['text']):continue
            for index in row['indices']:
                word=words[index]
                if index in covered or not price_token(word['text']):continue
                fragment=physical_rows([word])[0];fragment['indices']=[index]
                checks.append({**fragment,'retry_field':'price','retry_reason':'amount_check'})
        # Missing leading digits often leave the smallest printed amounts.
        # Retain budget for other uncertain text/date/total regions as well.
        checks.sort(key=lambda r:(money_cents(AMOUNTS.search(r['text'])[0]),r['confidence']))
        suspects.extend(checks[:max(1,limit//2)])
    priorities={'conflicting_dates':0,'missing_total':1,'uncertain_amount':2,'amount_check':2,'low_confidence':3}
    return sorted(suspects,key=lambda r:(priorities[r['retry_reason']],
                  money_cents(AMOUNTS.search(r['text'])[0]) if r['retry_reason']=='amount_check' else -1,
                  r['confidence']))[:limit]


def crop_variants(pixels,row):
    pad=max(3,int(row.get('height',row['h'])*.25))
    # A detector box can start at the second digit. Read the pixels to its
    # left too, while keeping the vertical band tight to this physical row.
    left_pad=max(pad,int(row.get('height',row['h'])*1.5)) if row.get('retry_field')=='price' else pad
    slope=row.get('baseline_slope',0);left=row['x']-left_pad;right=row['x']+row['w']+pad
    top=row.get('projected_top',row['y'])-pad;bottom=row.get('projected_bottom',row['y']+row['h'])+pad
    source=np.float32([[left,top+slope*left],[right,top+slope*right],[right,bottom+slope*right],[left,bottom+slope*left]])
    width=max(2,int(right-left));height=max(2,int(bottom-top))
    target=np.float32([[0,0],[width-1,0],[width-1,height-1],[0,height-1]])
    crop=cv2.warpPerspective(pixels,cv2.getPerspectiveTransform(source,target),(width,height),borderValue=(255,255,255))
    if crop.size==0:return []
    factor=min(2.0,3200/max(crop.shape[:2]))
    resized=cv2.resize(crop,None,fx=factor,fy=factor,interpolation=cv2.INTER_CUBIC)
    gray=cv2.cvtColor(resized,cv2.COLOR_BGR2GRAY) if resized.ndim==3 else resized
    contrast=cv2.createCLAHE(clipLimit=2,tileGridSize=(8,8)).apply(gray)
    binary=cv2.adaptiveThreshold(contrast,255,cv2.ADAPTIVE_THRESH_GAUSSIAN_C,cv2.THRESH_BINARY,31,12)
    return [cv2.cvtColor(image,cv2.COLOR_GRAY2BGR) for image in (gray,contrast,binary)]


def choose_retry(original,candidates):
    def compatible_field(text):
        field=original.get('retry_field')
        if field=='vat':return bool(re.fullmatch(r'\s*[%#]\s*\d{1,2}\s*',text))
        if field=='price':return price_token(text)
        if field=='description':return not MONEY.search(text) and line_role(text)[0]=='product'
        return True
    valid=[c for c in candidates if c.get('text','').strip() and 0<=c.get('confidence',-1)<=100
           and preserves_description(original['text'],c['text']) and compatible_field(c['text'])]
    if not valid:return None
    counts=Counter(normalize(c['text']) for c in valid)
    best=max(valid,key=lambda c:(counts[normalize(c['text'])]>=2,c['confidence']))
    agreement=counts[normalize(best['text'])]>=2
    changed=normalize(best['text'])!=normalize(original['text'])
    # Tutar, tarih ve satır rolü değişimi yalnız ikinci görüntü işlemesi de
    # aynı metni okursa ve yeterli güven varsa kabul edilir.
    old_money=MONEY.search(original['text']);new_money=MONEY.search(best['text'])
    critical=(old_money.group(1) if old_money else None)!=(new_money.group(1) if new_money else None)
    critical=critical or bool(DATE.search(original['text']))
    critical=critical or line_role(original['text'])[0]!=line_role(best['text'])[0]
    critical=critical or original.get('retry_field') in {'price','vat'}
    if changed and critical and (not agreement or best['confidence']<92):return None
    same_price=(price_token(original['text']) and price_token(best['text']) and
                money_cents(AMOUNTS.search(original['text'])[0])==money_cents(AMOUNTS.search(best['text'])[0]))
    if original.get('retry_reason')=='amount_check' and (not changed or same_price):return None
    structural_consensus=agreement and original.get('retry_reason') in {'missing_total','conflicting_dates','amount_check'} and best['confidence']>=95
    if not structural_consensus and best['confidence']<max(86,original['confidence']+2):return None
    if changed and not agreement and best['confidence']<original['confidence']+8:return None
    return best


def refine_regions(pixels,words,recognize_crops,limit=6):
    rows=suspect_rows(words,limit);updated=[dict(w) for w in words];removed=set();details=[]
    for row in rows:
        variants=crop_variants(pixels,row)
        candidates=recognize_crops(variants) if variants else []
        anchors=[words[index] for index in row['indices']]
        selected=choose_retry(row,[c for c in candidates if preserves_readable_words(anchors,[c])])
        detail={'text':row['text'],'reason':row['retry_reason'],'bbox':[row[k] for k in ('x','y','w','h')],
                'accepted':selected is not None,'candidates':candidates}
        if row['retry_reason']=='amount_check':
            value=money_cents(AMOUNTS.search(row['text'])[0])
            detail['verified_unchanged']=selected is None and sum(
                c.get('confidence',0)>=95 and price_token(c.get('text','')) and
                money_cents(AMOUNTS.search(c['text'])[0])==value for c in candidates)>=2
        if selected:
            first=row['indices'][0]
            updated[first]={k:row[k] for k in ('x','y','w','h','quad')}
            updated[first].update(text=selected['text'],confidence=selected['confidence'])
            removed.update(row['indices'][1:]);detail['replacement']=selected['text']
        details.append(detail)
    return [word for i,word in enumerate(updated) if i not in removed],details
