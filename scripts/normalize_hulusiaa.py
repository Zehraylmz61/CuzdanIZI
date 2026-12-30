"""Map source hierarchies to FinTrack labels, audit duplicates and reserve families."""
import csv
import hashlib
import json
import re
from collections import Counter,defaultdict

from src.config import ROOT,REPORTS
from src.products import clean_product
from src.text import normalize

FOOD={'temel gida','atistirmalik','sut kahvaltilik','icecek','et tavuk balik','meze hazir yemek donuk',
      'firin pastane','dondurma','meyve sebze'}

def words(value):return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9 ]',' ',normalize(value))).strip()

def map_category(path,description):
    parts=[words(p) for p in path]; top=parts[0] if parts else ''
    joined=' '.join(parts); name=words(description)
    if top=='pet shop':return 'Diğer'
    # Accessories mean personal accessories, not phone/car/pet spare parts.
    if re.search(r'\b(?:kupe|kolye|bileklik|yuzuk|bilezik|halhal|bros|taki|sac tokasi|sac bandi)\b',name) and top in {'ev yasam','kisisel bakim kozmetik saglik'}:return 'Aksesuar'
    if top in FOOD:
        if 'yetistirme kiti' in joined:return 'Diğer'
        if 'filtre' in joined and ('kahve' in joined or 'cay' in joined):return 'Ev ve temizlik'
        return 'Gıda'
    if top in {'deterjan temizlik','kagit islak mendil'}:return 'Ev ve temizlik'
    if top=='kisisel bakim kozmetik saglik':
        if any(p in joined for p in ['hijyenik ped','agda epilasyon','saglik urunleri']):return 'Sağlık'
        if len(parts)>1 and parts[1] in {'sac bakim','dus banyo sabun','agiz bakim urunleri','kolonya'}:return 'Ev ve temizlik'
        return 'Diğer'
    if top=='ev yasam':
        if 'giyim' in parts:return 'Giyim'
        if any(p in joined for p in ['dijital kod','spor outdoor','oto aksesuar']):return 'Diğer'
        return 'Ev ve temizlik'
    if top=='kitap kirtasiye oyuncak':
        if 'oyuncak' in parts[1:]:return 'Eğlence'
        return 'Kırtasiye' if 'kirtasiye' in parts[1:] else 'Eğitim'
    if top=='elektronik':
        if any(p in joined for p in ['oyun konsol','hobi eglence']):return 'Eğlence'
        if len(parts)>1 and parts[1] in {'elektrikli ev aletleri','beyaz esya','isitma sogutma','aydinlatma elektrik malzemeleri'}:return 'Ev ve temizlik'
        return 'Diğer'
    if top=='cicek':return 'Diğer'
    if top=='bebek':
        if 'bebek beslenme' in parts:return 'Gıda'
        if 'bebek tekstil' in parts:return 'Giyim'
        if any(p in joined for p in ['agiz ve dis','anne bakim','bebek bezi']):return 'Sağlık'
        if any(p in joined for p in ['deterjan','banyo','bakim']):return 'Ev ve temizlik'
        return 'Diğer'
    return None

def family(description):
    value=clean_product(description)
    # Pack size, clothing size/colour and numeric SKU are not independent families.
    value=re.sub(r'\b\d+(?:li|lu|lik|luk)?\b',' ',value)
    value=re.sub(r'\b(?:xxxl|xxl|xl|xs|s|m|l|ml|kg|gr|g|lt|cl|cm|li|lu|adet|paket|siyah|beyaz|gri|mavi|kirmizi|pembe|yesil|mor|sari|antrasit|kahverengi)\b',' ',value)
    return 'product:'+re.sub(r'\s+',' ',value).strip()

def parse_chat(row):
    user=next((m['content'] for m in row.get('messages',[]) if m['role']=='user'),'')
    assistant=next((m['content'] for m in row.get('messages',[]) if m['role']=='assistant'),'')
    product=re.match(r'^\s*\{([^{}]+)\}\s*isimli',user)
    category=re.search(r'kategori\s*\{([^{}]+)\}',assistant)
    if not product or not category:return None
    return product[1].strip(),[s.strip() for s in category[1].split('>')]

def main():
    folder=ROOT/'data/raw/hulusiaa'; records=[]; counters=defaultdict(Counter); rejected=[]
    for source,file,original_split in [
        ('tr_food_product_catalog_with_ingredients','train.jsonl','train'),
        ('turkish-product-category-finetune-openai','Data/train_data.jsonl','train'),
        ('turkish-product-category-finetune-openai','Data/eval_data.jsonl','eval')]:
        for index,line in enumerate((folder/source/file).read_text(encoding='utf-8-sig').splitlines()):
            if not line.strip():continue
            row=json.loads(line); counters[source]['raw_rows']+=1
            # Catalog hierarchy runs leaf -> root; chat hierarchy runs root -> leaf.
            parsed=(row.get('product_name','').strip(),list(reversed(row.get('category',[])))) if 'product_name' in row else parse_chat(row)
            if not parsed:
                counters[source]['invalid_schema']+=1;continue
            description,path=parsed;category=map_category(path,description)
            if not category or len(description)<3 or len(description)>500:
                counters[source]['unmapped_or_invalid']+=1;rejected.append({'source':source,'index':index,'description':description,'path':path});continue
            records.append({'description':description,'category':category,'group':family(description),
                            'source':'Hulusiaa/'+source,'synthetic':'false','original_split':original_split,
                            'original_path':path,'source_file':file,'source_index':index})
    # Conflicting labels are quarantined, never decided by model predictions.
    from scripts.prepare_data import build_rows
    existing=build_rows(exclude_paths={'hulusiaa.normalized.csv'})
    old_labels={normalize(r['description']):r['category'] for r in existing}
    labels=defaultdict(set)
    for r in records:labels[normalize(r['description'])].add(r['category'])
    conflicting={key for key,values in labels.items() if len(values)>1 or (key in old_labels and old_labels[key] not in values)}
    seen={}; accepted=[]
    # Prefer catalog provenance for an identical product shared by both sources.
    for row in records:
        source=row['source'].split('/',1)[1];key=normalize(row['description'])
        if key in conflicting:
            counters[source]['conflicting_label']+=1;continue
        if key in old_labels:
            counters[source]['already_in_project']+=1;continue
        if key in seen:
            counters[source]['duplicate']+=1;continue
        seen[key]=row;accepted.append(row);counters[source]['accepted_unique']+=1
    # Reserve every family seen in upstream eval, including duplicates in catalog/train.
    reserved={r['group'] for r in records if r['original_split']=='eval'}
    for row in accepted:
        if row['group'] in reserved:
            row['holdout_split']='test' if int(hashlib.sha256(row['group'].encode()).hexdigest()[:8],16)%2 else 'validation'
        else:row['holdout_split']=''
    output=ROOT/'data/raw/hulusiaa.normalized.csv'
    with output.open('w',encoding='utf-8',newline='') as file:
        fields=['description','category','group','source','synthetic','holdout_split']
        writer=csv.DictWriter(file,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(accepted)
    audit={'sources':{s:dict(c) for s,c in counters.items()},'accepted_unique':len(accepted),
           'categories':dict(Counter(r['category'] for r in accepted)),
           'conflicting_descriptions':sorted(conflicting),'rejected':rejected,
           'upstream_eval_families':len(reserved),'reserved_rows':dict(Counter(r['holdout_split'] for r in accepted)),
           'normalized_sha256':hashlib.sha256(output.read_bytes()).hexdigest(),
           'provenance':'Source cards report scraped product names; label generation/human review is unverified. Not receipt photos or OCR ground truth.',
           'inputs':'Only product names. No assistant answers, category paths, prices or ingredients as features.',
           'grouping':'Normalized product name without quantity, pack size, numeric SKU, clothing size/colour; cross-source family grouping.',
           'license':'Both sources CC BY-NC 4.0; educational/noncommercial use, attribution required.'}
    (folder/'audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    REPORTS.mkdir(exist_ok=True)
    (REPORTS/'hulusiaa-data.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in audit.items() if k not in {'rejected','conflicting_descriptions'}},ensure_ascii=False),flush=True)

if __name__=='__main__':main()
