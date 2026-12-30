"""Retail tables with price/tax columns above a SKU + description line."""
import re

from src.ocr_layout import AMOUNTS
from src.receipt_roles import line_role,role_text,item_table_header,DATE
from src.text import money_cents,normalize

P_TAIL=re.compile(r'('+AMOUNTS.pattern+r')\s*[Pp]\s*$')
CONTROL=re.compile(r'^(?:rwc|rck)(?=\s|\d)',re.I)
SKU=re.compile(r'^(?:(?:\d{6,}|[A-Za-z]\d{6,})\s+)+')

def description(line):
    if line_role(line)[0]!='product' or CONTROL.match(line) or AMOUNTS.search(line):return None
    name=SKU.sub('',line.strip())
    if name.upper() in {'RWC','RCK','TSP','SCO','FIYAT','MIKTAR','ADET'}:return None
    return name if sum(c.isalpha() for c in name)>=3 and not re.fullmatch(r'[A-Za-z]?\d+',name) else None

def assemble_retail_table(lines):
    header=' '.join(role_text(line) for line in lines[:25])
    has_header=item_table_header(header)
    def column_price(line):
        tail=P_TAIL.search(line)
        if not tail or (line_role(line)[0]!='product' and not CONTROL.match(line)):return False
        prefix=line[:tail.start()]
        return bool(CONTROL.match(line)) or not any(c.isalpha() for c in prefix)
    tagged=[i for i,line in enumerate(lines) if column_price(line)]
    controls=[i for i,line in enumerate(lines) if CONTROL.match(line)]
    enabled=len(tagged)>=2 or (has_header and (tagged or controls))
    if not enabled:
        return [re.sub(r'(?<=[\d.,])\s*[Pp]\s*$','',line) if P_TAIL.search(line) else line for line in lines],[],[],False
    def value(line):
        if line_role(line)[0]!='product' and not CONTROL.match(line):return None
        if re.match(r'^(?:top|poam)\s*\d{0,3}\s+',normalize(line)):return None
        tail=P_TAIL.search(line)
        if tail and column_price(line):return tail[1]
        amounts=list(AMOUNTS.finditer(line))
        if has_header and CONTROL.match(line) and len(amounts)>=2:return amounts[-1].group()
        return None
    values={i:value(line) for i,line in enumerate(lines) if value(line) is not None}
    consumed=set();replacements={};links=[];excluded=[]
    if values:
        first=min(values)
        preceding=[(i,description(lines[i])) for i in range(max(0,first-3),first)]
        end=next((i for i in range(first+1,len(lines)) if line_role(lines[i])[0] in {'total','subtotal','payment','tax'}),len(lines))
        names=[i for i in range(max(0,first-3),end) if description(lines[i])]
        # SKU evidence or a closed name/value alternation distinguishes the
        # reverse template. No classifier prediction supplies a product name.
        name_first=any(name and SKU.match(lines[i]) for i,name in preceding) or \
                   (first>0 and description(lines[first-1]) is not None and names and max(names)<max(values))
        direction=-1 if name_first else 1
        for index,amount in values.items():
            for step in range(1,6):
                other=index+direction*step
                if other<0 or other>=len(lines) or other in values:break
                line=lines[other]
                if line_role(line)[0] in {'total','subtotal','payment','tax'}:break
                name=description(line)
                if name:
                    if other in consumed:break
                    # Quantity/rate/unit price remain metadata. Only the last
                    # printed amount in the table's total column is an expense.
                    cents=money_cents(amount)
                    replacements[other]=f'{name} {amount}'
                    consumed.update([index,other])
                    links.append({'description':name,'amount_cents':cents,'price_line':lines[index],
                                  'description_line':line,'price_line_index':index,'description_line_index':other})
                    break
    output=[]
    for i,line in enumerate(lines):
        if i in replacements:output.append(replacements[i]);continue
        if i in consumed or i in values or CONTROL.match(line):
            excluded.append({'text':line,'role':'quantity' if i in values or CONTROL.match(line) else 'other',
                             'amount_cents':money_cents(values[i]) if i in values else None})
            continue
        # Separate numeric SKU, count, or duplicate unit-price columns must
        # never become products through the generic split-line fallback.
        if not DATE.search(line) and (re.fullmatch(r'[\d\s.,*%]+',line) or re.fullmatch(r'(?:\d{6,}|[A-Za-z]\d{6,})(?:\s+(?:\d{6,}|[A-Za-z]\d{6,}))*',line)):
            excluded.append({'text':line,'role':'quantity','amount_cents':None});continue
        if P_TAIL.search(line):
            line=re.sub(r'(?<=[\d.,])\s*[Pp]\s*$','',line)
        output.append(line)
    return output,excluded,links,True
