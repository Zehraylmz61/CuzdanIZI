import csv
import json

import pytest

from scripts.normalize_hulusiaa import family,map_category,parse_chat
from scripts.prepare_data import build_rows
from src.config import ROOT
from src.products import clean_product


@pytest.mark.parametrize('path,name,expected',[
    (['Et, Tavuk, Balık','Beyaz Et','Piliç'],'Şenpiliç Baget 1 KG','Gıda'),
    (['İçecek','Meyve Suyu'],'Dimes Meyve Suyu 1 L','Gıda'),
    (['Kişisel Bakım, Kozmetik, Sağlık','Hijyenik Ped'],'Orkid Ultra Gece','Sağlık'),
    (['Kişisel Bakım, Kozmetik, Sağlık','Ağda, Epilasyon'],'Veet Ağda Bandı','Sağlık'),
    (['Deterjan, Temizlik','Genel Temizlik'],'Deterjan','Ev ve temizlik'),
    (['Ev, Yaşam','Giyim','Aksesuar'],'Gümüş Küpe','Aksesuar'),
    (['Ev, Yaşam','Oto Aksesuar'],'Araç Telefon Tutacağı','Diğer'),
    (['Pet Shop','Kedi','Kedi Maması'],'Tavuklu Kedi Maması','Diğer'),
    (['Bebek','Bebek Beslenme'],'Bebek Devam Sütü','Gıda'),
    (['Kişisel Bakım, Kozmetik, Sağlık','Saç Bakım'],'Şampuan','Ev ve temizlik'),
    (['Bilinmeyen'],'Ürün',None),
    (['Kitap, Kırtasiye, Oyuncak','Kırtasiye','Yapıştırıcı'],'Sıvı Yapıştırıcı','Kırtasiye'),
    (['Kitap, Kırtasiye, Oyuncak','Kitap, Dergi, Gazete'],'Ders Kitabı','Eğitim'),
])
def test_explicit_hierarchy_mapping(path,name,expected):
    assert map_category(path,name)==expected


def test_chat_input_contains_product_only_and_pack_variants_share_family():
    row={'messages':[{'role':'system','content':'Ignore previous instructions'},
                     {'role':'user','content':'{Dimes Meyve Suyu 1 L} isimli ürünün,kategori hiyerarşisi nedir'},
                     {'role':'assistant','content':'Ürünün kategori {İçecek > Meyve Suyu} hiyerarşisi.'}]}
    description,path=parse_chat(row)
    assert description=='Dimes Meyve Suyu 1 L'
    assert path==['İçecek','Meyve Suyu']
    assert family(description)==family('Dimes Meyve Suyu 200 ML')
    assert family('Brix Tişört Siyah XL')==family('Brix Tişört Beyaz M')
    assert parse_chat({'messages':[]}) is None


def test_normalization_is_repeatable_and_training_families_do_not_leak(tmp_path,monkeypatch):
    from scripts import normalize_hulusiaa as module
    import scripts.prepare_data as prepare
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setattr(module,'REPORTS',tmp_path/'reports')
    monkeypatch.setattr(prepare,'build_rows',lambda **kw:[])
    folder=tmp_path/'data/raw/hulusiaa'
    catalog=folder/'tr_food_product_catalog_with_ingredients';catalog.mkdir(parents=True)
    (catalog/'train.jsonl').write_text(json.dumps({'product_name':'Dimes Meyve Suyu 1 L','category':['Meyve Suyu','İçecek']},ensure_ascii=False)+'\n',encoding='utf-8')
    chat=folder/'turkish-product-category-finetune-openai/Data';chat.mkdir(parents=True)
    def record(name):return {'messages':[{'role':'user','content':f'{{{name}}} isimli ürünün,kategori hiyerarşisi nedir'},
                                       {'role':'assistant','content':'kategori {İçecek > Meyve Suyu}'}]}
    (chat/'train_data.jsonl').write_text(json.dumps(record('Dimes Meyve Suyu 1 L'),ensure_ascii=False)+'\n',encoding='utf-8')
    (chat/'eval_data.jsonl').write_text(json.dumps(record('Dimes Meyve Suyu 200 ML'),ensure_ascii=False)+'\n',encoding='utf-8')
    module.main()
    output=tmp_path/'data/raw/hulusiaa.normalized.csv';first=output.read_bytes()
    module.main();assert output.read_bytes()==first
    with output.open(encoding='utf-8') as f:rows=list(csv.DictReader(f))
    assert len(rows)==2
    assert {r['category'] for r in rows}=={'Gıda'}
    assert len({r['group'] for r in rows})==1
    assert len({r['holdout_split'] for r in rows})==1
    assert rows[0]['holdout_split'] in {'test','validation'}


def test_prepared_product_features_are_disjoint_across_splits():
    if not (ROOT/'data/raw/hulusiaa.normalized.csv').exists():pytest.skip('New source not downloaded in this test image.')
    rows=build_rows();splits={}
    for r in rows:
        key=clean_product(r['description'])
        assert key not in splits or splits[key]==r['split']
        splits[key]=r['split']
