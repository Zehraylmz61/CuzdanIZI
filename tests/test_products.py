import pytest

from src.products import product_match
from src.receipts import parse_receipt


@pytest.mark.parametrize("description,category",[
    ("TAVUK","Gıda"),("BANVIT TAVUK GOGUS KG","Gıda"),("ERPILIC PILIC BUT 900GR","Gıda"),
    ("LEZITA BAGET TAVUK 1KG","Gıda"),("DANA KIYMA 500 GR","Gıda"),("SUTAS KASAR 400G","Gıda"),
    ("TORKU BEYAZ PEYNIR","Gıda"),("ICIM YOGURT 1500GR","Gıda"),("DIMES SEFTALI NEKTAR 1LT","Gıda"),
    ("TAT DOMATES SALCA","Gıda"),("MUZ ITHAL KG","Gıda"),("YUMURTA 30LU","Gıda"),
    ("CIF KREM 750ML","Ev ve temizlik"),("CAMSIL 500ML","Ev ve temizlik"),
    ("CAMASIR SUYU 2LT","Ev ve temizlik"),("FAIRY LIMON BULASIK DETERJANI","Ev ve temizlik"),
    ("LIMON KOKULU SIVI SABUN","Ev ve temizlik"),("TAVUK DESENLI PECETE","Ev ve temizlik"),
    ("TAVUK DONER MENU","Restoran"),("KAFEDE KAHVE","Restoran"),("IC CAMASIRI","Giyim"),
    ("ISLAK MENDIL 3LU","Ev ve temizlik"),("ISTANBULKART YUKLEME","Ulaşım"),
    ("ECZANE RECETE","Sağlık"),("KURSUN KALEM","Kırtasiye"),("KISLIK MONT","Giyim"),
    ("NETFLIX ABONELIK","Eğlence"),("ELEKTRIK FATURASI","Fatura"),
    ("POŞET", "Diğer"), ("KAGIT POSET 1 ADET", "Diğer"), ("BEZ CANTA", "Diğer"),
    ("MARKET BASKILI POSET", "Diğer"), ("KARTON POSET", "Diğer"),
    ("COP POSETI", "Ev ve temizlik"), ("BUZDOLABI POSETI", "Ev ve temizlik"),
    ("OKUL CANTASI", "Kırtasiye"),
])
def test_receipt_product_regressions(description,category):
    assert product_match(description)["category"] == category


def test_unknown_does_not_use_similar_short_word():
    assert product_match("QZX 984375") is None
    assert product_match("BANKA POS") is None


def test_separated_name_and_price_and_total():
    result=parse_receipt('MARKET\n24.11.2026\nTAVUK GOGUS\n*109,90\nCIF KREM\n29,90\nTOPLAM\n139,80')
    assert result['document_total_cents']==13980
    assert [r['amount_cents'] for r in result['items']]==[10990,2990]


def test_spatial_rows_join_price_column():
    from src.ocr import rows_from_words
    words=[{'text':'TAVUK','confidence':90,'x':10,'y':10,'w':60,'h':20},
           {'text':'109,90','confidence':90,'x':400,'y':11,'w':70,'h':20},
           {'text':'CIF','confidence':90,'x':10,'y':50,'w':30,'h':20},
           {'text':'29,90','confidence':90,'x':400,'y':50,'w':60,'h':20}]
    assert [r['text'] for r in rows_from_words(words)]==['TAVUK 109,90','CIF 29,90']


def test_payment_copy_tax_and_points_are_not_items():
    parsed=parse_receipt('MARKET\n24.11.2026\nTAVUK 109,90\n> TOPKDV 1,09\nTOPLAM 109,90\n““BANKA/KREDİ KARTI 109,90\nPUAN:0,00\nKDVLI TOPLAM 109,90')
    assert parsed['items']==[{'description':'TAVUK','amount_cents':10990}]


def test_ocr_price_tail_and_duplicate_comma():
    from src.ocr import rows_from_words
    words=[{'text':'GAZOZ','confidence':91,'x':10,'y':10,'w':60,'h':20},
           {'text':'*6,50','confidence':90,'x':400,'y':10,'w':70,'h':20},
           {'text':'aas','confidence':30,'x':500,'y':10,'w':20,'h':20}]
    assert rows_from_words(words)[0]['text']=='GAZOZ *6,50'
    assert parse_receipt('MARKET\nETI CIKOLATA *4,,40\nTOPKDW 0,20\nTOPLAM 4,40')['items']==[{'description':'ETI CIKOLATA','amount_cents':440}]
    assert product_match('OLCA DOMATES SALCASI')['category']=='Gıda'


@pytest.mark.parametrize('rotation',[90,180])
def test_rotated_turkish_receipt_ocr(rotation):
    import io
    from PIL import Image, ImageDraw, ImageFont
    from src.receipts import extract_document
    image=Image.new('RGB',(950,1000),'white')
    font=ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf',32)
    ImageDraw.Draw(image).multiline_text((60,70),'TEST MARKET\n24.11.2026\nTAVUK GOGUS 109,90\nCIF KREM 29,90\nTOPLAM 139,80\nKREDI KARTI 139,80',font=font,fill='black',spacing=26)
    image=image.rotate(rotation,expand=True)
    buffer=io.BytesIO(); image.save(buffer,format='PNG')
    result=extract_document(buffer.getvalue(),'rotated.png')
    parsed=parse_receipt(result['text'])
    assert parsed['date']=='2026-11-24'
    assert parsed['document_total_cents']==13980
    assert len(parsed['items'])==2
