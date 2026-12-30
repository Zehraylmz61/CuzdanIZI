import re
import unicodedata
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP


def normalize(text: str) -> str:
    text = text.translate(str.maketrans("İIıŞşĞğÜüÖöÇç", "iiissgguuoocc")).lower()
    text = unicodedata.normalize("NFKD", text)
    return re.sub(r"\s+", " ", "".join(c for c in text if not unicodedata.combining(c))).strip()


def money_cents(value: str | int | float | Decimal) -> int:
    s = str(value).strip().replace("₺", "").replace("TL", "").replace(" ", "")
    if "," in s:
        s = s.replace(".", "").replace(",", ".")
    elif re.fullmatch(r"\d{1,3}(\.\d{3})+", s):
        s = s.replace(".", "")
    try:
        amount = Decimal(s)
        if not amount.is_finite() or amount < 0 or amount > Decimal("100000000"):
            raise ValueError("Tutar 0–100.000.000 TL aralığında olmalı.")
        return int((amount * 100).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    except InvalidOperation as exc:
        raise ValueError("Geçersiz tutar.") from exc
