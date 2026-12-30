"""Birleştirilmiş OCR kutularını tam çözünürlükte yerel tespitle yeniden ayırır."""
import math
from collections import Counter
from statistics import median

from src.ocr_layout import AMOUNTS,baseline_slope,geometry,group_text_rows,oversized_boxes,layout_issues
from src.ocr_regions import preserves_readable_words
from src.ocr_boxes import deduplicate_words
from src.receipt_roles import line_role
from src.text import money_cents,normalize


def paired_rows(words):
    from src.receipt_parser import parse_receipt
    return len(parse_receipt('\n'.join(row['text'] for row in group_text_rows(words)),layout_issues=layout_issues(words))['items'])


def prices(words,minimum=0):
    counts=Counter()
    for word in words:
        if word['confidence']>=minimum:
            for amount in AMOUNTS.findall(word['text']):counts[money_cents(amount)]+=1
    return counts


def deduplicate(words):
    return deduplicate_words(words)


def recover_merged_rows(pixels,words,recognize_band,limit=4):
    if not words:return words,[]
    slope=baseline_slope(words);typical=median(geometry(w,slope)['height'] for w in words)
    targets=[{**words[i],'recovery_priority':1} for i in oversized_boxes(words)]
    # Bir OCR kutusunun içinde iki fiyat görülmesi de iki satırın birleştiği
    # anlamına gelebilir; başka bir satırın fiyatını seçerek ilerlenmez.
    targets.extend({**w,'recovery_priority':1} for w in words if len(AMOUNTS.findall(w['text']))>1 and line_role(w['text'])[0]=='product')
    rows=group_text_rows(words)
    issues=layout_issues(words)
    # A missed label/price or an implausibly shortened label needs detection,
    # not a recognition-only crop that compresses a wide receipt row.
    trouble={normalize(i['text']):i['reason'] for i in issues if i['reason'] in {'unmatched_price','unmatched_name'}}
    for row in rows:
        issue=trouble.get(normalize(row['text']))
        short=line_role(row['text'])[0]=='product' and AMOUNTS.search(row['text']) and 0<sum(c.isalpha() for c in row['text'])<=3
        if issue or short:
            targets.append({**row,'recovery_priority':0 if issue=='unmatched_price' else 2,
                            'price_context':issue=='unmatched_price','name_context':bool(issue or short)})
    product_centers=[r['center'] for r in rows if AMOUNTS.search(r['text']) and line_role(r['text'])[0]=='product']
    summaries=[r['center'] for r in rows if line_role(r['text'])[0] in {'total','subtotal','tax','payment'}]
    end=min((c for c in summaries if product_centers and c>min(product_centers)),default=max(product_centers,default=0)+3*typical)
    amounts=sorted(r['center'] for r in rows if AMOUNTS.search(r['text']) and
                   line_role(r['text'])[0]!='quantity' and r['center']<end)
    gaps=[b-a for a,b in zip(amounts,amounts[1:]) if b-a>typical*.7]
    pitch=median(gaps) if gaps else typical*1.5
    for i,row in enumerate(rows):
        if line_role(row['text'])[0]!='quantity':continue
        following=rows[i+1] if i+1<len(rows) else None
        # A normal quantity line followed by a priced product needs no retry.
        complete=following and following['center']-row['center']<max(3*typical,2*pitch) and \
                 line_role(following['text'])[0]=='product' and AMOUNTS.search(following['text']) and any(c.isalpha() for c in following['text'])
        if not complete:targets.append({**row,'followup':True,'recovery_priority':3})
    if product_centers:targets=[w for w in targets if min(product_centers)-3*typical<=geometry(w,slope)['center']<end]
    from src.receipt_parser import parse_receipt
    parsed=parse_receipt('\n'.join(r['text'] for r in rows),layout_issues=issues)
    if parsed.get('item_layout')=='retail_two_line' and parsed['document_total_cents'] and parsed['item_total_cents']==parsed['document_total_cents']:
        return words,[]
    if product_centers and parsed['document_total_cents'] and parsed['item_total_cents']!=parsed['document_total_cents']:
        # A wholly undetected product has no box to flag. Re-detect the product
        # band once at higher resolution; totals never supply invented prices.
        start=min(product_centers)-max(3*typical,2*pitch)
        top=min(start,start+slope*pixels.shape[1]);bottom=max(end,end+slope*pixels.shape[1])
        targets.append({'text':'','confidence':0,'x':0,'y':top,'w':pixels.shape[1],
                        'h':bottom-top,'quad':[[0,start],[pixels.shape[1],start+slope*pixels.shape[1]],
                        [pixels.shape[1],end+slope*pixels.shape[1]],[0,end]],'broad_retry':True,'recovery_priority':4})
    broad=[w for w in targets if w.get('broad_retry')]
    local=sorted((w for w in targets if not w.get('broad_retry')),key=lambda w:(w['recovery_priority'],geometry(w,slope)['center']))
    # Keep a slot for the product-band retry; quantity/noise boxes cannot use
    # up the entire budget before a missing first product is examined.
    targets=local+broad
    updated=list(words);details=[];visited=[];height,width=pixels.shape[:2]
    for word in targets:
        if len(details)>=limit:break
        if broad and not word.get('broad_retry') and len(details)>=max(0,limit-1):continue
        if word.get('broad_retry'):
            current=parse_receipt('\n'.join(r['text'] for r in group_text_rows(updated)),layout_issues=layout_issues(updated))
            if current['document_total_cents'] and current['item_total_cents']==current['document_total_cents']:continue
        context=max(typical,2*pitch) if word.get('price_context') else max(typical,pitch) if word.get('name_context') else typical
        geom=geometry(word,slope);top=geom['top']-context;bottom=geom['bottom']+context*(3 if word.get('followup') else 1)
        if not word.get('broad_retry') and any(max(0,min(bottom,b)-max(top,a))>.5*min(bottom-top,b-a) for a,b in visited):continue
        visited.append((top,bottom))
        y0=max(0,int(math.floor(min(top,top+slope*width))))
        y1=min(height,int(math.ceil(max(bottom,bottom+slope*width))))
        if y1-y0<8:continue
        original=[w for w in updated if top<=geometry(w,slope)['center']<=bottom]
        candidates=[]
        for candidate in recognize_band(pixels[y0:y1,:]):
            candidate=dict(candidate);candidate['y']+=y0
            if candidate.get('quad'):candidate['quad']=[[x,y+y0] for x,y in candidate['quad']]
            if top<=geometry(candidate,slope)['center']<=bottom:candidates.append(candidate)
        old_rows=paired_rows(original);new_rows=paired_rows(candidates)
        anchors_preserved=not (prices(original,90)-prices(candidates)) and preserves_readable_words(original,candidates)
        clearer=new_rows>old_rows or (new_rows>=old_rows and len(oversized_boxes(candidates))<len(oversized_boxes(original)))
        def informative(rows):
            return sum(min(40,sum(c.isalpha() for c in r['text'])) for r in group_text_rows(rows)
                       if AMOUNTS.search(r['text']) and line_role(r['text'])[0]=='product')
        clearer=clearer or (new_rows>=old_rows and informative(candidates)>=informative(original)+5)
        accepted=bool(candidates) and anchors_preserved and clearer and sum(w['confidence'] for w in candidates)/len(candidates)>=70
        details.append({'reason':'missing_or_merged_lines','bbox':[0,y0,width,y1-y0],'accepted':accepted,
                        'before_paired_rows':old_rows,'after_paired_rows':new_rows})
        if accepted:
            selected={id(w) for w in original}
            updated=deduplicate([w for w in updated if id(w) not in selected]+candidates)
    return updated,details
