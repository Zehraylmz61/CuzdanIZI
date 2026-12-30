"""OCR motor seçimi; Paddle hatası sessizce Tesseract sonucu gibi sunulmaz."""
import io
import os

import httpx

ENGINES = ('paddleocr', 'tesseract')


def selected_engine(engine=None):
    value = engine or os.getenv('OCR_BACKEND', 'tesseract')
    if value not in ENGINES:
        raise ValueError('OCR motoru paddleocr veya tesseract olmalı.')
    return value


def recognize(image, engine=None, *, retry_regions=None,profile=None):
    engine = selected_engine(engine)
    if engine == 'tesseract':
        from src.ocr import recognize as tesseract
        return tesseract(image)
    if image.width * image.height > 25_000_000:
        raise ValueError('Görsel en fazla 25 megapiksel olabilir.')
    buffer = io.BytesIO(); image.save(buffer, format='PNG')
    url = os.getenv('PADDLEOCR_URL', 'http://ocr:8001').rstrip('/')
    try:
        params={}
        if retry_regions is not None:params['retry_regions']=str(retry_regions).lower()
        if profile is not None:params['profile']=profile
        options={'params':params} if params else {}
        response = httpx.post(url + '/recognize', files={'file': ('receipt.png', buffer.getvalue(), 'image/png')}, timeout=300,**options)
        response.raise_for_status()
        result = response.json()
        if not isinstance(result.get('text'), str) or result.get('ocr', {}).get('engine') != 'paddleocr':
            raise ValueError('PaddleOCR servisi geçersiz yanıt verdi.')
        return result
    except (httpx.HTTPError, ValueError) as exc:
        raise RuntimeError('PaddleOCR servisine erişilemedi veya okuma tamamlanamadı. Docker ocr servisini kontrol edin ya da Tesseract seçin.') from exc
