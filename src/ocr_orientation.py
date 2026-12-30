"""Detect an upside-down table despite independently corrected text-line rotation."""
from src.ocr_layout import AMOUNTS,group_text_rows,layout_issues
from src.receipt_parser import parse_receipt

def receipt_score(words):
    rows=group_text_rows(words)
    parsed=parse_receipt('\n'.join(r['text'] for r in rows),layout_issues=layout_issues(words))
    return len(parsed['items']),bool(parsed['date']),bool(parsed['document_total_cents'])

def needs_orientation_retry(words,rotation):
    return rotation not in (0,-1) and sum(len(AMOUNTS.findall(w['text'])) for w in words)>=2 and receipt_score(words)[0]==0
