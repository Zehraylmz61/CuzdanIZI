"""Ekteki fiş metinlerinden üretilen eğik test görüntülerini gerçek OCR'den geçirir.

Bu görüntüler sentetik regresyonlardır; orijinal kullanıcı fotoğrafları değildir.
"""
import io
import json
import re
import argparse

import httpx
from PIL import Image,ImageDraw,ImageFont

from src.config import REPORTS
from tests.test_receipt_alignment import ACCESSORIES,HYGIENE
from tests.test_receipt_snacks import CHEETOS,SNACK_STATIONERY
from tests.test_receipt_unit_rows import BIM_RECEIPT
from tests.test_receipt_retail_layout import CLOTHING,MARKET_823


def render(text):
    lines=text.splitlines();image=Image.new('RGB',(1400,max(1000,len(lines)*62+100)),'white')
    draw=ImageDraw.Draw(image);font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',31)
    for index,line in enumerate(lines):
        y=40+index*62
        match=re.search(r'\*?(\d+[,.]\d{2})\s*$',line)
        if match:
            label=line[:match.start()].strip();tax=re.search(r'%\d{1,2}\s*$',label)
            if tax:draw.text((970,y),tax.group(),fill='black',font=font);label=label[:tax.start()].strip()
            draw.text((35,y),label,fill='black',font=font)
            draw.text((1150,y),'*'+match[1],fill='black',font=font)
        else:draw.text((35,y),line,fill='black',font=font)
    return image.rotate(-5,expand=True,fillcolor='white',resample=Image.Resampling.BICUBIC)


def render_nacho_crop():
    """Wide, upward-slanting product crop; no header or total to aid OCR."""
    image=Image.new('RGB',(1800,260),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',42)
    for y,name,price in [(50,'CİPS MISIR NACHO 135 G DORİTOS%01','52,00'),
                         (145,'CİPS MISIR MUHABBET TUZLU 60 G%01','35,00')]:
        draw.text((25,y),name,fill='black',font=font)
        draw.text((1580,y+4),'*'+price,fill='black',font=font)
    image=image.rotate(4,expand=True,fillcolor='white',resample=Image.Resampling.BICUBIC)
    return image.crop((10,15,image.width-10,image.height-15))


def render_clothing_table(crop=False):
    image=Image.new('RGB',(1800,1300),'white');draw=ImageDraw.Draw(image)
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf',34)
    def text(x,y,value):draw.text((x,y),value,fill='black',font=font)
    text(50,30,'TEST GIYIM');text(50,85,'2.01.2026 13:47')
    for x,value in [(50,'TSP'),(200,'KDV'),(500,'ADET'),(850,'FIYAT'),(1330,'MIKTAR'),(1680,'T')]:text(x,180,value)
    for y,code,rate,amount,sku,name in [(270,'RWC','10,00','790,00','10001520 0402024100436','PANTOLON'),
                                     (420,'RWC','10,00','490,00','10002550 0202712150604','GÖMLEK'),
                                     (570,'RCK','20,00','5,00','10003513 K000001000004','L Kağıt Poşet')]:
        for x,value in [(50,code),(200,rate),(500,'1'),(850,amount),(1330,amount+' P')]:text(x,y,value)
        text(50,y+65,sku);text(1230,y+65,name)
    for y,label,amount in [(760,'Ara Toplam','4,17'),(815,'TVA 20,00%','0,83'),
                           (900,'Ara Toplam','1.163,64'),(955,'TVA 10,00%','116,36'),
                           (1060,'TOPLAM 3','1.285,00'),(1130,'AKBANK INST.ONLINE','1.285,00')]:
        text(50,y,label);text(1330,y,amount)
    if crop:image=image.crop((1170,250,1750,720))
    return image.rotate(-3,expand=True,fillcolor='white',resample=Image.Resampling.BICUBIC)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--case',action='append',default=[])
    args=parser.parse_args()
    folder=REPORTS/'receipt-layout';folder.mkdir(exist_ok=True)
    cases=[('accessories',ACCESSORIES,[14000,13000,5000,15000,15000],['Aksesuar']*5),
           ('hygiene',HYGIENE,[29000,3500,100,6400,7950,8500,8500,7950],
            ['Ev ve temizlik','Gıda','Diğer','Sağlık','Sağlık','Gıda','Gıda','Sağlık']),
           ('cheetos_visible_rows',CHEETOS,[3500]*4+[5500]*3+[9444],['Gıda']*8),
           ('snack_stationery_visible_rows',SNACK_STATIONERY,[5200,3500,5500,100,100,9950,5000,4650,4650,12950,9400],
            ['Gıda','Gıda','Kırtasiye','Diğer','Diğer','Kırtasiye']+['Gıda']*5),
           ('mentos','TEST MARKET\n16.11.2026\nMENTOS CLEAN DISP *50,00\nMENTOS CLEAN DISP *50,00\nTOPLAM 100,00',[5000,5000],['Gıda']*2),
           ('bim_ad_unit_rows',BIM_RECEIPT,[3150,1488,2950,2850,5900,10700,200],
            ['Ev ve temizlik','Gıda','Gıda','Gıda','Ev ve temizlik','Gıda','Diğer']),
           ('slanted_nacho_crop','',[5200,3500],['Gıda','Gıda']),
           ('clothing_two_line_table',CLOTHING,[79000,49000,500],['Giyim','Giyim','Diğer']),
           ('clothing_price_above_crop','',[79000,49000,500],['Giyim','Giyim','Diğer']),
           ('market_full_823',MARKET_823,[5200,3500,5500,100,100,9950,7800,5000,8500,5000,4650,4650,12950,9400],
            ['Gıda','Gıda','Kırtasiye','Diğer','Diğer','Kırtasiye']+['Gıda']*8)]
    if args.case:cases=[case for case in cases if case[0] in args.case]
    if not cases:raise ValueError('Bilinmeyen test örneği.')
    results=[]
    with httpx.Client(base_url='http://app:8000',timeout=300) as client:
        for name,text,amounts,categories in cases:
            image=render_nacho_crop() if name=='slanted_nacho_crop' else render_clothing_table(name=='clothing_price_above_crop') if name.startswith('clothing_') else render(text)
            buffer=io.BytesIO();image.save(buffer,format='PNG')
            (folder/(name+'.png')).write_bytes(buffer.getvalue())
            response=client.post('/api/receipts/preview',params={'ocr_engine':'paddleocr'},files={'file':(name+'.png',buffer.getvalue(),'image/png')})
            response.raise_for_status();preview=response.json()
            (folder/(name+'.json')).write_text(json.dumps(preview,ensure_ascii=False,indent=2),encoding='utf-8')
            actual_amounts=[r['amount_cents'] for r in preview['items']];actual_categories=[r['category'] for r in preview['items']]
            result={'case':name,'source':'synthetic_render_from_user_transcription','rotation_degrees':-4 if name=='slanted_nacho_crop' else 3 if name.startswith('clothing_') else 5,
                    'expected_amounts':amounts,'actual_amounts':actual_amounts,'expected_categories':categories,'actual_categories':actual_categories,
                    'total_cents':preview['document_total_cents'],'passed':actual_amounts==amounts and actual_categories==categories and preview['item_total_cents']==sum(amounts)}
            results.append(result);print(json.dumps(result,ensure_ascii=False),flush=True)
    (folder/'results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2),encoding='utf-8')
    if not all(r['passed'] for r in results):raise ValueError('Fiş düzeni regresyon kontrolü başarısız; kaydedilmiş OCR kutularını inceleyin.')


if __name__=='__main__':main()
