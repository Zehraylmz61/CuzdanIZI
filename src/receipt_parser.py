import re
from datetime import date

from src.receipt_roles import line_role,receipt_type,DATE
from src.text import money_cents,normalize
from src.ocr_layout import AMOUNTS
from src.receipt_tables import assemble_retail_table

MONEY=re.compile(r'(?<!\d)(\d{1,3}(?:\.\d{3})*,\d{2}|\d+[,.]\d{2})\s*(?:TL|TRY|₺)?\s*$',re.I)
TAX_TAIL=re.compile(r'''\s+(?:[%#*"'“”‘’]\s*(?:0?0|0?1|0?8|10|18|20)|4(?:01|08|10|18|20))[.,]?\s*$''')


def clean_item_label(label):
    label=label.strip(' *:₺')
    label=TAX_TAIL.sub('',label)
    label=re.sub(r'\s+(?:[01ILilTt][08Oo]?|20|18|8)\s*%\s*$','',label)
    label=re.sub(r'[%#]\s*\d{1,2}\b','',label)
    label=re.sub(r'^\d{3,14}\s+','',label)
    label=re.sub(r'^\d+(?:[,.]\d+)?\s*[xX*]\s*','',label)
    # Adisyonun adet sütunu ürün adının parçası değildir.
    label=re.sub(r'\s+\d+(?:[,.]\d+)?\s*(?:ADET|AD)\s*$','',label,flags=re.I)
    return re.sub(r'\s+',' ',label).strip(' *:')


def parse_receipt(text,layout_issues=None):
    issues=layout_issues or []
    # Geometrik olarak eşleşmeyen fiyat, tek olsa bile metin sırasına göre
    # önceki ürüne taşınmaz. Düz metin girişinde eski satır birleştirme korunur.
    unpaired_prices={normalize(issue['text']) for issue in issues if issue['reason']=='unmatched_price'}
    unpriced_names={normalize(issue['text']) for issue in issues if issue['reason']=='unmatched_name'}
    lines=[re.sub(r'(?<=\d)\s*([,.])\s*(?=\d)',r'\1',s.strip().lstrip('_| >“”‘’"\'─—')) for s in text.splitlines() if s.strip()]
    lines=[re.sub(r'(?<=\d)([,.])\1(?=\d{2}\b)',r'\1',s) for s in lines]
    lines,table_excluded,layout_links,table_layout=assemble_retail_table(lines)
    merged=[]
    for line in lines:
        if MONEY.fullmatch(line.lstrip('* ')) and merged and normalize(line) not in unpaired_prices:
            previous=merged[-1]
            if not MONEY.search(previous) and any(c.isalpha() for c in previous) and not re.search(r'\d{2}[./-]\d{2}[./-]\d{4}',previous):
                merged[-1]=previous+' '+line;continue
        merged.append(line)
    lines=merged
    merchant=next((s for s in lines[:10] if line_role(s)[0]=='product' and sum(c.isalpha() for c in s)>=3 and not MONEY.search(s) and not DATE.search(s) and not re.search(r'\b\d{4}-\d{2}-\d{2}\b',s)),'Bilinmeyen işletme')[:200]
    found_date=None
    for day,month,year in DATE.findall('\n'.join(lines)):
        try:found_date=date(int(year),int(month),int(day)).isoformat();break
        except ValueError:pass
    if not found_date:
        match=re.search(r'\b(\d{4}-\d{2}-\d{2})\b',text)
        if match:
            try:found_date=date.fromisoformat(match[1]).isoformat()
            except ValueError:pass
    items=[];totals=[];subtotals=[];discounts=[];excluded=list(table_excluded);annotations=[];warnings=[];footer=False;weak_totals=[];unresolved=[];item_order={}
    for index,original in enumerate(lines):
        line=re.sub(r'\s+[%#]\s*\d{1,2}\s*$','',original)
        role,priority=line_role(line)
        match=MONEY.search(line)
        cents=money_cents(match[1]) if match else None
        if role!='product':
            excluded.append({'text':original,'role':role,'amount_cents':cents})
            annotations.append({'line_index':index,'text':original,'role':role,'amount_cents':cents})
            if cents is not None:
                if role=='total':
                    totals.append((priority,index,cents))
                    if items:footer=True
                elif role=='subtotal':subtotals.append(cents)
                elif role=='discount':discounts.append(cents)
            continue
        if not match:
            if normalize(original) in unpriced_names:
                unresolved.append({'description':clean_item_label(original)[:500],'amount_cents':None,'source_line':original,
                                   'line_index':index,'needs_amount_review':True,'reason':'Ürün adı ile fiyatı geometrik olarak eşleşmedi; tutarı kontrol edin.'})
                warnings.append('Fiyatı eşleşmeyen satırlar ürün listesine eklenmedi; fişi kontrol edip gerekirse Kalem ekle ile tamamlayın.')
            continue
        if footer:
            excluded.append({'text':original,'role':'other','amount_cents':cents});continue
        amounts=list(AMOUNTS.finditer(line))
        explicit_unit_price=re.search(r'\b(?:adet|ad)\b|\d+(?:[,.]\d+)?\s*[xX]\s*\d',line,re.I)
        if len(amounts)>1 and not explicit_unit_price:
            description=clean_item_label(line[:amounts[0].start()])
            if len(description)>=2:
                unresolved.append({'description':description[:500],'amount_cents':None,'source_line':original,
                                   'line_index':index,
                                   'needs_amount_review':True,'reason':'Aynı OCR satırında birden fazla fiyat var; doğru tutarı girin.'})
                warnings.append('Birden fazla fiyat içeren satır ürün listesine eklenmedi; doğru tutarı kontrol edip Kalem ekle ile tamamlayın.')
            continue
        raw_label=line[:match.start()].strip(' *:₺')
        if raw_label.endswith('-'):
            warnings.append('Negatif tutarlı kalem bulundu; iadeler otomatik kaydedilmez.');continue
        label=clean_item_label(raw_label)
        if len(label)<2 or not any(c.isalpha() for c in label) or cents<=0:continue
        if re.search(r'\d+\s*[xX]\s*\d+[,.]\d{2}',line):
            warnings.append('Adet ve birim fiyat satırı bulundu; son tutarın satır toplamı olduğunu doğrulayın.')
        items.append({'description':label[:500],'amount_cents':cents})
        item_order[id(items[-1])]=index
        if re.fullmatch(r'(?:top|poam|t0p)\s*\d{0,3}',normalize(label)):weak_totals.append((index,items[-1]))
        annotations.append({'line_index':index,'text':original,'role':'product','amount_cents':cents,'description':label[:500]})
    # TOP aynı zamanda gerçek bir ürün adı olabilir. Yalnız vergi sonrası son
    # satırsa, diğer ürünlerin toplamı ve açık ödeme tutarı da eşleşiyorsa toplamdır.
    if not totals and len(weak_totals)==1:
        index,candidate=weak_totals[0];others=[item for item in items if item is not candidate]
        # A recognized retail table can have unreadable item names. Tax and
        # tender corroboration still identify its summary; never invent items
        # or allocate the missing amount to reach that total.
        corroborated=table_layout or (others and sum(item['amount_cents'] for item in others)==candidate['amount_cents'])
        corroborated=corroborated and any(r['role']=='payment' and r['amount_cents']==candidate['amount_cents'] for r in excluded)
        corroborated=corroborated and any(r['role']=='tax' and r['line_index']<index for r in annotations)
        corroborated=corroborated and not any(r['role']=='product' and r['line_index']>index for r in annotations)
        if corroborated:
            items=others;totals.append((40,index,candidate['amount_cents']))
            annotation=next(r for r in annotations if r['line_index']==index)
            annotation['role']='total';annotation.pop('description',None)
            excluded.append({k:annotation[k] for k in ['text','role','amount_cents']})
    total=max(totals)[2] if totals else None
    subtotal=subtotals[-1] if subtotals else None
    discount=sum(discounts)
    gross=sum(i['amount_cents'] for i in items)
    allocated=False
    # Yalnız üç tutar da birbirini doğruladığında adisyon indirimini dağıt.
    if items and discount>0 and subtotal==gross and total is not None and gross-discount==total and discount<gross:
        shares=[discount*i['amount_cents']//gross for i in items]
        remainders=sorted(range(len(items)),key=lambda j:(discount*items[j]['amount_cents']%gross,-j),reverse=True)
        for j in remainders[:discount-sum(shares)]:shares[j]+=1
        if all(i['amount_cents']>d for i,d in zip(items,shares)):
            for item,share in zip(items,shares):
                item['gross_amount_cents']=item['amount_cents'];item['discount_cents']=share;item['amount_cents']-=share
            allocated=True
            warnings.append('Adisyon indirimi ürün tutarlarına orantılı dağıtıldı; kaydedilecek tutarlar nettir.')
    if discount and not allocated:warnings.append('İndirim satırı bulundu; kalem tutarlarını kontrol edin.')
    item_sum=sum(i['amount_cents'] for i in items)
    if total is not None and item_sum!=total:
        warnings.append(f'Kalem toplamı ({item_sum/100:.2f} TL) belge toplamıyla ({total/100:.2f} TL) uyuşmuyor. Kaydetmeden önce düzeltin.')
    if not found_date:warnings.append('Belge tarihi okunamadı; tarih girin.')
    if not items:warnings.append('Ürün kalemi okunamadı; elle kalem ekleyin.')
    return {'merchant':merchant,'date':found_date,'items':items,'document_type':receipt_type(text),'document_total_cents':total,'subtotal_cents':subtotal,'discount_cents':discount,'discount_allocated':allocated,
            'item_layout':'retail_two_line' if table_layout else 'standard','layout_links':layout_links,
            'item_total_cents':item_sum,'item_line_indices':[item_order[id(item)] for item in items],
            'excluded_lines':excluded,'line_annotations':annotations,'unresolved_items':unresolved,
            'warnings':list(dict.fromkeys(warnings)),'text':text}
