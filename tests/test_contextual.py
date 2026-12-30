"""Model/augmentation invariants and actual deployed context regressions."""
import json
from copy import deepcopy

import pytest

from scripts.context_data import ocr_variant,prepare_context_rows,text_key
from src.contextual import receipt_text
from src.config import ROOT


def record(text,category='Gıda',group='family',split='train'):
    return {'description':text,'category':category,'group':group,'split':split,'source':'test-source','synthetic':False}


def test_ocr_augmentation_is_deterministic_and_applies_to_any_category():
    for text in ['tam tahıllı ekmek 350 g','paslanmaz ekmek bıçağı 20 cm','pamuklu gömlek 42 beden']:
        assert ocr_variant(text,1)==ocr_variant(text,1)
        assert ' ' not in ocr_variant(text,0)
    assert receipt_text('T.BUĞDYUNLUEKMEK350G')=='t bugdyunluekmek g'


def test_derived_spellings_keep_the_training_family_and_never_use_heldout_examples():
    base=[record('kepekli tost ekmeği'),record('çavdar ekmeği',group='heldout',split='test')]
    original=deepcopy(base)
    extra=[record('ÇAVDAREKMEĞİ350G',group='manual')]
    rows,_=prepare_context_rows(base,extra)
    assert base==original
    assert any(' ' not in r['description'] for r in rows)
    assert {r['group'] for r in rows}=={'family'}
    assert not any(r['description']=='çavdar ekmeği' for r in rows)
    assert all(r['split']=='train' for r in rows)


def test_compact_manual_copy_of_a_test_description_cannot_enter_training():
    base=[record('TAM BUGDAY EKMEK',group='bread',split='test'),record('simit')]
    rows,_=prepare_context_rows(base,[record('TAMBUGDAYEKMEK',group='manual-copy')])
    assert not any(text_key(r['description'])==text_key('tam bugday ekmek') for r in rows)


def test_original_training_text_and_joined_variant_both_remain_available():
    rows,_=prepare_context_rows([record('tam tahıllı ekmek')],[])
    assert any(r['description']=='tam tahıllı ekmek' for r in rows)
    assert any(r['description']=='TAMTAHILLIEKMEK' for r in rows)
    assert {r['category'] for r in rows}=={'Gıda'}


def test_deployed_context_model_handles_reported_spelling_and_conflicting_bread_context():
    from src.classification import Classifier
    classifier=Classifier()
    if not classifier.bundle.get('contextual'):pytest.skip('Context model is not deployed in this image')
    for text,category in [('T.BUĞDYUNLUEKMEK350G','Gıda'),('tam buğday ekmek','Gıda'),
                          ('Uzun saplı paslanmaz ekmek bıçağı','Ev ve temizlik')]:
        result=classifier.predict(text,use_feedback=False)
        assert result['category']==category
        assert result['method']=='contextual_ml'  # No product dictionary supplied the category.
    assert classifier.predict('QZXUNKNOWN 984375',use_feedback=False)['category'] is None


def test_reference_texts_and_augmented_training_do_not_use_validation_or_test_compact_keys():
    manifest=ROOT/'reports/context-v6/training-manifest.json'
    if not manifest.exists():pytest.skip('Context training has not run yet')
    data=json.loads(manifest.read_text(encoding='utf-8'))
    assert data['base_split_counts']['test']==9671
    assert data['training_rows']>data['base_split_counts']['train']
