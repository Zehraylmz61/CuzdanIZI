"""Regressions transcribed from user screenshots; originals are not on disk."""
import numpy as np
import pytest

from src.ocr import rows_from_words
from src.ocr_layout import layout_issues
from src.ocr_recovery import recover_merged_rows
from src.ocr_regions import choose_retry,refine_regions
from src.receipt_parser import parse_receipt
from src.ocr_orientation import needs_orientation_retry,receipt_score
from tests.test_receipt_alignment import box

CHEETOS='''TEST MARKET
16.11.2026
8690624304718
MEDIUM CHEETOS BI %01 *35,00
8690624304701
MEDIUM CHEETOS FI %01 *35,00
8690624304701
MEDIUM CHEETOS FI %01 *35,00
8690624304701
MEDIUM CHEETOS FI %01 *35,00
8697471727493
NAMET 7/24 MACAR %01 *55,00
8697471727493
NAMET 7/24 MACAR %01 *55,00
8692971421155
ICIM YOGURT HOM.5 %01 *55,00
2703001
0,630 KG X 149,90
MNV MUZ ITHAL KG %01 *94,44'''

SNACK_STATIONERY='''TEST MARKET
16.11.2026
CİPS MISIR NACHO 135 G DORİTOS%01 *52,00
CİPS MISIR MUHABBET TUZLU 60 G%01 *35,00
STİCKER ETİKET GLOBOX %20 *55,00
ALIŞVERİŞ POŞETİ %20 *1,00
ALIŞVERİŞ POŞETİ %20 *1,00
STICK+ÇİFT TARAFLI SIVI YAPIST%20 *99,50
2 X 25,00 TL/ad
CİPS SÜT MISIR MİNİ SHOTS 3X14%01 *50,00
SALAM DANA DİLİMLİ MACAR 50 G %01 *46,50
SALAM DANA DİLİMLİ MACAR 50 G %01 *46,50
BUZLU ÇAY ŞEFTALİ 6X250 ML LİP%10 *129,50
4 X 23,50 TL/ad
GOFRET BİTT. ÇİKOLATALI 50 G K%01 *94,00
ARA TOPLAM *823,00
MAL/HİZMET TOPLAM TUTARI *779,82
TOPKDV *43,18
ÖDENECEK TUTAR *823,00'''


def test_local_row_angles_keep_nacho_muhabbet_and_sticker_prices_separate():
    words=[]
    names=['CİPS MISIR NACHO','CİPS MISIR MUHABBET','STİCKER ETİKET GLOBOX']
    for i,(name,price,slope) in enumerate(zip(names,['52,00','35,00','55,00'],[.02,.10,.16])):
        words.extend([box(name,20,100+i*42,w=370,slope=slope),box('*'+price,840,100+i*42,w=120,slope=slope)])
    lines=rows_from_words(words)
    assert [r['text'] for r in lines]==[f'{name} *{price}' for name,price in zip(names,['52,00','35,00','55,00'])]
    assert [i['amount_cents'] for i in parse_receipt('\n'.join(r['text'] for r in lines))['items']]==[5200,3500,5500]


def test_a_single_unmatched_image_price_cannot_fall_back_to_text_order():
    text='MARKET\nCİPS MISIR NACHO\n52,00\nCİPS MISIR MUHABBET 35,00'
    result=parse_receipt(text,layout_issues=[{'reason':'unmatched_price','text':'52,00'}])
    assert [i['amount_cents'] for i in result['items']]==[3500]
    assert parse_receipt(text)['items'][0]['amount_cents']==5200  # explicit text-only legacy input


def test_wide_retry_cannot_erase_cheetos_name_even_with_high_score():
    original={'text':'MEDIUM CHEETOS BI %01 *35,00','confidence':70}
    assert choose_retry(original,[{'text':'SBI 35,00','confidence':99}]*3) is None
    words=[box('MEDIUM CHEETOS FI',20,100,w=360,slope=0),
           {**box('%01',630,100,w=55,slope=0),'confidence':60},box('*35,00',840,100,w=120,slope=0)]
    refined,details=refine_regions(np.full((250,1000,3),255,dtype=np.uint8),words,
                                  lambda crops:[{'text':'FT *35,00','confidence':99}]*3)
    assert details[0]['accepted'] is False
    assert any('CHEETOS' in w['text'] for w in refined)


def test_final_unpaired_gofret_price_triggers_redetection_and_preserves_duplicates():
    words=[box('SALAM DANA',20,100,w=300,slope=0),box('*46,50',840,100,w=120,slope=0),
           box('SALAM DANA',20,142,w=300,slope=0),box('*46,50',840,142,w=120,slope=0),
           box('*94,00',840,184,w=120,slope=0),
           box('ARA TOPLAM',20,242,w=300,slope=0),box('*187,00',840,242,w=120,slope=0)]
    pixels=np.broadcast_to(np.arange(400)[:,None,None],(400,1000,3))
    def reader(crop):
        offset=int(crop[0,0,0])
        found=[dict(w) for w in words if offset<=w['y']<offset+len(crop)]
        found.append(box('GOFRET ÇİKOLATALI',20,184,w=350,slope=0))
        return [{**w,'y':w['y']-offset,'quad':[[x,y-offset] for x,y in w['quad']]} for w in found]
    recovered,details=recover_merged_rows(pixels,words,reader)
    assert any(r['accepted'] for r in details)
    text='\n'.join(r['text'] for r in rows_from_words(recovered))
    assert [i['amount_cents'] for i in parse_receipt(text)['items']]==[4650,4650,9400]


def test_screenshot_visible_rows_include_gofret_and_quantity_lines_are_not_products():
    result=parse_receipt(SNACK_STATIONERY)
    assert [i['amount_cents'] for i in result['items']]==[5200,3500,5500,100,100,9950,5000,4650,4650,12950,9400]
    # Screenshot crops do not expose every product on the original 823 TL receipt.
    assert result['item_total_cents']==61000
    assert result['document_total_cents']==82300
    assert result['warnings']


def test_repeated_cheetos_barcodes_and_reverse_tax_ocr_are_not_products():
    result=parse_receipt(CHEETOS)
    assert len(result['items'])==8
    assert [i['amount_cents'] for i in result['items'][:4]]==[3500]*4
    assert parse_receipt('MEDIUM CHEETOS FI L0% 35,00')['items'][0]['description']=='MEDIUM CHEETOS FI'


def test_readable_text_lines_on_upside_down_page_still_need_document_rotation_retry():
    reversed_words=[box('*35,00',20,100,w=120,slope=0),box('MEDIUM CHEETOS FI',600,100,w=350,slope=0),
                    box('*35,00',20,160,w=120,slope=0),box('MEDIUM CHEETOS FI',600,160,w=350,slope=0)]
    assert receipt_score(reversed_words)[0]==0
    assert needs_orientation_retry(reversed_words,180) is True
    upright=[box('MEDIUM CHEETOS FI',20,100,w=350,slope=0),box('*35,00',840,100,w=120,slope=0),
             box('MEDIUM CHEETOS FI',20,160,w=350,slope=0),box('*35,00',840,160,w=120,slope=0)]
    assert receipt_score(upright)[0]==2
    assert needs_orientation_retry(upright,180) is False


def test_short_tax_anchored_fuel_label_can_wrap_without_sequential_price_fallback():
    words=[box('LPG',364,2446,w=165,h=78,slope=0),box('%20',1411,2436,w=178,h=78,slope=0),
           box('*500,00',1200,2513,w=389,h=82,slope=0),
           box('KDV',326,2667,w=223,h=162,slope=0),box('*83,33',1190,2667,w=421,h=162,slope=0),
           box('TOP',342,2811,w=197,h=166,slope=0),box('*500,00',1191,2802,w=421,h=162,slope=0),
           box('NAKIT',342,3015,w=400,h=109,slope=0),box('*500,00',1200,3015,w=412,h=109,slope=0)]
    text='\n'.join(r['text'] for r in rows_from_words(words))
    result=parse_receipt(text,layout_issues=layout_issues(words))
    assert result['document_total_cents']==50000
    assert result['items']==[{'description':'LPG','amount_cents':50000}]


@pytest.mark.parametrize('line',['0,630 KG X *149,90','2 X *25,00 TL/ad','4 X ₺23,50'])
def test_star_or_currency_before_unit_price_does_not_create_extra_expense(line):
    result=parse_receipt(line+'\nMNV MUZ ITHAL KG %01 *94,44')
    assert result['items']==[{'description':'MNV MUZ ITHAL KG','amount_cents':9444}]
    assert result['excluded_lines'][0]['role']=='quantity'


def test_cached_real_ocr_cheetos_output_does_not_turn_unit_price_into_product():
    from pathlib import Path
    import json
    from src.config import ROOT
    path=ROOT/'reports/receipt-layout/cheetos_visible_rows.json'
    if not path.exists():pytest.skip('OCR integration artifact not available in unit image.')
    result=parse_receipt(json.loads(path.read_text(encoding='utf-8'))['text'])
    assert len(result['items'])==8
    assert [i['amount_cents'] for i in result['items']]==[3500]*4+[5500]*3+[9444]
