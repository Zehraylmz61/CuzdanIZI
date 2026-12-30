"""Map pinned source labels to the fixed FinTrack taxonomy and freeze families."""
import csv
import hashlib
import json
import re
from collections import Counter,defaultdict

from src.config import ROOT,REPORTS,CATEGORIES
from src.text import normalize
from scripts.context_data import text_key
from scripts.normalize_hulusiaa import parse_chat,words

ROOT_DATA=ROOT/'data/raw/additional-sources'
SOURCE_NER='gururaser/turkish-ecommerce-ner-dataset'
SOURCE_CORU='Timokerr/CORU'
RANK={'train':0,'validation':1,'test':2}


def ner_category(row):
    domain=normalize(row['category_domain']);types=' '.join(words(e['text']) for e in row.get('entities',[]) if e['label']=='CATEGORY')
    if domain=='kozmetik':return 'Sağlık','source_domain_cosmetics'
    if re.search(r'\b(?:ayakkabi\w*|sneaker|loafer|bot|botu|cizme|terlik|pantolon|mont\w*|ceket\w*|kaban|elbise|tisort\w*|t shirt|sort\w*|corap|sutyen|iclik|eldiven\w*|sweatshirt|esofman|palto)\b',types):
        return 'Giyim','source_product_type_clothing_or_footwear'
    if re.search(r'\b(?:canta\w*|cuzdan|kemer|saat\w*|bileklik|gozlugu|gozlugi)\b',types):return 'Aksesuar','source_product_type_personal_accessory'
    if domain=='kisisel bakim':
        if re.search(r'\b(?:sabun\w*|islak havlu)\b',types):return 'Ev ve temizlik','existing_household_soap_and_wipes_policy'
        return 'Sağlık','source_domain_personal_care'
    if re.search(r'\b(?:oyun konsol\w*)\b',types):return 'Eğlence','source_product_type_entertainment'
    if re.search(r'\b(?:robot supurge|airfryer|camasir makinesi|bulasil?ik makinesi)\b',types):return 'Ev ve temizlik','source_product_type_household_appliance'
    mapping={'ayakkabi':'Giyim','giyim':'Giyim','aksesuar':'Aksesuar','canta':'Aksesuar',
             'elektronik':'Diğer','ev & mutfak':'Ev ve temizlik','mobilya & dekorasyon':'Ev ve temizlik'}
    if domain=='spor & outdoor':
        return ('Aksesuar','source_type_bag') if 'canta' in types else ('Giyim','source_domain_outdoor_apparel')
    return mapping.get(domain),'source_domain_mapping'


def coru_category(label):
    name=normalize(label)
    if not name:return None
    if name in {'cleaning supplies','laundry & detergents','disposables & napkins','furniture','home appliances'}:return 'Ev ve temizlik'
    if name in {'personal care, skin & body care','baby care','hair, shower, bath & soap'}:return 'Sağlık'
    if name=='stationary':return 'Kırtasiye'
    if name=='footwear':return 'Giyim'
    if name in {'mobile & tablets','party supplies and gifts'}:return 'Diğer'
    food={'water','poultry','vegetables & fruits','bakery','chocolates, sweets & desserts','sauces, dressings & condiments',
          'dairy & eggs','chips & crackers','cooking ingredients','soft drinks & juices','beef & processed meat','biscuits & cakes',
          'tins, jars & packets','tea, coffee & hot drinks','rice, pasta & pulses','vegetables & herbs','jams, spreads & syrups',
          'tea and coffee','sweets & desserts','condiments, dressings & marinades','breakfast cereals & bars','sugar & home baking',
          'fruits','nuts, dates & dried fruits','beef & lamb meat'}
    return 'Gıda' if name in food else None


def cosmetic_relabels():
    """Use original category paths to migrate old cosmetics, never model guesses."""
    migrated={};folder=ROOT/'data/raw/hulusiaa'
    for name in ['Data/train_data.jsonl','Data/eval_data.jsonl']:
        path=folder/'turkish-product-category-finetune-openai'/name
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            if not line.strip():continue
            parsed=parse_chat(json.loads(line))
            if not parsed:continue
            description,parts=parsed;parts=[words(p) for p in parts]
            if not parts or parts[0]!='kisisel bakim kozmetik saglik':continue
            name_text=words(description)
            if re.search(r'\b(?:kupe|kolye|bileklik|yuzuk|bilezik|halhal|bros|taki|sac tokasi|sac bandi)\b',name_text):continue
            # Household soap remains household, while cosmetics/hair/skin care
            # follow the user's explicit Sağlık policy.
            if 'sabun' in name_text or 'islak havlu' in name_text:continue
            migrated[normalize(description)]='Sağlık'
    return migrated


def main():
    folder=ROOT/'data/processed/additional-v7';folder.mkdir(parents=True,exist_ok=True)
    base=list(csv.DictReader((ROOT/'data/processed/expenses.csv').open(encoding='utf-8')))
    relabels=cosmetic_relabels();changes=[]
    for row in base:
        category=relabels.get(normalize(row['description']))
        if category and category!=row['category']:
            changes.append({'description':row['description'],'before':row['category'],'after':category,'source':row['source'],'split':row['split']})
            row['category']=category
    ner_rows=[];quarantine=[];mapping_counts=Counter();span_errors=0
    for line in (ROOT_DATA/'gururaser--turkish-ecommerce-ner-dataset/train.jsonl').read_text(encoding='utf-8').splitlines():
        raw=json.loads(line);category,basis=ner_category(raw)
        if category not in CATEGORIES:
            quarantine.append({'source':SOURCE_NER,'source_id':raw['id'],'reason':'unmapped_category'});continue
        anchors=[normalize(e['text']) for e in raw['entities'] if e['label'] in {'BRAND','MODEL','CATEGORY'}]
        family='ner:'+re.sub(r'\s+',' ',' '.join(anchors)).strip()
        split_value=int(hashlib.sha256(family.encode()).hexdigest()[:8],16)%100
        split='test' if split_value<20 else 'validation' if split_value<40 else 'train'
        span_errors+=sum(raw['product_name'][e['start']:e['end']]!=e['text'] for e in raw['entities'])
        row={'description':raw['product_name'],'category':category,'group':family,'source':SOURCE_NER,'synthetic':True,'split':split,
             'source_id':raw['id'],'source_category':raw['category_domain'],'mapping_basis':basis,'entities':raw['entities']}
        ner_rows.append(row);mapping_counts[(raw['category_domain'],category)]+=1
    coru_all=[];coru_rows=[];filtered=Counter()
    for file,split in [('train.csv','train'),('val.csv','validation'),('test.csv','test')]:
        for index,raw in enumerate(csv.DictReader((ROOT_DATA/'Timokerr--CORU/IE'/file).open(encoding='utf-8-sig'))):
            category=coru_category(raw['class']);text=raw['Item_Name'].strip()
            if category not in CATEGORIES:
                quarantine.append({'source':SOURCE_CORU,'source_id':f'{file}:{index}','reason':'unmapped_category','source_category':raw['class']});continue
            row={'description':text,'category':category,'group':'coru:'+text_key(text),'source':SOURCE_CORU,'synthetic':False,'split':split,
                 'source_id':f'{file}:{index}','source_category':raw['class'],'mapping_basis':'source_item_class'}
            coru_all.append(row)
            if re.search(r'[\u0600-\u06ff]',text) or len(re.findall(r'[A-Za-z]',text))<3:
                filtered['non_latin_classifier_input']+=1;continue
            coru_rows.append(row)
    all_rows=base+ner_rows+coru_rows
    parents={}
    def find(key):
        parents.setdefault(key,key)
        if parents[key]!=key:parents[key]=find(parents[key])
        return parents[key]
    def union(a,b):
        a,b=find(a),find(b)
        if a!=b:parents[b]=a
    seen={};label_sets=defaultdict(set)
    for row in all_rows:
        key=text_key(row['description'])
        if not key:continue
        label_sets[key].add(row['category'])
        if key in seen:union(row['group'],seen[key])
        else:seen[key]=row['group']
    conflicts={key for key,labels in label_sets.items() if len(labels)>1}
    # More restrictive upstream/frozen splits always win across duplicate families.
    ranks={}
    for row in all_rows:
        group=find(row['group']);ranks[group]=max(ranks.get(group,0),RANK[row['split']])
    names={v:k for k,v in RANK.items()};accepted=[];duplicate_keys=set()
    for row in all_rows:
        key=text_key(row['description'])
        if key in conflicts or not key:
            quarantine.append({'source':row['source'],'source_id':row.get('source_id'),'description':row['description'],'reason':'conflicting_labels_or_empty_key'});continue
        exact=(normalize(row['description']),row['category'])
        if exact in duplicate_keys:continue
        duplicate_keys.add(exact)
        row={**row,'group':find(row['group']),'split':names[ranks[find(row['group'])]]}
        accepted.append(row)
    included_ner={a['source_id'] for a in accepted if a['source']==SOURCE_NER}
    ner_export=[{**r,'group':find(r['group']),'split':names[ranks[find(r['group'])]],
                 'included_in_combined':r['source_id'] in included_ner} for r in ner_rows]
    for name,rows in [('ner-labeled.jsonl',ner_export),('coru-labeled-all-languages.jsonl',coru_all),('labels-migrated.jsonl',changes),
                      ('quarantine.jsonl',quarantine),('combined.jsonl',accepted)]:
        (folder/name).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in rows),encoding='utf-8')
    with (folder/'ner-fintrack-labeled.csv').open('w',encoding='utf-8-sig',newline='') as output:
        writer=csv.DictWriter(output,fieldnames=['source_id','description','category','source_category','split','group','included_in_combined'],extrasaction='ignore')
        writer.writeheader();writer.writerows(ner_export)
    fields=['description','category','group','source','synthetic','split']
    with (folder/'expenses.csv').open('w',encoding='utf-8',newline='') as output:
        writer=csv.DictWriter(output,fieldnames=fields,extrasaction='ignore');writer.writeheader();writer.writerows(accepted)
    assert set(r['category'] for r in accepted)<=set(CATEGORIES)
    report={'labels':CATEGORIES,'ner_raw_rows':1700,'ner_labeled_rows':len(ner_rows),'ner_source_is_synthetic':True,
            'ner_span_mismatches':span_errors,'ner_mapping':[{'source_category':a,'fintrack_category':b,'rows':n} for (a,b),n in sorted(mapping_counts.items())],
            'coru_labeled_all_languages':len(coru_all),'coru_latin_candidates':len(coru_rows),'coru_excluded_from_latin_classifier':dict(filtered),
            'cosmetics_policy_relabels':len(changes),'quarantined':len(quarantine),'conflicting_compact_keys':len(conflicts),
            'accepted_rows':len(accepted),'by_source':dict(Counter(r['source'] for r in accepted)),
            'by_category':dict(Counter(r['category'] for r in accepted)),
            'split_counts':dict(Counter(r['split'] for r in accepted)),
            'source_split_counts':{source:dict(Counter(r['split'] for r in accepted if r['source']==source)) for source in sorted({r['source'] for r in accepted})},
            'dataset_sha256':hashlib.sha256((folder/'expenses.csv').read_bytes()).hexdigest(),
            'split_policy':'Existing and upstream heldout family assignments preserved or promoted to stricter split; brand/model/type NER families; compact quantity-normalized duplicate closure.',
            'limitation':'NER is synthetic; mapping is an explicit FinTrack taxonomy conversion, not independent human gold. CORU Arabic labels are retained but not fed to the Latin-only text classifier. Cosmetic label policy changed; old and new models must be scored against the same migrated labels.'}
    (REPORTS/'additional-data-v7.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True,indent=2),flush=True)


if __name__=='__main__':main()
