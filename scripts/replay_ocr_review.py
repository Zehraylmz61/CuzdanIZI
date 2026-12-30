"""Replay saved OCR boxes without rerunning recognition or saving expenses."""
import argparse
import json
from pathlib import Path

from src.config import REPORTS
from src.ocr import rows_from_words
from src.ocr_boxes import deduplicate_words
from src.ocr_layout import layout_issues
from src.receipt_parser import parse_receipt


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--review',type=Path,default=Path('tests/fixtures/market_folded_ocr.json'))
    args=parser.parse_args()
    review=json.loads(args.review.read_text(encoding='utf-8-sig'))
    words=review.get('ocr',review)['words']
    lines=rows_from_words(words);issues=layout_issues(words)
    parsed=parse_receipt('\n'.join(line['text'] for line in lines),layout_issues=issues)
    before=review.get('proposed_items')
    report={'evaluation':'saved_ocr_coordinate_replay','image_recognition_rerun':False,
            'source_sha256':review.get('source_sha256'),
            'before':{'items':len(before),'item_total_cents':sum(i.get('amount_cents') or 0 for i in before),
                      'layout_issue_count':len(review.get('ocr',{}).get('layout_issues',[]))} if before is not None else None,
            'after':{'items':parsed['items'],'item_count':len(parsed['items']),
                     'item_total_cents':parsed['item_total_cents'],'document_total_cents':parsed['document_total_cents'],
                     'layout_issues':issues,'overlapping_boxes_removed':len(words)-len(deduplicate_words(words)),
                     'lines':lines}}
    expected=review.get('expected_amounts_cents')
    if expected is not None:
        report['amount_sequence_matches_annotation']=[i['amount_cents'] for i in parsed['items']]==expected
    REPORTS.mkdir(exist_ok=True,parents=True)
    output=REPORTS/'ocr-row-alignment.json'
    output.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in report.items() if k!='after'},ensure_ascii=True))
    print(json.dumps({'after_item_count':len(parsed['items']),'after_total_cents':parsed['item_total_cents'],
                      'after_layout_issues':len(issues),'report':str(output)},ensure_ascii=True))
    if expected is not None and not report['amount_sequence_matches_annotation']:
        raise SystemExit('Product/amount alignment regression')


if __name__=='__main__':main()
