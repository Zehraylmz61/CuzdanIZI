import csv
import json
from collections import defaultdict

import pytest

from scripts.normalize_additional_sources import ner_category,coru_category
from scripts.context_data import text_key
from src.config import ROOT,CATEGORIES


def test_short_ocr_noise_abstains_even_with_high_model_confidence(monkeypatch):
    import numpy as np
    import src.contextual as contextual
    monkeypatch.setattr(contextual,'model_evidence',lambda bundle,texts:(
        np.array(['Gıda']*len(texts)),np.ones(len(texts)),np.ones(len(texts)),np.ones(len(texts))))
    bundle={'confidence_policy':{'probability':.65,'margin':.15,'similarity':.25,'minimum_letters':3}}
    assert contextual.accepted_predictions(bundle,['FT 123','Süt 1L','Q 99'])[4].tolist()==[False,True,False]
    del bundle['confidence_policy']['minimum_letters']
    assert contextual.accepted_predictions(bundle,['FT 123'])[4].tolist()==[True]


@pytest.mark.parametrize('domain,kind,expected',[
    ('Ayakkabı','Koşu Ayakkabısı','Giyim'),('Spor & Outdoor','Outdoor Mont','Giyim'),
    ('Aksesuar','Sneaker','Giyim'),('Giyim','Cüzdan','Aksesuar'),
    ('Kozmetik','Likit Ruj','Sağlık'),('Kişisel Bakım','Şampuan','Sağlık'),
    ('Ev & Mutfak','Tencere','Ev ve temizlik'),('Elektronik','Smart TV','Diğer')])
def test_source_labels_are_mapped_to_existing_fintrack_categories(domain,kind,expected):
    category,_=ner_category({'category_domain':domain,'entities':[{'label':'CATEGORY','text':kind}]})
    assert category==expected and category in CATEGORIES


@pytest.mark.parametrize('source,expected',[('Bakery','Gıda'),('Cleaning Supplies','Ev ve temizlik'),
    ('Footwear','Giyim'),('Personal care, skin & body care','Sağlık'),('Stationary','Kırtasiye')])
def test_coru_source_category_mapping(source,expected):
    assert coru_category(source)==expected
    assert coru_category('UNMAPPED_NEW_CLASS') is None


def test_new_combined_dataset_does_not_share_family_or_compact_description_between_splits():
    path=ROOT/'data/processed/additional-v7/expenses.csv'
    if not path.exists():pytest.skip('Additional source preparation not run')
    rows=list(csv.DictReader(path.open(encoding='utf-8')))
    families=defaultdict(set);descriptions=defaultdict(set)
    for row in rows:
        assert row['category'] in CATEGORIES
        families[row['group']].add(row['split']);descriptions[text_key(row['description'])].add(row['split'])
    assert all(len(s)==1 for s in families.values())
    assert all(len(s)==1 for s in descriptions.values())


def test_all_ner_records_receive_only_fintrack_labels_and_cosmetics_are_health():
    path=ROOT/'data/processed/additional-v7/ner-labeled.jsonl'
    if not path.exists():pytest.skip('NER preparation not run')
    rows=[json.loads(s) for s in path.read_text(encoding='utf-8').splitlines()]
    assert len(rows)==1700
    assert all(r['category'] in CATEGORIES for r in rows)
    assert all(r['category']=='Sağlık' for r in rows if r['source_category']=='Kozmetik')
    assert all(r['category']=='Giyim' for r in rows if r['source_category']=='Ayakkabı')


def test_new_ocr_manifest_preserves_legacy_holdouts_and_coru_parent_receipts():
    folder=ROOT/'data/raw/receipt-training-v7'
    if not (folder/'manifest.json').exists():pytest.skip('New OCR preparation not run')
    rows={split:[json.loads(s) for s in (folder/(split+'.jsonl')).read_text(encoding='utf-8').splitlines()]
          for split in ['train','validation','test']}
    for split in rows:
        assert all(r.get('legacy_split',split)==split for r in rows[split])
    assert sum(r.get('legacy_split')=='test' for r in rows['test'])==156
    for a,b in [('train','validation'),('train','test'),('validation','test')]:
        for key in ['text_group','image_sha256','parent_id']:
            assert not ({r[key] for r in rows[a] if r.get(key)} & {r[key] for r in rows[b] if r.get(key)})
