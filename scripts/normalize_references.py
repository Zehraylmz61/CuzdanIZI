"""Dört referansı göreve göre ayırır; hedef etiketi açıklamaya kopyalamaz."""
import csv
import json
from collections import Counter
from decimal import Decimal, InvalidOperation

from scripts.collect_references import REFERENCES,csv_rows
from src.config import ROOT,REPORTS
from src.text import normalize

BUKOLA_MAP={'Groceries':'Gıda','Restaurants':'Restoran','Coffee Shops':'Restoran','Fast Food':'Restoran','Food & Dining':'Restoran',
            'Gas & Fuel':'Ulaşım','Auto Insurance':'Ulaşım','Utilities':'Fatura','Mortgage & Rent':'Fatura','Internet':'Fatura','Mobile Phone':'Fatura',
            'Music':'Eğlence','Movies & DVDs':'Eğlence','Television':'Eğlence','Entertainment':'Eğlence','Home Improvement':'Ev ve temizlik'}


def main():
    text_records=[]; amounts=[]; reports=[]
    for ref in REFERENCES:
        folder=ROOT/'data/raw/references'/ref.replace('/','--')
        audit=json.loads((folder/'audit.json').read_text(encoding='utf-8'))
        counters=Counter(); retained_text={}; seen_amounts=set()
        for file in audit.get('files',[]):
            if not file['name'].lower().endswith('.csv') or file['name']=='Budget.csv':
                continue
            for row in csv_rows(folder/file['name']):
                counters['input_rows']+=1
                category=row.get('Category') or row.get('category') or ''
                direction=normalize(row.get('Type') or row.get('Transaction Type') or row.get('Income/Expense') or 'expense')
                if direction not in {'expense','debit'} or normalize(category) in {'credit card payment','paycheck','salary','investment','allowance','petty cash'}:
                    counters['income_or_transfer']+=1; continue
                date=row.get('Date') or row.get('date') or ''
                try:
                    amount=Decimal(row.get('Amount') or row.get('amount') or '')
                    if not amount.is_finite() or amount<=0: raise ValueError()
                except (InvalidOperation,ValueError):
                    counters['invalid_amount']+=1; continue
                key=(date,normalize(category),str(amount.normalize()),row.get('Description',''))
                if key not in seen_amounts:
                    seen_amounts.add(key)
                    amounts.append({'source':ref,'original_category':category,'amount':str(amount),'date':date,'currency':row.get('Currency') or 'source_unit_unknown','synthetic':'true' if ref.startswith('ramyapintchy/') else 'unknown'})
                    counters['amount_records']+=1
                else:
                    counters['duplicate_transaction']+=1
                if ref.startswith('ramyapintchy/'):
                    counters['text_rejected_random_descriptions']+=1; continue
                if ref.startswith('ismetsemedov/'):
                    counters['text_rejected_no_description_column']+=1; continue
                if ref.startswith('tharunprabu/'):
                    if not row.get('Note','').strip():
                        counters['text_rejected_empty_note']+=1; continue
                text=row.get('Description','').strip()
                mapped=BUKOLA_MAP.get(category)
                if not mapped:
                    counters['text_rejected_ambiguous_category']+=1; continue
                if normalize(text)=='food truck' and mapped=='Gıda':
                    counters['text_rejected_label_description_conflict']+=1; continue
                key=normalize(text)
                if key in retained_text:
                    if retained_text[key]['category']!=mapped:
                        raise ValueError(f'Kaynak içinde etiket çelişkisi: {text}')
                    counters['duplicate_description']+=1; continue
                retained_text[key]={'description':text,'category':mapped,'group':'merchant:'+key,'source':ref,'synthetic':'unknown'}
        text_records.extend(retained_text.values())
        reports.append({'source':ref,'license':audit.get('license'),'sha256':audit.get('sha256'),'classification_unique':len(retained_text),'counts':dict(counters)})
    destination=ROOT/'data/raw/references.normalized.csv'
    with destination.open('w',encoding='utf-8',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=['description','category','group','source','synthetic']); writer.writeheader(); writer.writerows(text_records)
    output=ROOT/'data/processed'; output.mkdir(exist_ok=True)
    with (output/'reference-amounts.csv').open('w',encoding='utf-8',newline='') as file:
        writer=csv.DictWriter(file,fieldnames=['source','original_category','amount','date','currency','synthetic']);writer.writeheader();writer.writerows(amounts)
    REPORTS.mkdir(exist_ok=True)
    report={'sources':reports,'classification_unique':len(text_records),'amount_rows':len(amounts),'amount_note':'Kaynak/kategori/para birimi içinde normalize edilir; bu tutarlar TRY kullanıcı harcaması olarak içe aktarılmaz.','label_note':'unknown kökenli kayıtlar gerçek kullanıcı verisi olduğu doğrulanmış gibi gösterilmez.'}
    (REPORTS/'reference-data.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
