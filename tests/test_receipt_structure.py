"""Kullanıcının gösterdiği iki fişin metinlerinden regresyon örnekleri.

Bu örnekler ayrıştırma/sınıflandırmayı sınar; özgün görsellerin OCR ölçümü değildir.
"""
import pytest

from src.receipts import parse_receipt
from src.receipt_roles import line_role


MARKET = '''TEST MARKET
24.11.2026
ERIK CAN “01 423,30
EKICI KASAR PEYNIR 6 “01 203,00
SENPILIC BAGET KG 19 “01 128,76
FIDE TON KLASIK 3x80 401 90,00
TRENDYOL ÖDEME “ 501,31'''

RESTAURANT = '''TEST RESTORAN
ÜSKÜDAR ŞUBE
Tel: 474 77 78
29.07.2011 14:30 Masa No: 9
Ürünler Adet Tutar
NEW MEXICO OZEL 1 ADET 14,00
PAPAYA-TAVUK 1 ADET 9,00
PAPAYA-BIFTEK 1 ADET 14,00
BURITTOS-TAVUK 1 ADET 9,00
HARDTACO-TAVUK 1 ADET 10,00
Adisyon Toplam 56,00
İndirim 5,60
Net Toplam 50,40
Ödenecek Toplam: 50,40 TL
Teşekkür Ederiz'''


def test_market_payment_is_neither_product_nor_total():
    result = parse_receipt(MARKET)
    assert [i['description'] for i in result['items']] == [
        'ERIK CAN', 'EKICI KASAR PEYNIR 6', 'SENPILIC BAGET KG 19', 'FIDE TON KLASIK 3x80']
    assert result['item_total_cents'] == 84506
    assert result['document_total_cents'] is None
    assert any(r['role'] == 'payment' and r['amount_cents'] == 50131 for r in result['excluded_lines'])


def test_adisyon_totals_and_discount_are_not_items():
    result = parse_receipt(RESTAURANT)
    assert len(result['items']) == 5
    assert result['document_type'] == 'restaurant'
    assert result['subtotal_cents'] == 5600
    assert result['discount_cents'] == 560
    assert result['document_total_cents'] == result['item_total_cents'] == 5040
    assert result['discount_allocated'] is True
    assert [i['amount_cents'] for i in result['items']] == [1260, 810, 1260, 810, 900]
    assert all('ADET' not in i['description'] for i in result['items'])


@pytest.mark.parametrize('payment', ['TRENDYOL ÖDEME', 'iyzico ödeme', 'Kredi Kartı', 'NAKİT', 'SODEXO', 'MULTINET TAHSİLAT', 'Para Üstü'])
def test_payment_providers_are_excluded_before_and_after_products(payment):
    result = parse_receipt(f'MARKET\n24.11.2026\n{payment} 20,00\nSÜT 20,00\nTOPLAM 20,00\n{payment} 20,00')
    assert result['items'] == [{'description': 'SÜT', 'amount_cents': 2000}]
    assert result['document_total_cents'] == 2000


@pytest.mark.parametrize('description', ['TELEFON FATURASI', 'TARİH DERS KİTABI', 'KARTON BARDAK', 'KART OYUNU'])
def test_regular_products_are_not_metadata(description):
    assert line_role(description)[0] == 'product'


def test_discount_cents_are_conserved_and_inconsistent_discount_is_not_applied():
    result = parse_receipt('RESTORAN\n24.11.2026\nPIZZA 1,00\nAYRAN 1,00\nSU 1,00\nAdisyon Toplam 3,00\nİndirim 0,01\nNet Toplam 2,99')
    assert [i['amount_cents'] for i in result['items']] == [99, 100, 100]
    assert sum(i['discount_cents'] for i in result['items']) == 1
    result = parse_receipt('RESTORAN\n24.11.2026\nPIZZA 30,00\nAdisyon Toplam 30,00\nİndirim 5,00\nNet Toplam 20,00')
    assert result['discount_allocated'] is False
    assert result['items'][0]['amount_cents'] == 3000


def test_subtotal_before_products_does_not_end_receipt():
    result = parse_receipt('MARKET\n24.11.2026\nARA TOPLAM 25,00\nSÜT 25,00\nGENEL TOPLAM 25,00')
    assert len(result['items']) == 1


def test_kg_ocr_confusion_does_not_turn_unit_price_into_an_extra_product():
    parsed=parse_receipt('MARKET\n24.11.2026\n1,180 k9 X 69,90\nMUZ 82,48\nTOPLAM 82,48')
    assert parsed['items']==[{'description':'MUZ','amount_cents':8248}]


def test_top_abbreviation_requires_items_tax_and_payment_corroboration():
    parsed=parse_receipt('AKARYAKIT\n24.11.2026\nLPG 500,00\nKDV 83,33\nTOP 500,00\nNAKIT 500,00')
    assert parsed['document_total_cents']==50000
    assert parsed['items']==[{'description':'LPG','amount_cents':50000}]
    assert any(r['role']=='total' and r['text']=='TOP 500,00' for r in parsed['excluded_lines'])
    unconfirmed=parse_receipt('MARKET\n24.11.2026\nSUT 50,00\nTOP 50,00\nNAKIT 100,00')
    assert unconfirmed['document_total_cents'] is None
    assert len(unconfirmed['items'])==2


def test_real_ball_product_is_preserved():
    parsed=parse_receipt('MAGAZA\n24.11.2026\nTOP 50,00\nKDV 8,33\nNAKIT 50,00')
    assert parsed['items']==[{'description':'TOP','amount_cents':5000}]
    assert parsed['document_total_cents'] is None
