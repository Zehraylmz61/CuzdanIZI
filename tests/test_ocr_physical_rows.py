"""Replay actual exported OCR coordinates, including overlapping retry boxes."""
import json
from copy import deepcopy
from pathlib import Path

import numpy as np

from src.ocr import rows_from_words
from src.ocr_boxes import deduplicate_words,intersection_area
from src.ocr_layout import group_text_rows,layout_issues,price_token
from src.ocr_regions import choose_retry,refine_regions,suspect_rows
from src.receipt_parser import parse_receipt
from tests.test_receipt_alignment import box


def real_review():
    return json.loads((Path(__file__).parent/'fixtures/market_folded_ocr.json').read_text(encoding='utf-8'))


def test_real_folded_receipt_pairs_all_fourteen_names_and_amounts_in_order():
    review=real_review();words=review['words']
    lines=rows_from_words(words)
    parsed=parse_receipt('\n'.join(r['text'] for r in lines),layout_issues=layout_issues(words))
    assert [i['amount_cents'] for i in parsed['items']]==review['expected_amounts_cents']
    assert parsed['item_total_cents']==parsed['document_total_cents']==82300
    assert parsed['items'][2]['description'].startswith('STİCKER ETİKET')
    assert [i['description'] for i in parsed['items'][3:5]]==['ALISVERİS POSETİ']*2
    assert not layout_issues(words)


def test_actual_duplicate_price_and_weak_nested_vat_artifact_are_removed_only_once():
    words=real_review()['words'];snapshot=deepcopy(words)
    cleaned=deduplicate_words(words)
    assert words==snapshot
    assert len(cleaned)==len(words)-2
    assert sum(price_token(w['text']) and '55,00' in w['text'] for w in cleaned)==1
    assert sum(w['text']=='*1,00' for w in cleaned)==2
    assert sum(w['text']=='POSETİ' for w in cleaned)==2
    assert not any(w['text']=='A06' for w in cleaned)
    assert deduplicate_words(cleaned)==cleaned


def test_original_indices_and_one_price_per_product_are_preserved():
    words=real_review()['words'];rows=group_text_rows(words)
    used=[i for row in rows for i in row['indices']]
    assert len(used)==len(set(used))==len(deduplicate_words(words))
    assert all(row['text']==' '.join(words[i]['text'] for i in row['indices']) for row in rows)
    bags=[row for row in rows if row['text'].startswith('ALISVERİS')]
    assert len(bags)==2
    assert all(row['text'].endswith('POSETİ %20 *1,00') for row in bags)


def test_replay_does_not_depend_on_detector_output_order():
    review=real_review();words=list(reversed(review['words']))
    parsed=parse_receipt('\n'.join(r['text'] for r in rows_from_words(words)),layout_issues=layout_issues(words))
    assert [i['amount_cents'] for i in parsed['items']]==review['expected_amounts_cents']


def test_slanted_identical_labels_with_overlapping_bounding_boxes_are_distinct():
    words=[box('ALIŞVERİŞ POŞETİ',20,100,w=600,h=22,slope=.3),
           box('ALIŞVERİŞ POŞETİ',20,140,w=600,h=22,slope=.3)]
    assert deduplicate_words(words)==words


def test_price_spellings_deduplicate_only_on_the_same_physical_box():
    words=[box('*55,00',840,100,w=120,slope=0),box('55.00 TL',840,100,w=120,slope=0),
           box('55,00',840,142,w=120,slope=0),box('35,00',840,100,w=120,slope=0)]
    assert [w['text'] for w in deduplicate_words(words)]==['*55,00','55,00','35,00']


def test_polygon_overlap_supports_reversed_winding_and_no_overlap():
    shape=[[0,0],[10,0],[10,10],[0,10]]
    assert intersection_area(shape,list(reversed(shape)))==100
    assert intersection_area(shape,[[20,20],[30,20],[30,30],[20,30]])==0


def test_confident_amount_is_not_retried_because_the_name_has_lower_confidence():
    words=deduplicate_words(real_review()['words'])
    assert suspect_rows(words)==[]


def test_wide_fragmented_row_retries_only_weak_name_box_and_retains_price_position():
    words=[{**box('STICKFR',20,100,w=150,slope=0),'confidence':70},
           box('ETIKET GLOBOX',190,100,w=250,slope=0),box('%20',630,100,w=55,slope=0),
           box('*55,00',840,100,w=120,slope=0)]
    suspects=suspect_rows(words)
    assert len(suspects)==1 and suspects[0]['indices']==[0]
    assert suspects[0]['w']==150
    def reader(crops):
        assert all(crop.shape[1]<400 for crop in crops)
        return [{'text':'STICKER','confidence':98}]*3
    refined,details=refine_regions(np.full((220,1000,3),255,dtype=np.uint8),words,reader)
    assert details[0]['accepted']
    assert refined[1:]==words[1:]
    assert rows_from_words(refined)[0]['text']=='STICKER ETIKET GLOBOX %20 *55,00'


def test_fragment_retries_cannot_invent_a_price_in_a_vat_or_description_box():
    for field,text in [('vat','%01'),('description','STICKFR')]:
        original={'text':text,'confidence':60,'retry_field':field}
        assert choose_retry(original,[{'text':'FT *35,00','confidence':99}]*3) is None
