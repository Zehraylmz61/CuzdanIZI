"""Regressions for read-but-unpaired names and two-line clothing price tables."""
import pytest

from src.ocr import rows_from_words
from src.ocr_layout import group_text_rows,layout_issues
from src.receipt_parser import parse_receipt
from src.receipt_roles import line_role
from tests.test_receipt_alignment import box

CLOTHING='''TEST GIYIM
02.01.2026 13:47
TSP KDV ADET FIYAT MIKTAR T
RWC 10,00 1 790,00 790,00 P
10001520 0402024100436 PANTOLON
RWC 10,00 1 490,00 490,00 P
10002550 0202712150604 GÖMLEK
RCK 20,00 1 5,00 5,00 P
10003513 K000001000004 L Kağıt Poşet
Ara Toplam 4,17
TVA 20,00% 0,83
Ara Toplam 1.163,64
TVA 10,00% 116,36
TOPLAM 3 1.285,00
AKBANK INST.ONLINE 1.285,00'''

MARKET_823='''TEST MARKET
23.11.2026 15:58
BELGE NO: 1234567890123456
ETTN: aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa
CİPS MISIR NACHO 135 G DORİTOS%01 *52,00
CİPS MISIR MUHABBET TUZLU 60 G%01 *35,00
STİCKER ETİKET GLOBOX %20 *55,00
ALIŞVERİŞ POŞETİ %20 *1,00
ALIŞVERİŞ POŞETİ %20 *1,00
STICK+ÇİFT TARAFLI SIVI YAPIST%20 *99,50
4 X 19,50 TL/ad
KEK KAKAOLU ÇİK.KAPL. 50 G BRO%01 *78,00
SALAM HİNDİ DİLİMLİ 70 G PINAR%01 *50,00
ÇAY BARDAK POŞET 25Lİ EARL GRE%01 *85,00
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


def test_combined_user_market_sections_contain_all_fourteen_items_and_balance():
    r=parse_receipt(MARKET_823)
    assert [i['amount_cents'] for i in r['items']]==[5200,3500,5500,100,100,9950,7800,5000,8500,5000,4650,4650,12950,9400]
    assert r['item_total_cents']==r['document_total_cents']==82300


def test_clothing_two_line_table_uses_total_column_and_next_description():
    r=parse_receipt(CLOTHING)
    assert r['item_layout']=='retail_two_line'
    assert [i['description'] for i in r['items']]==['PANTOLON','GÖMLEK','L Kağıt Poşet']
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]
    assert r['item_total_cents']==r['document_total_cents']==128500
    assert len(r['layout_links'])==3
    assert any(i['role']=='payment' for i in r['excluded_lines'])


def test_price_above_name_crop_keeps_three_items_without_header_or_sku():
    r=parse_receipt('790,00 P\nPANTOLON\n490,00 P\nGÖMLEK\n5,00 P\nL Kağıt Poşet')
    assert [i['description'] for i in r['items']]==['PANTOLON','GÖMLEK','L Kağıt Poşet']
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]


def test_reverse_table_does_not_shift_name_before_price():
    r=parse_receipt('PANTOLON\n790,00 P\nGÖMLEK\n490,00 P\nL Kağıt Poşet\n5,00 P')
    assert [i['description'] for i in r['items']]==['PANTOLON','GÖMLEK','L Kağıt Poşet']
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]


def test_one_line_product_names_with_retail_marker_remain_products():
    r=parse_receipt('PANTOLON 790,00 P\nGÖMLEK 490,00 P\nTOPLAM 1.280,00')
    assert [i['amount_cents'] for i in r['items']]==[79000,49000]


def test_unit_price_and_total_are_distinct_columns_when_quantity_exceeds_one():
    r=parse_receipt(CLOTHING.replace('RWC 10,00 1 790,00 790,00 P','RWC 10,00 2 395,00 790,00 P'))
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]


def test_single_digit_date_and_missing_merchant_do_not_use_product_as_store():
    r=parse_receipt('2.01.2026\n790,00 P\nPANTOLON\n490,00 P\nGÖMLEK')
    assert r['date']=='2026-01-02'
    assert r['merchant']=='Bilinmeyen işletme'


def test_detached_table_columns_exclude_tax_rates_and_duplicate_unit_prices():
    r=parse_receipt('TSP KDV ADET\nFIYAT MIKTAR T\nRWC 10,00 1\n790,00\n790,00 P\n10001520 0402024100436\nPANTOLON\nRWC 10,00 1\n490,00\n490,00 P\n10002550 0202712150604 GÖMLEK\nTOPLAM 1.280,00')
    assert [i['amount_cents'] for i in r['items']]==[79000,49000]
    assert r['document_total_cents']==r['item_total_cents']==128000


def test_missing_middle_description_does_not_take_next_product_name():
    r=parse_receipt('790,00 P\nPANTOLON\n490,00 P\n5,00 P\nL Kağıt Poşet')
    assert [i['description'] for i in r['items']]==['PANTOLON','L Kağıt Poşet']
    assert [i['amount_cents'] for i in r['items']]==[79000,500]


def test_fuzzy_total_requires_independent_tax_payment_and_item_sum_evidence():
    r=parse_receipt(CLOTHING.replace('TOPLAM 3','POAM 3'))
    assert r['document_total_cents']==128500
    assert [i['amount_cents'] for i in r['items']]==[79000,49000,500]
    assert line_role('AKBANK INST.ONLINE 1.285,00')[0]=='payment'
    assert line_role('TVA 10,00% 116,36')[0]=='tax'


def test_tax_control_codes_and_joined_bank_tender_are_not_products():
    assert line_role('RWC 10,00')[0]=='quantity'
    assert line_role('RCK 20,00')[0]=='quantity'
    assert line_role('AKBANKINST.ONLINE 1.285,00')[0]=='payment'


def test_incomplete_retail_table_keeps_total_as_summary_without_filling_missing_item():
    r=parse_receipt(CLOTHING.replace('10002550 0202712150604 GÖMLEK\n','').replace('TOPLAM 3','POAM 3'))
    assert [i['amount_cents'] for i in r['items']]==[79000,500]
    assert r['document_total_cents']==128500
    assert r['item_total_cents']==79500
    assert r['warnings']


def test_declared_grid_without_p_marker_preserves_total_column_and_not_unit_price():
    words=[box('TSP KDV ADET FIYAT MIKTAR T',20,20,w=900,slope=0),
           box('RWC',20,100,w=65,slope=0),box('10,00',180,100,w=90,slope=0),box('2',500,100,w=35,slope=0),
           box('395,00',650,100,w=120,slope=0),box('790,00',840,100,w=120,slope=0),
           box('10001520 0402024100436 PANTOLON',20,142,w=750,slope=0),
           box('TOPLAM 790,00',20,210,w=900,slope=0)]
    text='\n'.join(r['text'] for r in rows_from_words(words))
    r=parse_receipt(text,layout_issues=layout_issues(words))
    assert r['items']==[{'description':'PANTOLON','amount_cents':79000}]


def test_folded_receipt_keeps_read_names_when_extrapolated_slope_is_wrong():
    words=[]
    for y,name,price in [(100,'CİPS MISIR NACHO 135 G DORİTOS','52,00'),
                         (155,'CİPS MISIR MUHABBET TUZLU 60 G','35,00')]:
        # Name boxes tilt, but the folded right price strip has a flatter plane.
        words.extend([box(name,20,y,w=420,slope=.12),box('*'+price,840,y+28,w=120,slope=0)])
    rows=group_text_rows(words)
    assert len(rows)==2
    assert all(r['price_alignment']=='horizontal' for r in rows)
    text='\n'.join(r['text'] for r in rows_from_words(words))
    r=parse_receipt(text,layout_issues=layout_issues(words))
    assert [i['amount_cents'] for i in r['items']]==[5200,3500]
    assert r['items'][0]['description'].startswith('CİPS MISIR NACHO')


def test_conflicting_equally_supported_planes_leave_prices_unassigned():
    # One label and two candidate prices; each plane favors a different price.
    words=[box('UNKNOWN PRODUCT',20,100,w=420,slope=.12),
           box('*52,00',840,208,w=120,slope=0),box('*35,00',840,128,w=120,slope=0)]
    rows=group_text_rows(words)
    assert not any('UNKNOWN PRODUCT' in r['text'] and ('52,00' in r['text'] or '35,00' in r['text']) for r in rows)
