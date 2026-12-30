"""Regressions from the 26 November screenshots; not original-image OCR scores."""
import pytest

from src.products import product_match,receipt_alias_match
from src.receipt_parser import parse_receipt
from src.receipt_roles import line_role


@pytest.mark.parametrize('label',[
    'Üdenecek KDV Dahil Tutar','Ödenecek KDV Dahil Tutar','Udenecek KDV Dahil Tutar',
    '0denecek KDV Dahil Tutar','ÜDENECEKKDVDahilTutar','KDV Dahil Tutar',
])
def test_payable_vat_summary_is_total_even_with_initial_letter_ocr_confusion(label):
    assert line_role(label+' *612,00')[0]=='total'
    parsed=parse_receipt('TEST MARKET\n06.11.2026\nYOĞURT MEYVELİ 125 G *59,00\n'+label+' *612,00\nBanka Kredi Kartı (1) *612,00')
    assert parsed['items']==[{'description':'YOĞURT MEYVELİ 125 G','amount_cents':5900}]
    assert parsed['document_total_cents']==61200
    assert parsed['item_total_cents']==5900


@pytest.mark.parametrize('line',[
    'HATALI ÖZET KDV Dahil Tutar *612,00',
    'KDV MATRAH KDV TUTAR KDV DAHİL *612,00',
    'TOPLAM KDV 6,06','KDV ORANI %1',
    'HATALI ÖZET KDVLI TUTAR 612,00','HATALI ÖZET KDVSIZ TUTAR 605,94',
])
def test_embedded_standalone_vat_token_is_fiscal_information(line):
    assert line_role(line)[0]=='tax'
    parsed=parse_receipt('TEST MARKET\nSÜT 20,00\n'+line)
    assert parsed['items']==[{'description':'SÜT','amount_cents':2000}]


@pytest.mark.parametrize('description',[
    'SUPANGLE 200G','SUPANGLE200G','BİSKÜV114G ETİBURÇAK *1. *3',
    'ÇİKOLATABTNBADEM 80G','ÇİKOLATABTNBADEM80G','KEKSÜTDİLİMİ28GKİNDR',
    'PASTA ÇİKOLATALI 200 G','MEYVELİ PASTA','BİSKÜVİ 114 G',
    'GOFRET50G ETI KARAM','GOFRET 50 G','ÇİKOLATA 80 G',
])
def test_dessert_and_joined_receipt_abbreviations_are_food(description):
    match=receipt_alias_match(description) or product_match(description)
    assert match is not None and match['category']=='Gıda'


@pytest.mark.parametrize('description',['KEKİK DESENLİ QZX','BISKUVMODEL QZX','SUPANGLEMODEL QZX','ÇİKOLATABTNBADEMX QZX'])
def test_short_food_aliases_do_not_match_arbitrary_letter_continuations(description):
    assert receipt_alias_match(description) is None


def test_tax_in_a_longer_product_word_is_not_a_vat_token():
    assert line_role('QZXKDVABC 10,00')[0]=='product'


def test_role_detection_still_preserves_declared_retail_table_header():
    assert line_role('TSP KDV ADET FIYAT MIKTAR T')[0]=='header'
