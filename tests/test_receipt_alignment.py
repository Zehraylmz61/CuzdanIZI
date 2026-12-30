"""Ekteki metin/düzenlerden regresyonlar; özgün fotoğraf OCR ölçümü değildir."""
import numpy as np
import pytest

from src.ocr import rows_from_words
from src.ocr_layout import group_text_rows,oversized_boxes
from src.ocr_recovery import recover_merged_rows
from src.receipts import parse_receipt
from src.receipt_roles import line_role

ACCESSORIES='''TAKI MAGAZASI
13.11.2026
PANDORA MODELLERİ %20 *140,00
NOMINATION %20 *130,00
ATL KÜPE %20 *50,00
MYBN KÜPE %20 *150,00
NOMINATION %20 *150,00
KDV *103,33
TOPLAM *620,00
Banka/Kredi Kartı *620,00'''

HYGIENE='''TEST MARKET
17.11.2026 12:25
BELGE NO :18673010261117122617
ETTN:5b654d7581b045bda65f89d61b4d08d1
TUVALET KAĞIDI 3 KAT 32Lİ NAT. %20 *290,00
CİPS MISIR BİFTEK SOĞAN 60 G %01 *35,00
ALIŞVERİŞ POŞETİ %20 *1,00
AĞDA BANDI 55Lİ EKO. PAKET %20 *64,00
HİJ. PED ULTRA EXT.PRO. GECE 1 %10 *79,50
ÇAY BARDAK POŞET 25Lİ EARL GRE %01 *85,00
ÇAY BARDAK POŞET 25Lİ EARL GRE %01 *85,00
HİJ. PED ULTRA EXT.PRO. GECE 1 %10 *79,50
ARA TOPLAM *719,00
MAL/HİZMET TOPLAM TUTARI *643,34
TOPKDV *75,66
ÖDENECEK TUTAR *719,00'''


def box(text,x,y,w=160,h=22,slope=.075):
    quad=[[x,y+slope*x],[x+w,y+slope*(x+w)],[x+w,y+h+slope*(x+w)],[x,y+h+slope*x]]
    return {'text':text,'confidence':98,'x':x,'y':int(min(p[1] for p in quad)),'w':w,
            'h':int(max(p[1] for p in quad)-min(p[1] for p in quad)),'quad':quad}


def test_slanted_price_column_preserves_five_products_and_their_own_amounts():
    names=['PANDORA MODELLERİ','NOMINATION','ATL KÜPE','MYBN KÜPE','NOMINATION']
    prices=['140,00','130,00','50,00','150,00','150,00']
    words=[]
    for i,(name,price) in enumerate(zip(names,prices)):
        words.extend([box(name,20,150+i*42,w=310),box('%20',630,150+i*42,w=55),box('*'+price,840,150+i*42,w=120)])
    lines=rows_from_words(words)
    assert [line['text'] for line in lines]==[f'{name} %20 *{price}' for name,price in zip(names,prices)]
    result=parse_receipt('TAKI MAGAZASI\n13.11.2026\n'+'\n'.join(r['text'] for r in lines)+'\nTOPLAM 620,00')
    assert [item['amount_cents'] for item in result['items']]==[14000,13000,5000,15000,15000]
    assert result['item_total_cents']==62000


def test_hygiene_invoice_keeps_repeated_products_and_excludes_net_subtotal():
    result=parse_receipt(HYGIENE)
    assert len(result['items'])==8
    assert [item['amount_cents'] for item in result['items']]==[29000,3500,100,6400,7950,8500,8500,7950]
    assert result['document_total_cents']==result['item_total_cents']==71900
    assert result['subtotal_cents']==64334
    assert any(row['role']=='subtotal' and 'MAL/HİZMET' in row['text'] for row in result['excluded_lines'])


def test_two_prices_in_a_corrupted_row_are_left_for_review_instead_of_using_last():
    result=parse_receipt('TAKI\n13.11.2026\nMYBN KÜPE *150,00 50,00\nTOPLAM 150,00')
    assert result['items']==[]
    assert result['unresolved_items'][0]['description']=='MYBN KÜPE'
    assert result['unresolved_items'][0]['amount_cents'] is None


def test_local_redetection_splits_a_tall_merged_name_without_losing_prices():
    words=[box('TUVALET KAĞIDI CİPS MISIR',20,160,w=480,h=65,slope=0),box('*290,00',840,160,w=120,slope=0),
           box('*35,00',840,202,w=120,slope=0),box('ALIŞVERİŞ POŞETİ',20,244,w=300,slope=0),
           box('*1,00',840,244,w=120,slope=0)]
    assert oversized_boxes(words)
    new=[box('TUVALET KAĞIDI',20,0,w=350,slope=0),box('*290,00',840,0,w=120,slope=0),
         box('CİPS MISIR',20,42,w=240,slope=0),box('*35,00',840,42,w=120,slope=0),
         box('ALIŞVERİŞ POŞETİ',20,84,w=300,slope=0),box('*1,00',840,84,w=120,slope=0)]
    def reader(crop):
        # Kurtarma bandı y=138'de başlar; model çıktıları banda göredir.
        return [{**w,'y':w['y']+22,'quad':[[x,y+22] for x,y in w['quad']]} for w in new]
    recovered,details=recover_merged_rows(np.ones((400,1000,3),dtype=np.uint8)*255,words,reader)
    lines=rows_from_words(recovered)
    assert details[0]['accepted'] is True
    assert any('CİPS MISIR *35,00'==line['text'] for line in lines)
    assert len(lines)==3


def test_same_price_on_different_rows_is_not_deduplicated_or_joined():
    words=[box('ÇAY BARDAK POŞET',20,100,w=300),box('*85,00',840,100,w=120),
           box('ÇAY BARDAK POŞET',20,142,w=300),box('*85,00',840,142,w=120)]
    assert len(group_text_rows(words))==2


@pytest.mark.parametrize('text',['MAL/HIZMET TOPLAM TUTARI 643,34','MAL HİZMET TOPLAMTUTARI *643,34','MAL/HIZMETTOPLAMTUTARI 643,34'])
def test_invoice_net_summary_remains_metadata_despite_ocr_missing_spaces(text):
    assert line_role(text)[0]=='subtotal'


def test_joined_payable_label_still_has_final_total_priority():
    assert line_role('ODENECEKTUTAR719,00')==('total',100)


def test_multiple_unmatched_price_rows_are_not_shifted_to_previous_name():
    text='TAKI\n13.11.2026\nPANDORA MODELLERİ\nNOMINATION\n*140,00\n*130,00\nTOPLAM 270,00'
    issues=[{'text':name,'reason':'unmatched_name'} for name in ['PANDORA MODELLERİ','NOMINATION']]
    issues.extend({'text':price,'reason':'unmatched_price'} for price in ['*140,00','*130,00'])
    result=parse_receipt(text,layout_issues=issues)
    assert result['items']==[]
    assert [i['description'] for i in result['unresolved_items']]==['PANDORA MODELLERİ','NOMINATION']
    assert all(i['amount_cents'] is None for i in result['unresolved_items'])
