import httpx
import pytest
from PIL import Image

from src import ocr_backends


def test_paddle_routes_image_and_keeps_provenance(monkeypatch):
    expected = {'text':'KAĞIT POŞET 2,50', 'warnings':[], 'ocr':{'engine':'paddleocr','confidence':.91}}
    def post(url, files, timeout):
        assert url=='http://ocr-test:8001/recognize'
        assert files['file'][1].startswith(b'\x89PNG')
        return httpx.Response(200, json=expected, request=httpx.Request('POST',url))
    monkeypatch.setenv('PADDLEOCR_URL','http://ocr-test:8001')
    monkeypatch.setattr(httpx,'post',post)
    assert ocr_backends.recognize(Image.new('RGB',(40,40)), 'paddleocr')==expected


def test_paddle_failure_does_not_silently_run_different_engine(monkeypatch):
    def fail(*args,**kwargs):raise httpx.ConnectError('offline')
    monkeypatch.setattr(httpx,'post',fail)
    with pytest.raises(RuntimeError,match='PaddleOCR'):
        ocr_backends.recognize(Image.new('RGB',(40,40)), 'paddleocr')


def test_invalid_or_wrong_engine_result_is_rejected(monkeypatch):
    monkeypatch.setattr(httpx,'post',lambda *a,**k:httpx.Response(200,json={'text':'wrong','ocr':{'engine':'tesseract'}},request=httpx.Request('POST','http://ocr/recognize')))
    with pytest.raises(RuntimeError):ocr_backends.recognize(Image.new('RGB',(40,40)), 'paddleocr')
    with pytest.raises(ValueError):ocr_backends.selected_engine('made-up')


def test_text_pdf_extraction_does_not_call_paddle(monkeypatch):
    from src.receipts import extract_text
    monkeypatch.setattr(httpx,'post',lambda *a,**k:pytest.fail('Metin için OCR çağrılmamalı'))
    assert extract_text('TEST MARKET\nSÜT 20,00'.encode(),'receipt.txt',engine='paddleocr').startswith('TEST MARKET')
