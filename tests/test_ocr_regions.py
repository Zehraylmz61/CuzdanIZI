import numpy as np

from src.ocr_regions import choose_retry,crop_variants,refine_regions,suspect_rows


def word(text,x=10,y=20,confidence=70,w=120,h=24):
    return dict(text=text,x=x,y=y,confidence=confidence,w=w,h=h)


def test_conflicting_date_and_missing_total_trigger_even_when_confident():
    words=[word('TARIH 15.03.2029',confidence=99),word('15.03.2024',y=100,confidence=99),word('TOP 25,00',y=200,confidence=99)]
    rows=suspect_rows(words)
    assert [r['retry_reason'] for r in rows].count('conflicting_dates')==2
    assert any(r['retry_reason']=='missing_total' for r in rows)


def test_amount_change_requires_consensus_and_confidence():
    original=word('SUT 70,00')
    assert choose_retry(original,[{'text':'SUT 10,00','confidence':99}]) is None
    assert choose_retry(original,[{'text':'SUT 10,00','confidence':89}]*2) is None
    assert choose_retry(original,[{'text':'SUT 10,00','confidence':96}]*2)['text']=='SUT 10,00'


def test_refinement_replaces_one_row_without_duplicating_price_or_other_products():
    words=[word('SOT',w=40),word('35,50',x=100,confidence=90,w=45),word('CIF 29,90',y=150,confidence=99)]
    def reader(crops):
        assert len(crops)==3
        assert all(image.shape[0]<130 for image in crops)
        return [{'text':'SUT 35,50','confidence':97}]*3
    refined,details=refine_regions(np.ones((240,300,3),dtype=np.uint8)*255,words,reader)
    assert [w['text'] for w in refined]==['SUT 35,50','CIF 29,90']
    assert details[0]['accepted'] is True


def test_unresolved_row_is_preserved_and_limit_bounds_work():
    words=[word(f'QZX {i}',y=i*40) for i in range(10)]
    refined,details=refine_regions(np.ones((600,300,3),dtype=np.uint8)*255,words,lambda crops:[],limit=2)
    assert refined==words
    assert len(details)==2 and not any(d['accepted'] for d in details)


def test_good_clear_product_is_not_reprocessed():
    assert suspect_rows([word('SUT 35,50',confidence=99)])==[]


def test_missing_total_can_be_recovered_from_agreeing_crops_despite_overconfident_original():
    original={**word('TOP 500,00',confidence=99),'retry_reason':'missing_total'}
    assert choose_retry(original,[{'text':'TOPLAM 500,00','confidence':97}]*3)['text']=='TOPLAM 500,00'


def test_total_mismatch_checks_a_confident_product_price_not_the_total_or_tax():
    words=[word('YOGURT MEYVELI 125 G',x=10,y=20,w=360,confidence=99),
           word('*9,00',x=500,y=20,w=65,confidence=99),
           word('Udenecek KDV Dahil Tutar 59,00',y=110,w=600,confidence=99),
           word('KDV 0,58',y=160,confidence=99)]
    rows=suspect_rows(words)
    assert len(rows)==1 and rows[0]['retry_reason']=='amount_check'
    assert rows[0]['indices']==[1] and rows[0]['retry_field']=='price'
    assert suspect_rows([{**w,'text':'*59,00'} if i==1 else w for i,w in enumerate(words)])==[]


def test_missing_leading_digit_needs_independent_visual_consensus_not_total_arithmetic():
    original={**word('*9,00',confidence=99),'retry_reason':'amount_check','retry_field':'price'}
    assert choose_retry(original,[{'text':'*59,00','confidence':99}]) is None
    assert choose_retry(original,[{'text':'*59,00','confidence':94}]*2) is None
    assert choose_retry(original,[{'text':'*59,00','confidence':96}]*2)['text']=='*59,00'
    assert choose_retry(original,[{'text':'*9,00','confidence':99}]*3) is None
    # Two visual reads of 19 are not changed to 59 to make a document balance.
    assert choose_retry(original,[{'text':'*19,00','confidence':96}]*2)['text']=='*19,00'


def test_price_crop_includes_pixels_to_left_of_truncated_detector_box():
    pixels=np.full((100,180,3),255,dtype=np.uint8)
    pixels[35:48,65:72]=0  # A leading digit omitted by a box beginning at x=90.
    original=word('*9,00',x=90,y=30,w=55,h=24,confidence=99)
    normal=crop_variants(pixels,original)[0]
    expanded=crop_variants(pixels,{**original,'retry_field':'price'})[0]
    assert normal.min()==255
    assert expanded.min()<20 and expanded.shape[1]>normal.shape[1]


def test_amount_check_preserves_the_other_product_boxes_and_recognized_total():
    words=[word('YOGURT',x=10,y=20,w=180,confidence=99),word('*9,00',x=500,y=20,w=65,confidence=99),
           word('Udenecek KDV Dahil Tutar 59,00',y=110,w=600,confidence=99)]
    refined,details=refine_regions(np.full((200,650,3),255,dtype=np.uint8),words,
                                 lambda crops:[{'text':'*59,00','confidence':97}]*3)
    assert refined[0]==words[0] and refined[2]==words[2]
    assert refined[1]['text']=='*59,00' and details[0]['accepted']


def test_a_reconfirmed_price_is_verified_without_marking_it_as_a_correction():
    words=[word('YOGURT',x=10,y=20,w=180,confidence=99),word('*9,00',x=500,y=20,w=65,confidence=99),
           word('Udenecek KDV Dahil Tutar 59,00',y=110,w=600,confidence=99)]
    refined,details=refine_regions(np.full((200,650,3),255,dtype=np.uint8),words,
                                 lambda crops:[{'text':'9.00','confidence':99}]*3)
    assert refined==words
    assert details[0]['accepted'] is False and details[0]['verified_unchanged'] is True
