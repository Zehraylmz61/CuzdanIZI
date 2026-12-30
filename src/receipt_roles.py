"""Harcama kategorisinden önce fiş satırının yapısal rolünü belirle."""
import re

from src.text import normalize

ROLES=('product','total','subtotal','discount','payment','tax','quantity','header','other')
DATE=re.compile(r'\b(\d{1,2})\s*[./-]\s*(\d{1,2})\s*[./-]\s*(\d{4})\b')


def role_text(text):
    return re.sub(r'\s+',' ',re.sub(r'[^a-z0-9% ]',' ',normalize(text))).strip()


def item_table_header(text):
    s=role_text(text)
    return bool(re.search(r'\bkdv\b',s) and re.search(r'\badet\b',s) and re.search(r'\b(?:fiyat|miktar)\b',s))


def line_role(text):
    s=role_text(text)
    total=r't[o0]p\s*l[a4]?m'
    # OCR can confuse the initial Ö with Ü or zero. Keep the tolerance tied
    # to the full payable-total phrase rather than fuzzy-matching products.
    if re.match(rf'^(?:[ou0]denecek|odenmesi gereken)\s*(?:kdv\s*dahil\s*)?(?:{total}|tutar[i]?)(?=\s|\d|$)',s):return 'total',100
    if re.match(rf'^net\s+{total}\b',s):return 'total',90
    if re.match(rf'^(?:genel|kdv dahil)\s+(?:{total}|tutar[i]?)(?=\s|\d|$)',s):return 'total',80
    if re.match(rf'^(?:mal\s*(?:(?:ve|veya)\s*)?hizmet|mal|hizmet)\s*(?:{total}[i]?\s*)?(?:tutar[i]?|bedel[i]?)(?=\s|\d|$)',s):return 'subtotal',0
    if re.match(rf'^(?:adisyon|ara|brut|urunler|urun)\s+{total}\b',s):return 'subtotal',0
    if re.match(r'^(?:(?:toplam|adisyon)\s+)?(?:indirim|iskonto|discount)\b',s):return 'discount',0
    if re.match(r'^(?:top\s*kd\w*|kdv|kdw|vergi|matrah|tax)\b',s) or re.match(r'^toplam\s+(?:kdv|vergi)\b',s) or re.match(r'^tva(?=\s|\d|$)',s):return 'tax',0
    if re.match(rf'^{total}(?=\s|\d|$)',s):return 'total',60
    # Sağlayıcı adı başta olabilir: TRENDYOL ÖDEME, MULTINET TAHSILAT vb.
    if re.search(r'\b(?:odeme(?:si|leri)?|odenen|tahsilat|tahsil edilen|kredi karti?|banka karti?|para ustu|nakit|temassiz|havale|eft|cash|change|credit card|debit card|multinet|sodexo|pluxee|setcard|edenred)\b',s):return 'payment',0
    if re.match(r'^(?:kredi|banka|kart|pos)(?:\s*(?:no|islem|tutar)\b|\s*\d|$)',s):return 'payment',0
    if re.match(r'^(?:akbank|yapi\s*kredi|garanti|ziraat|halkbank|vakifbank)\s*inst\s*online\b',s):return 'payment',0
    if re.match(r'^(?:akbank|yapi kredi|garanti|is bankasi|ziraat|halkbank|vakifbank)\b.*\b(?:inst|online|pos|taksit)\b',s):return 'payment',0
    if item_table_header(s):return 'header',0
    # Fiscal phrases may have an unreadable leading label. A standalone KDV
    # token still identifies document metadata, wherever it occurs in the row.
    if re.search(r'\bkd[vw](?:li|siz)?\b',s):return 'tax',0
    if re.fullmatch(r'(?:rwc|rck)\s*(?:0|1|8|10|18|20)[,.]00',normalize(text)):return 'quantity',0
    if re.match(r'^(?:rwc|rck)\s*\d{1,2}[,.]\d{2}\s+\d+(?:[,.]\d+)?\s+\d',normalize(text)):return 'quantity',0
    if re.match(r'^(?:tarih|saat|tel|telefon)\s*(?:\d|$)',s):return 'header',0
    if re.match(r'^(?:belge\s*no\s*\d|e\s*ttn\s*[a-f0-9]{8})',s):return 'header',0
    if re.match(r'^(?:belge\s*(?:no|numarasi)|ettn|e\s*ttn|e\s*fatura\s*no|fis\s*no|fatura\s*no|tckn|ukn|vkn|vergi\s*no|musteri|iban|masa\s*no|garson|kasiyer|adisyon\s*no|odenen|tutar|birim fiyat|puan|provizyon|onay\s*no|eku\s*no|z\s*no|mersis)\b',s):return 'header',0
    quantity=r'\d+(?:[,.]\d+)?\s*(?:k[g9q]|gr|g|ml|lt|l|adet|ad)?\s*[x×*]\s*[*₺]?\s*'
    if re.match(r'^'+quantity+r'(?:\d|$)',normalize(text)):return 'quantity',0
    if re.fullmatch(r'\d+(?:[,.]\d+)?\s*(?:adet|ad)\s*[*₺]?\s*\d+[,.]\d{2}\s*(?:tl(?:/ad(?:et)?)?)?',normalize(text)):return 'quantity',0
    if re.fullmatch(r'\d+(?:[,.]\d+)?\s*(?:k[g9q]|gr|g|ml|lt|l|adet|ad)',normalize(text)):return 'quantity',0
    return 'product',0


def receipt_type(text):
    s=role_text(text)
    return 'restaurant' if re.search(r'\badisyon\b|\bmasa\s*(?:no|numarasi)\b|\bgarson\b',s) else 'unknown'
