"""Cases transcribed from the latest screenshots, including missing Nacho labels."""
import numpy as np
import pytest

from src.ocr import rows_from_words
from src.ocr_layout import layout_issues
from src.ocr_recovery import recover_merged_rows
from src.receipt_parser import parse_receipt
from src.receipt_roles import line_role
from src.products import receipt_alias_match
from tests.test_receipt_alignment import box

BIM_RECEIPT='''BIM TEST
17.11.2026
TCKN/UKN:11111111111-NIHAI TUKETICI
KAĞIT MENDİ 10 LU %20 *31,50
0.425 kg X 35.00
PATATES %1. *14,88
GOFRET 50G ETİ KARAM %1. *29,50
BONCÜKMAKARNA500GFLZ %1. *28,50
ISLAK HAVLU 60 LT %20 *59,00
KÖZLENMİŞ BİBER 680G %1. *107,00
2 ad X 1.00
ALIŞVERİŞ POŞETİ BİM %20 *2,00
TOPLAM KDV *17,20
Ödenecek KDV Dahil Tutar *272,38
Banka Kredi Kartı *272,38'''


@pytest.mark.parametrize('text',['2 ad X 1.00','2 AD X *1,00','2adX1.00','2 ad × 1,00','2 adet x 1,00','2 ad X','2 AD','0.425 kg X 35.00','2 ad 1,00','2ad1.00'])
def test_quantity_abbreviations_are_structural_rows_even_before_price_arrives(text):
    assert line_role(text)[0]=='quantity'


def test_bim_seven_products_balance_without_adding_unit_prices():
    r=parse_receipt(BIM_RECEIPT)
    assert [i['amount_cents'] for i in r['items']]==[3150,1488,2950,2850,5900,10700,200]
    assert r['item_total_cents']==r['document_total_cents']==27238
    assert len([i for i in r['excluded_lines'] if i['role']=='quantity'])==2
    assert any(i['role']=='header' and 'TCKN' in i['text'] for i in r['excluded_lines'])


def test_ad_unit_price_continues_on_next_ocr_line():
    r=parse_receipt('BIM\n2 ad X\n1,00\nALIŞVERİŞ POŞETİ BİM 2,00\nTOPLAM 2,00')
    assert r['items']==[{'description':'ALIŞVERİŞ POŞETİ BİM','amount_cents':200}]


def test_quantity_boxes_get_their_own_unit_price_without_stealing_bag_total():
    words=[box('2 ad X',20,100,w=200,slope=0),box('1,00',840,100,w=120,slope=0),
           box('ALIŞVERİŞ POŞETİ BİM',20,142,w=400,slope=0),box('*2,00',840,142,w=120,slope=0)]
    text='\n'.join(r['text'] for r in rows_from_words(words))
    r=parse_receipt(text,layout_issues=layout_issues(words))
    assert [i['amount_cents'] for i in r['items']]==[200]


def test_missing_nacho_label_cannot_steal_next_products_price():
    # Both prices are close enough to Muhabbet to pass the old distance gate;
    # Muhabbet must select its nearer 35 TL before 52 TL can claim the label.
    words=[box('*52,00',840,109,w=120,slope=0),box('CİPS MISIR MUHABBET',20,119,w=370,slope=0),
           box('*35,00',840,121,w=120,slope=0)]
    text='\n'.join(r['text'] for r in rows_from_words(words))
    parsed=parse_receipt(text,layout_issues=layout_issues(words))
    assert parsed['items']==[{'description':'CİPS MISIR MUHABBET','amount_cents':3500}]
    assert any(i['reason']=='unmatched_price' for i in layout_issues(words))


def test_nacho_recovery_gets_context_above_the_first_visible_product():
    # Nacho's name is entirely missing; two misaligned prices and several
    # lower-priority tall boxes must not prevent the first band from being read.
    words=[box('*52,00',840,100,w=120,slope=0),box('CİPS MISIR MUHABBET',20,142,w=370,slope=0),
           box('*35,00',840,142,w=120,slope=0)]
    words.extend(box('LOW PRIORITY PRODUCT',20,250+i*70,w=500,h=45,slope=0) for i in range(5))
    pixels=np.broadcast_to(np.arange(800)[:,None,None],(800,1000,3))
    calls=[]
    def reader(crop):
        offset=int(crop[0,0,0]);calls.append(offset)
        assert offset<100
        restored=[box('CİPS MISIR NACHO',20,100,w=370,slope=0)]+[w for w in words if w['y']<200]
        return [{**w,'y':w['y']-offset,'quad':[[x,y-offset] for x,y in w['quad']]} for w in restored]
    recovered,details=recover_merged_rows(pixels,words,reader,limit=1)
    assert calls and details[0]['accepted']
    parsed=parse_receipt('\n'.join(r['text'] for r in rows_from_words(recovered)),layout_issues=layout_issues(recovered))
    assert [i['amount_cents'] for i in parsed['items']]==[5200,3500]


def test_entirely_missing_first_nacho_line_is_inside_total_mismatch_retry_band():
    words=[box('CİPS MISIR MUHABBET',20,142,w=370,slope=0),box('*35,00',840,142,w=120,slope=0),
           box('TOPLAM',20,220,w=240,slope=0),box('*87,00',840,220,w=120,slope=0)]
    pixels=np.broadcast_to(np.arange(400)[:,None,None],(400,1000,3))
    def reader(crop):
        offset=int(crop[0,0,0]);assert offset<100
        restored=[box('CİPS MISIR NACHO',20,100,w=370,slope=0),box('*52,00',840,100,w=120,slope=0)]+words
        return [{**w,'y':w['y']-offset,'quad':[[x,y-offset] for x,y in w['quad']]} for w in restored if offset<=w['y']<offset+len(crop)]
    recovered,details=recover_merged_rows(pixels,words,reader,limit=1)
    assert details[0]['accepted']
    parsed=parse_receipt('\n'.join(r['text'] for r in rows_from_words(recovered)),layout_issues=layout_issues(recovered))
    assert [i['amount_cents'] for i in parsed['items']]==[5200,3500]
    assert parsed['item_total_cents']==parsed['document_total_cents']==8700


@pytest.mark.parametrize('description,category',[
    ('KAĞIT MENDİ 10 LU','Ev ve temizlik'),('KAGITMENDIL10LU','Ev ve temizlik'),
    ('BONCUKMAKARNA500GFLZ','Gıda'),('BONCÜKMAKARNA500GFLZ','Gıda'),('BONCUK MAKARNA 500 G','Gıda')])
def test_explicit_receipt_abbreviations_allow_attached_measurements(description,category):
    assert receipt_alias_match(description)['category']==category


def test_quantity_suffix_rule_does_not_match_arbitrary_longer_product_words():
    assert receipt_alias_match('BONCUKMAKARNATEMIZLEYICI') is None
