import io
import hashlib
import json
import logging
import os
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from threading import Lock
from typing import Literal

import numpy as np
from fastapi import FastAPI, File, HTTPException, UploadFile
from PIL import Image, ImageOps, UnidentifiedImageError

from src.ocr import rows_from_words
from src.ocr_regions import refine_regions
from src.ocr_layout import layout_issues
from src.ocr_boxes import deduplicate_words
from src.ocr_recovery import recover_merged_rows
from src.ocr_orientation import needs_orientation_retry,receipt_score
from src.receipt_parser import DATE

pipelines={};readers={};active_profile='base'
inference_lock=Lock()
DETECTION_MODEL='PP-OCRv5_server_det'
RECOGNITION_MODEL='latin_PP-OCRv5_mobile_rec'
MODEL_ROOT=Path(os.getenv('FINTRACK_OCR_MODEL_ROOT','/app/models/ocr-adaptation'))
logger=logging.getLogger(__name__)


def available_adapted():
    return all((MODEL_ROOT/'inference'/name).exists() for name in ['inference.json','inference.pdiparams','inference.yml'])


def model_options(profile):
    options={'device':'cpu','cpu_threads':2,'enable_mkldnn':False}
    if profile=='adapted':
        if not available_adapted():raise ValueError('Uyarlanmış OCR modeli hazır değil.')
        deployment=json.loads((MODEL_ROOT/'deployment.json').read_text())
        checksum=deployment.get('inference_sha256')
        if checksum and hashlib.sha256((MODEL_ROOT/'inference/inference.pdiparams').read_bytes()).hexdigest()!=checksum:
            raise ValueError('Uyarlanmış OCR ağırlığı doğrulanan dosyayla eşleşmiyor.')
        options['model_dir']=str(MODEL_ROOT/'inference')
    return options


def get_pipeline(profile):
    from paddleocr import PaddleOCR
    if profile not in pipelines:
        options=model_options(profile)
        directory=options.pop('model_dir',None)
        pipelines[profile]=PaddleOCR(text_detection_model_name=DETECTION_MODEL,text_recognition_model_name=RECOGNITION_MODEL,
            text_recognition_model_dir=directory,use_doc_orientation_classify=True,use_doc_unwarping=False,
            use_textline_orientation=True,text_rec_score_thresh=.3,text_det_limit_side_len=1280,text_det_limit_type='max',**options)
    return pipelines[profile]


def read_crops(profile,crops):
    from paddleocr import TextRecognition
    if profile not in readers:readers[profile]=TextRecognition(model_name=RECOGNITION_MODEL,**model_options(profile))
    output=[]
    for result in readers[profile].predict(crops,batch_size=3):
        data=result.json
        if callable(data):data=data()
        data=data.get('res',data)
        output.append({'text':str(data.get('rec_text','')),'confidence':round(float(data.get('rec_score',0))*100,2)})
    return output


def result_words(result):
    data=result.json
    if callable(data):data=data()
    data=data.get('res',data);words=[]
    for text,score,polygon in zip(data.get('rec_texts',[]),data.get('rec_scores',[]),data.get('rec_polys',data.get('dt_polys',[]))):
        points=np.asarray(polygon);left,top=points.min(axis=0);right,bottom=points.max(axis=0)
        words.append({'text':text,'confidence':float(score)*100,'x':int(left),'y':int(top),
                      'w':max(1,int(right-left)),'h':max(1,int(bottom-top)),'quad':points.tolist()})
    return words,data


def read_band(profile,crop):
    words=[]
    for result in get_pipeline(profile).predict(crop,use_doc_orientation_classify=False,use_doc_unwarping=False,
                                               use_textline_orientation=True,text_det_limit_side_len=1600):
        found,_=result_words(result);words.extend(found)
    return words


@asynccontextmanager
async def lifespan(app):
    global active_profile
    deployment=MODEL_ROOT/'deployment.json'
    metadata=json.loads(deployment.read_text()) if deployment.exists() else {}
    if available_adapted() and metadata.get('accepted') and metadata.get('export_verified'):
        active_profile='adapted'
    get_pipeline(active_profile)
    yield


app=FastAPI(title='FinTrack PaddleOCR',lifespan=lifespan)


@app.get('/health')
def health():
    return {'status':'ok','ready':active_profile in pipelines,'engine':'paddleocr','ocr_version':'PP-OCRv5',
            'recognition_model':RECOGNITION_MODEL,'recognition_profile':active_profile,'adapted_available':available_adapted(),
            'detection_model':DETECTION_MODEL,'language':'Turkish / Latin','device':'cpu','region_retry':True,
            'model_directory':MODEL_ROOT.name}


@app.post('/recognize')
def recognize(file:UploadFile=File(...),retry_regions:bool=True,profile:Literal['auto','base','adapted']='auto'):
    started=time.monotonic();profile=active_profile if profile=='auto' else profile
    content=file.file.read(100*1024*1024+1)
    if len(content)>100*1024*1024:raise HTTPException(413,'Görsel çok büyük.')
    try:
        with Image.open(io.BytesIO(content)) as image:
            if image.width*image.height>25_000_000:raise ValueError('Görsel en fazla 25 megapiksel olabilir.')
            pixels=np.array(ImageOps.exif_transpose(image).convert('RGB'))[:,:,::-1].copy()
    except (UnidentifiedImageError,Image.DecompressionBombError,ValueError,OSError) as exc:
        raise HTTPException(422,'Geçerli bir fiş görüntüsü gerekli.') from exc
    words=[];rotation=0;retries=[];warnings=[];bands=[];orientation_retry=None;processed=None
    cleanup=[]
    def clean_boxes(found,stage):
        cleaned=deduplicate_words(found)
        if len(cleaned)<len(found):cleanup.append({'stage':stage,'removed':len(found)-len(cleaned)})
        return cleaned
    try:
        with inference_lock:
            for result in list(get_pipeline(profile).predict(pixels)):
                found,data=result_words(result);words.extend(found)
                words=clean_boxes(words,'detection')
                rotation=data.get('doc_preprocessor_res',{}).get('angle',0)
                processed=result.get('doc_preprocessor_res',{}).get('output_img')
                if needs_orientation_retry(words,rotation):
                    alternate=[];alternate_image=pixels
                    for retry in list(get_pipeline(profile).predict(pixels,use_doc_orientation_classify=False,
                                                                   use_doc_unwarping=False,use_textline_orientation=True)):
                        more,_=result_words(retry);alternate.extend(more)
                        alternate_image=retry.get('doc_preprocessor_res',{}).get('output_img',pixels)
                    before=receipt_score(words);after=receipt_score(alternate)
                    accepted=after[0]>=2 and after>before
                    orientation_retry={'initial_rotation':rotation,'before_items':before[0],'after_items':after[0],'accepted':accepted}
                    if accepted:
                        words=clean_boxes(alternate,'orientation_retry');rotation=0;processed=alternate_image
                        warnings.append('Belge yönü ürün/fiyat yerleşimiyle kontrol edilip yeniden okundu.')
                if retry_regions:
                    if processed is None and rotation in (0,-1):processed=pixels
                    if isinstance(processed,np.ndarray):
                        try:
                            words,bands=recover_merged_rows(processed,words,lambda crop:read_band(profile,crop))
                            words=clean_boxes(words,'band_retry')
                            words,retries=refine_regions(processed,words,lambda crops:read_crops(profile,crops))
                            words=clean_boxes(words,'recognition_retry')
                        except Exception:
                            logger.exception('Regional recognition failed; initial OCR retained')
                            warnings.append('Satır yeniden okuma tamamlanamadı; ilk okuma korundu. Metni kontrol edin.')
                    else:warnings.append('Döndürülmüş görüntünün satır koordinatları doğrulanamadı; bölgesel okuma atlandı.')
    except ValueError as exc:raise HTTPException(422,str(exc)) from exc
    except Exception as exc:
        logger.exception('PaddleOCR inference failed')
        raise HTTPException(503,'PaddleOCR görüntüyü işleyemedi; servis günlüklerini kontrol edin.') from exc
    lines=rows_from_words(words);text='\n'.join(line['text'] for line in lines)
    confidence=float(np.mean([w['confidence'] for w in words]))/100 if words else 0
    if confidence<.65:warnings.append('Görüntü düşük OCR güveniyle okundu; ürünleri ve tutarları kontrol edin.')
    unresolved=sum(not row['accepted'] and not row.get('verified_unchanged',False) for row in retries)
    if unresolved:warnings.append(f'{unresolved} satır tekrar okundu ancak güvenle düzeltilemedi; satırları kontrol edin.')
    dates=set(DATE.findall(text))
    if len(dates)>1:warnings.append('Belgede birden fazla tarih okundu; belge tarihini kontrol edin.')
    issues=layout_issues(words)
    if issues:warnings.append(f'{len(issues)} satırda ürün/fiyat eşleşmesi belirsiz; satır eşleştirme kontrolünü inceleyin.')
    return {'text':text,'warnings':warnings,'ocr':{'engine':'paddleocr','ocr_version':'PP-OCRv5',
        'recognition_model':RECOGNITION_MODEL,'recognition_profile':profile,'detection_model':DETECTION_MODEL,
        'confidence':round(confidence,3),'rotation':rotation,'seconds':round(time.monotonic()-started,2),
        'coordinate_space':'ocr_processed_image',
        'image_size':{'width':int(processed.shape[1]),'height':int(processed.shape[0])} if isinstance(processed,np.ndarray) else None,
        'lines':lines,'words':words,'regions':retries,'layout_issues':issues,'redetected_bands':bands,'orientation_retry':orientation_retry,
        'box_cleanup':cleanup,
        'region_retry_enabled':retry_regions,'retried_regions':len(retries),
        'corrected_regions':sum(row['accepted'] for row in retries),'unresolved_regions':unresolved}}
