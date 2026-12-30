"""Metin kutularını fişin eğimine göre aynı fiziksel satıra yerleştirir."""
import math
import re
from statistics import median

from src.receipt_roles import line_role,item_table_header
from src.ocr_boxes import retained_indices

AMOUNTS=re.compile(r'(?<![\d.,])(?:\d{1,3}(?:\.\d{3})*,\d{2}|\d+[,.]\d{2})(?![\d.,])')


def points(word):
    quad=word.get('quad')
    if quad and len(quad)==4:return [(float(p[0]),float(p[1])) for p in quad]
    x,y,w,h=(float(word[k]) for k in ('x','y','w','h'))
    return [(x,y),(x+w,y),(x+w,y+h),(x,y+h)]


def baseline_slope(words):
    estimates=[]
    for word in words:
        if not word.get('quad'):continue
        polygon=points(word)
        for i in (0,2):
            dx=polygon[(i+1)%4][0]-polygon[i][0];dy=polygon[(i+1)%4][1]-polygon[i][1]
            if abs(dx)<max(12,word['h']*.9):continue
            slope=dy/dx
            if abs(slope)<=math.tan(math.radians(20)):estimates.append((slope,min(abs(dx),400)))
    # Tesseract dörtgen vermez; kendi metin satırı üyeliklerinden açı çıkar.
    if not estimates:
        groups={}
        for word in words:
            if word.get('source_line') is not None:groups.setdefault(tuple(word['source_line']),[]).append(word)
        for group in groups.values():
            left=min(group,key=lambda w:w['x']);right=max(group,key=lambda w:w['x'])
            dx=(right['x']+right['w']/2)-(left['x']+left['w']/2)
            if dx<150:continue
            slope=((right['y']+right['h']/2)-(left['y']+left['h']/2))/dx
            if abs(slope)<=.35:estimates.append((slope,min(dx,400)))
    if not estimates:return 0.0
    target=sum(weight for _,weight in estimates)/2;accumulated=0
    for slope,weight in sorted(estimates):
        accumulated+=weight
        if accumulated>=target:return slope
    return 0.0


def geometry(word,slope):
    polygon=points(word);projected=[y-slope*x for x,y in polygon]
    return {'center':sum(projected)/4,'top':min(projected),'bottom':max(projected),
            'height':max(1,max(projected)-min(projected)),'left':min(x for x,y in polygon),
            'right':max(x for x,y in polygon)}


def horizontal_overlap(a,b):
    overlap=max(0,min(a['right'],b['right'])-max(a['left'],b['left']))
    return overlap/max(1,min(a['right']-a['left'],b['right']-b['left']))


def price_token(text):
    text=re.sub(r'(?<=[\d.,])\s*[Pp]\s*$','',text)
    return AMOUNTS.fullmatch(re.sub(r'(?i)TL|TRY|₺|[*\s]','',text)) is not None


def row_slope(row,fallback):
    anchors=[word for _,word,_ in row if word.get('quad') and sum(c.isalpha() for c in word['text'])>=3
             and word['w']>max(60,word['h']*3)]
    return baseline_slope(anchors) if anchors else fallback


def attach_columns(rows,columns,slope,prices=False):
    """Compare local/global/flat baselines; keep only unambiguous mutual pairs."""
    def propose(method):
        fits={};by_row={}
        for entry in columns:
            for row_index,row in enumerate(rows):
                text=' '.join(w['text'] for _,w,_ in row)
                if not any(c.isalpha() for c in text):continue
                if line_role(text)[0]=='quantity' and not prices:continue
                local=row_slope(row,slope) if method=='local' else slope if method=='global' else 0
                anchors=[e for e in row if not price_token(e[1]['text'])] or row
                if not prices:
                    # Once the name and price are paired, align VAT to its
                    # nearby price column. Extrapolating a short, folded label
                    # across the entire receipt can otherwise take the next VAT.
                    money=[e for e in row if price_token(e[1]['text'])]
                    if money:
                        nearest=min(money,key=lambda e:abs(e[1]['x']-entry[1]['x']))
                        anchors=[nearest];local=baseline_slope([nearest[1]])
                base=[geometry(w,local) for _,w,_ in anchors];geom=geometry(entry[1],local)
                distance=abs(geom['center']-median(g['center'] for g in base))
                height=min(geom['height'],median(g['height'] for g in base))
                wrapped=prices and sum(c.isalpha() for c in text)<=4 and re.search(r'[%#]\s*\d{1,2}\b',text)
                if distance>max(4,height*(1.15 if wrapped else .65)):continue
                occupied=any(AMOUNTS.search(w['text']) for _,w,_ in row)
                if any(horizontal_overlap(entry[2],g)>.45 and not (prices and occupied) and not
                       (wrapped and re.fullmatch(r'\s*[%#]\s*\d{1,2}\s*',word['text']))
                       for (_,word,_),g in zip(anchors,base)):continue
                cost=distance/max(1,height)
                fits.setdefault(entry[0],[]).append((cost,row_index))
                by_row.setdefault(row_index,[]).append((cost,entry[0]))
        links={}
        for entry in columns:
            options=sorted(fits.get(entry[0],[]))
            if not options or (len(options)>1 and options[1][0]-options[0][0]<=.20):continue
            row_index=options[0][1];row=rows[row_index];competitors=sorted(by_row[row_index])
            mutual=not prices or (competitors[0][1]==entry[0] and
                   (len(competitors)==1 or competitors[1][0]-competitors[0][0]>.20))
            if mutual and (not prices or not any(AMOUNTS.search(w['text']) for _,w,_ in row)):
                links[entry[0]]=row_index
        products=sum(line_role(' '.join(w['text'] for _,w,_ in rows[i]))[0]=='product' for i in links.values())
        return links,(products,len(links))
    proposals={method:propose(method) for method in (['local','global','horizontal'] if prices else ['local'])}
    best=max(score for links,score in proposals.values())
    winners=[method for method,(links,score) in proposals.items() if score==best]
    # Equal-strength geometries that disagree must not silently swap prices.
    agreed=set(proposals[winners[0]][0].items())
    for method in winners[1:]:agreed.intersection_update(proposals[method][0].items())
    links=dict(agreed);alignment={}
    for entry in sorted(columns,key=lambda e:e[2]['center']):
        if entry[0] in links:
            row=rows[links[entry[0]]];row.append(entry);alignment[id(row)]=winners[0]
        else:rows.append([entry])
    return alignment


def group_text_rows(words):
    if not words:return []
    selected=retained_indices(words)
    slope=baseline_slope([words[i] for i in selected])
    entries=[(index,words[index],geometry(words[index],slope)) for index in selected]
    grid=item_table_header(' '.join(word['text'] for word in words)) or \
         (sum(bool(re.match(r'(?i)^(?:RWC|RCK)(?=\s|\d|$)',word['text'])) for word in words)>=2 and
          sum(bool(re.search(r'\d\s*[Pp]$',word['text'])) for word in words)>=2)
    # A declared tax/quantity/unit-price/total grid has multiple money columns
    # per item. Preserve that row for the table parser to select its total.
    columns=[] if grid else [e for e in entries if price_token(e[1]['text'])]
    taxes=[e for e in entries if re.fullmatch(r'\s*[%#]\s*\d{1,2}\s*',e[1]['text'])]
    deferred={e[0] for e in columns+taxes};rows=[]
    for entry in sorted((e for e in entries if e[0] not in deferred),key=lambda item:item[2]['center']):
        index,word,geom=entry;options=[]
        for row in rows[-6:]:
            center=median(e[2]['center'] for e in row)
            height=median(e[2]['height'] for e in row)
            distance=abs(geom['center']-center)
            if distance>max(4,min(geom['height'],height)*.48):continue
            # Aynı fiyat sütunundaki iki kutu farklı fiziksel satırlardır.
            if any(horizontal_overlap(geom,e[2])>.45 for e in row):continue
            options.append((distance,row))
        if options:min(options,key=lambda item:item[0])[1].append(entry)
        else:rows.append([entry])
    # A short fuel/SKU label may have a printed VAT anchor on its own line,
    # with the amount directly below it. Preserve that explicit layout signal.
    short_rows=[row for row in rows if 0<sum(c.isalpha() for _,w,_ in row for c in w['text'])<=4
                and line_role(' '.join(w['text'] for _,w,_ in row))[0]=='product']
    if short_rows:
        attach_columns(list(short_rows),taxes,slope)
        attached={i for row in short_rows for i,_,_ in row}
        taxes=[entry for entry in taxes if entry[0] not in attached]
    alignment=attach_columns(rows,columns,slope,prices=True)
    # VAT is supplementary evidence; it must not pull a product name towards
    # another product's price before the actual amount has been associated.
    attach_columns(rows,taxes,slope)
    result=[]
    for row in sorted(rows,key=lambda group:median(e[2]['center'] for e in group)):
        method=alignment.get(id(row),'local')
        local=0 if method=='horizontal' else slope if method=='global' else row_slope(row,slope)
        row=[(i,w,geometry(w,local)) for i,w,_ in row]
        ordered=sorted(row,key=lambda item:item[2]['left'])
        x=min(e[2]['left'] for e in row);right=max(e[2]['right'] for e in row)
        top=min(e[2]['top'] for e in row);bottom=max(e[2]['bottom'] for e in row)
        quad=[[x,top+local*x],[right,top+local*right],[right,bottom+local*right],[x,bottom+local*x]]
        ys=[point[1] for point in quad]
        result.append({'indices':[e[0] for e in ordered],'text':' '.join(e[1]['text'] for e in ordered),
                       'confidence':min(e[1]['confidence'] for e in row),'center':median(geometry(e[1],slope)['center'] for e in row),
                       'height':median(e[2]['height'] for e in row),'projected_top':top,'projected_bottom':bottom,
                       'baseline_slope':local,'price_alignment':method,'quad':quad,'x':int(x),'y':int(min(ys)),
                       'w':max(1,int(right-x)),'h':max(1,int(max(ys)-min(ys)))})
    return result


def oversized_boxes(words):
    if len(words)<4:return []
    slope=baseline_slope(words);geometries=[geometry(w,slope) for w in words]
    heights=[g['height'] for w,g in zip(words,geometries) if AMOUNTS.search(w['text']) and g['height']>5]
    typical=median(heights or [g['height'] for g in geometries])
    return [i for i,(word,g) in enumerate(zip(words,geometries))
            if g['height']>typical*1.65 and len(word['text'])>12 and line_role(word['text'])[0]=='product'
            and word['w']>g['height']*2]


def layout_issues(words):
    rows=group_text_rows(words);issues=[]
    resolved=set()
    if sum(bool(re.search(r'\d\s*[Pp]$',r['text'])) for r in rows)>=2 or item_table_header(' '.join(r['text'] for r in rows)):
        from src.receipt_tables import assemble_retail_table
        _,_,links,_=assemble_retail_table([r['text'] for r in rows])
        resolved={link[key] for link in links for key in ('price_line','description_line')}
    priced=[r['center'] for r in rows if AMOUNTS.search(r['text']) and line_role(r['text'])[0]=='product']
    typical=median(r['height'] for r in rows) if rows else 0
    summaries=[r['center'] for r in rows if line_role(r['text'])[0] in {'total','subtotal','tax','payment'}]
    end=min((c for c in summaries if priced and c>min(priced)),default=max(priced,default=0)+3*typical)
    for row in rows:
        if row['text'] in resolved:continue
        count=len(AMOUNTS.findall(row['text']))
        if count>1 and line_role(row['text'])[0]=='product' and not re.search(r'\b(?:adet|ad)\b|\d+\s*[xX*]\s*\d',row['text'],re.I):
            issues.append({'text':row['text'],'reason':'multiple_amounts','bbox':[row[k] for k in ('x','y','w','h')]})
        elif count and row['center']<end and (price_token(row['text']) or not any(c.isalpha() for c in row['text'])):
            issues.append({'text':row['text'],'reason':'unmatched_price','bbox':[row[k] for k in ('x','y','w','h')]})
        elif priced and min(priced)-3*typical<row['center']<end and not count and line_role(row['text'])[0]=='product' and sum(c.isalpha() for c in row['text'])>3:
            issues.append({'text':row['text'],'reason':'unmatched_name','bbox':[row[k] for k in ('x','y','w','h')]})
    for index in oversized_boxes(words):
        word=words[index]
        issues.append({'text':word['text'],'reason':'possible_merged_lines','bbox':[word[k] for k in ('x','y','w','h')]})
    return issues
