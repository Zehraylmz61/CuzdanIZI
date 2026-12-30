"""Run actual Paddle recognition on a synthetic price with a clipped OCR box.

This isolates lost-leading-digit recovery; it is not a test of the user's photo.
Run in the OCR image, which contains the Paddle recognition dependencies.
"""
import json
from pathlib import Path

import numpy as np
from PIL import Image,ImageDraw,ImageFont

from ocr_service.main import read_crops
from src.ocr_regions import refine_regions
from src.ocr_layout import group_text_rows
from src.receipt_parser import parse_receipt


def main():
    image=Image.new('RGB',(1000,350),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.load_default(size=44)
    draw.text((30,40),'YOGURT MEYVELI 125 G',font=font,fill='black')
    draw.text((740,40),'59,00',font=font,fill='black')
    draw.text((30,200),'Odenecek KDV Dahil Tutar 59,00',font=font,fill='black')
    full=draw.textbbox((740,40),'59,00',font=font)
    left=740+draw.textlength('5',font=font)
    words=[{'text':'YOGURT MEYVELI 125 G','confidence':99,'x':30,'y':full[1],'w':600,'h':full[3]-full[1]},
           {'text':'9,00','confidence':99,'x':int(left),'y':full[1],'w':full[2]-int(left),'h':full[3]-full[1]},
           {'text':'Odenecek KDV Dahil Tutar 59,00','confidence':99,'x':30,'y':200,'w':880,'h':44}]
    refined,details=refine_regions(np.asarray(image)[:,:,::-1].copy(),words,lambda crops:read_crops('adapted',crops))
    parsed=parse_receipt('\n'.join(r['text'] for r in group_text_rows(refined)))
    report={'source':'synthetic_price_pixels_with_intentionally_truncated_detection_box',
            'user_original_image_tested':False,'before_amount_cents':900,'expected_amount_cents':5900,
            'after_amount_cents':parsed['items'][0]['amount_cents'] if parsed['items'] else None,
            'regions':details}
    report['passed']=report['after_amount_cents']==5900
    directory=Path('/app/reports/receipt-layout');directory.mkdir(parents=True,exist_ok=True)
    image.save(directory/'clipped_price_59.png')
    (directory/'clipped_price_59.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=True))
    if not report['passed']:raise SystemExit('Visual price recovery did not reach acceptance thresholds')


if __name__=='__main__':main()
