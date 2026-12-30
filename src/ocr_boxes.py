"""Remove overlapping OCR detections without collapsing repeated purchases."""
import re

from src.text import normalize


def polygon(word):
    if word.get('quad'):
        return word['quad']
    x,y,w,h=(word[k] for k in ('x','y','w','h'))
    return [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]


def signed_area(shape):
    return sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(shape,shape[1:]+shape[:1]))/2


def intersection_area(subject,clip):
    """Convex polygon clipping, independent of OpenCV/model dependencies."""
    output=list(subject);direction=1 if signed_area(clip)>=0 else -1
    for a,b in zip(clip,clip[1:]+clip[:1]):
        if not output:return 0
        def distance(p):
            return direction*((b[0]-a[0])*(p[1]-a[1])-(b[1]-a[1])*(p[0]-a[0]))
        incoming=output;output=[];previous=incoming[-1];old=distance(previous)
        for current in incoming:
            new=distance(current)
            if (new>=0)!=(old>=0):
                fraction=old/(old-new)
                output.append([previous[k]+fraction*(current[k]-previous[k]) for k in (0,1)])
            if new>=0:output.append(current)
            previous=current;old=new
    return abs(signed_area(output))


def detection_key(text):
    # A retry may omit the receipt's leading asterisk or currency suffix.
    value=re.sub(r'(?i)\b(?:TL|TRY)\b|[\s*₺]','',text)
    if re.fullmatch(r'\d{1,3}(?:\.\d{3})*,\d{2}|\d+[.,]\d{2}',value):
        return ('price',value.replace('.','') if ',' in value else value.replace('.',','))
    return ('text',normalize(text))


def retained_indices(words):
    """Compare actual quadrilaterals, not the bounding boxes of slanted lines.

    Equal text on different physical rows is deliberately kept. A tiny weak
    detection inside a clearly read VAT box is an overlapping detector artifact.
    Conflicting amounts and independent product names remain available for review.
    """
    kept=[]
    for index in sorted(range(len(words)),key=lambda i:words[i]['confidence'],reverse=True):
        word=words[index];shape=polygon(word);area=abs(signed_area(shape))
        duplicate=False
        for other_index in kept:
            other=words[other_index]
            same=detection_key(word['text'])==detection_key(other['text'])
            weak_vat_fragment=(word['confidence']<65 and other['confidence']>=90 and
                               re.fullmatch(r'\s*[%#]\s*\d{1,2}\s*',other['text']))
            if not (same or weak_vat_fragment):continue
            other_shape=polygon(other);other_area=abs(signed_area(other_shape))
            coverage=intersection_area(shape,other_shape)/max(1,min(area,other_area))
            if (same and coverage>.7) or (weak_vat_fragment and area<other_area*.55 and coverage>.8):
                duplicate=True;break
        if not duplicate:kept.append(index)
    return sorted(kept)


def deduplicate_words(words):
    return [words[index] for index in retained_indices(words)]
