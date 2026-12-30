import hashlib
import json

import pytest

import scripts.promote_receipt_ocr_v7 as promotion


@pytest.fixture
def prepared(tmp_path,monkeypatch):
    models=tmp_path/'models';reports=tmp_path/'reports'
    for name in ['ocr-adaptation','ocr-adaptation-v7']:
        folder=models/name/'inference';folder.mkdir(parents=True)
        (folder/'inference.pdiparams').write_bytes(name.encode())
    (reports/'context-v7').mkdir(parents=True)
    def write(path,value):path.write_text(json.dumps(value),encoding='utf-8')
    sha=lambda name:hashlib.sha256((models/name/'inference/inference.pdiparams').read_bytes()).hexdigest()
    write(models/'ocr-adaptation-v7/deployment.json',{'accepted':True,'export_verified':True,
        'inference_sha256':sha('ocr-adaptation-v7'),'acceptance_gates':{'recognition_passed':True}})
    write(reports/'ocr-finetuning-v7.json',{'status':'completed'})
    write(reports/'ocr-finetuning.json',{'previous_model':True})
    real={'models':{'current':{'weights_sha256':sha('ocr-adaptation')},
                    'candidate':{'weights_sha256':sha('ocr-adaptation-v7')}},'passed':True,'gates':{'no_correct_total_lost':True}}
    write(reports/'real-receipt-v7.json',real)
    (tmp_path/'compose.yaml').write_text('FINTRACK_OCR_MODEL_ROOT: ${FINTRACK_OCR_MODEL_ROOT:-/app/models/ocr-adaptation}\n',encoding='utf-8')
    for key,value in [('ROOT',tmp_path),('MODELS',models),('REPORTS',reports)]:monkeypatch.setattr(promotion,key,value)
    return tmp_path,models,reports,real,write


def test_ocr_promotion_requires_export_and_real_photos_and_keeps_old_report(prepared):
    root,models,reports,_,_=prepared
    promotion.main()
    assert '/ocr-adaptation-v7}' in (root/'compose.yaml').read_text()
    assert json.loads((reports/'ocr-finetuning.json').read_text())['production_selected']
    assert json.loads((reports/'context-v7/before-ocr-finetuning.json').read_text())=={'previous_model':True}
    assert (models/'ocr-adaptation/inference/inference.pdiparams').read_bytes()==b'ocr-adaptation'


def test_full_photo_regression_keeps_current_ocr_even_when_crop_validation_passes(prepared):
    root,models,reports,real,write=prepared
    real.update(passed=False,gates={'no_correct_total_lost':False});write(reports/'real-receipt-v7.json',real)
    promotion.main()
    assert '/ocr-adaptation}' in (root/'compose.yaml').read_text()
    assert json.loads((reports/'ocr-finetuning.json').read_text())=={'previous_model':True}
    decision=json.loads((models/'ocr-adaptation-v7/deployment.json').read_text())
    assert decision['export_validation_accepted'] and not decision['accepted']


def test_changed_candidate_weights_cannot_be_promoted(prepared):
    root,models,reports,_,_=prepared
    (models/'ocr-adaptation-v7/inference/inference.pdiparams').write_bytes(b'not-the-evaluated-model')
    with pytest.raises(ValueError,match='Unverified'):promotion.main()
    assert '/ocr-adaptation}' in (root/'compose.yaml').read_text()
    assert not (reports/'ocr-v7-promotion.json').exists()
