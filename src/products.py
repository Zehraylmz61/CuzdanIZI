"""Açık, denetlenebilir Türkçe ürün bilgisi; ML güven skoru gibi sunulmaz."""
import json
import re
from difflib import SequenceMatcher
from functools import lru_cache

from src.config import ROOT
from src.text import normalize


def clean_product(text):
    text = normalize(text)
    text = re.sub(r"[%#]\s*\d{1,2}\b", " ", text)
    text = re.sub(r"\b\d+(?:[,.]\d+)?\s*(?:kg|gr|ml|lt|l|g|cl|adet|ad)\b", " ", text)
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ]", " ", text)).strip()


@lru_cache(maxsize=1)
def aliases():
    source = json.loads((ROOT / "data/product_aliases.json").read_text(encoding="utf-8"))
    return [(clean_product(term), category) for category, terms in source.items() for term in terms]


@lru_cache(maxsize=1)
def receipt_aliases():
    return json.loads((ROOT/'data/receipt_aliases.json').read_text(encoding='utf-8'))


def receipt_alias_match(text,merchant=''):
    cleaned=clean_product(text)
    for entry in receipt_aliases():
        if entry['merchant']!='*' and normalize(entry['merchant'])!=normalize(merchant):continue
        for alias in entry['aliases']:
            end=r'(?=\d|[^a-z0-9]|$)' if entry.get('allow_quantity_suffix') else r'(?![a-z0-9])'
            pattern=r'(?<![a-z0-9])'+re.escape(clean_product(alias))+end
            if re.search(pattern,cleaned):return {'category':entry.get('category'),'canonical_description':entry['canonical'],'matched_product':alias}
    return None


def product_match(text):
    cleaned = clean_product(text)
    matches = []
    tokens = cleaned.split()
    for term, category in aliases():
        if re.search(r"(?<![a-z0-9])" + re.escape(term) + r"(?:i|si|u|su|lar|ler|lari|leri)?(?![a-z0-9])", cleaned):
            # Çok sözcüklü ürün bağlamı genel bir sözcükten daha belirleyicidir.
            matches.append((len(term.split()) * 100 + len(term), category, term, False))
    if not matches:
        # Bir karakterlik OCR bozulması; kısa/ambiguous sözcüklere uygulanmaz.
        for token in tokens:
            if len(token) < 5:
                continue
            for term, category in aliases():
                if " " in term or len(term) < 5 or abs(len(term)-len(token)) > 1:
                    continue
                ratio = SequenceMatcher(None, token, term).ratio()
                if ratio >= .88:
                    matches.append((len(term), category, term, True))
    if not matches:
        return None
    matches.sort(reverse=True)
    best = matches[0]
    # Aynı satırda farklı ürün türleri varsa güçlü bir ürün tamlaması gerekir.
    if len({m[1] for m in matches}) > 1 and len(best[2].split()) == 1:
        return None
    if best[3] and len({m[1] for m in matches}) > 1:
        return None
    return {"category":best[1], "matched_product":best[2], "fuzzy":best[3]}
