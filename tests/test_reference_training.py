import csv
import json

import numpy as np
import pytest

from src.config import ROOT,MODELS
from src.text import normalize
from scripts.prepare_data import build_rows
from scripts.train_reference_anomaly import normalize_amounts,parse_reference_date


def test_original_test_stays_out_of_training():
    path=ROOT/'data/evaluation/reference-v3/test.jsonl'
    if not path.exists():pytest.skip('Henüz sabit referans testi oluşturulmadı.')
    frozen=[json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]
    rows=build_rows()
    split={normalize(r['description']):r['split'] for r in rows}
    for row in frozen:assert split.get(normalize(row['description'])) in {None,'test'}


def test_amount_features_do_not_mix_currency_scale():
    history=[1,2,3,5,8,12,15]
    assert np.allclose(normalize_amounts(history,[30,60]),normalize_amounts(np.array(history)*100,np.array([30,60])*100))
    assert parse_reference_date('2022-07-06 05:57:10 +0000').year==2022
    assert parse_reference_date('01/02/2018').month==1


def test_reference_ingestion_never_uses_category_as_text(tmp_path,monkeypatch):
    from scripts import normalize_references as module
    monkeypatch.setattr(module,'ROOT',tmp_path);monkeypatch.setattr(module,'REPORTS',tmp_path/'reports')
    for source in module.REFERENCES:
        folder=tmp_path/'data/raw/references'/source.replace('/','--');folder.mkdir(parents=True)
        if source.startswith('ramyapintchy/'):
            row={'Date':'2024-01-01','Transaction Description':'Score each.','Category':'Food & Drink','Amount':'10','Type':'Expense'}
        elif source.startswith('bukolafatunde/'):
            row={'Date':'01/01/2018','Description':'Thai Restaurant','Category':'Restaurants','Amount':'10','Transaction Type':'debit'}
        elif source.startswith('tharunprabu/'):
            row={'Date':'3/2/2022 10:11','Note':'','Category':'Food','Amount':'10','Income/Expense':'Expense','Currency':'INR'}
        else:row={'date':'2022-07-06 05:57:10 +0000','category':'Market','amount':'10'}
        with (folder/'records.csv').open('w',encoding='utf-8',newline='') as file:
            writer=csv.DictWriter(file,fieldnames=list(row));writer.writeheader();writer.writerow(row)
        (folder/'audit.json').write_text(json.dumps({'files':[{'name':'records.csv'}]}),encoding='utf-8')
    module.main()
    with (tmp_path/'data/raw/references.normalized.csv').open(encoding='utf-8') as file:records=list(csv.DictReader(file))
    assert len(records)==1
    assert records[0]['description']=='Thai Restaurant'
    assert records[0]['category']=='Restoran'
    with (tmp_path/'data/processed/reference-amounts.csv').open(encoding='utf-8') as file:assert len(list(csv.DictReader(file)))==4


def test_local_encoder_output_is_normalized():
    if not (MODELS/'embedding-e5/model.onnx').exists():pytest.skip('E5 ağırlıkları bu test imajında yok.')
    from src.embeddings import SentenceEncoder
    vectors=SentenceEncoder(model_dir='models/embedding-e5',prefix='query: ').transform(['tavuk eti','chicken meat'])
    assert vectors.shape==(2,384)
    assert np.all(np.isfinite(vectors))
    assert np.allclose(np.linalg.norm(vectors,axis=1),1,atol=1e-5)
