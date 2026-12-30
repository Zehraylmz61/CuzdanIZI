import io
from datetime import date

import pytest

from src.text import normalize, money_cents
from src.receipts import parse_receipt, extract_text
from src.anomaly import detect
from scripts.prepare_data import build_rows
from scripts.evaluate import evaluate_rag


def test_turkish_money_and_text():
    assert normalize("İÇME SUYU, ŞEFTALİ") == "icme suyu, seftali"
    assert money_cents("1.234,56 TL") == 123456
    assert money_cents("39,90") == 3990
    assert money_cents("1234.56") == 123456
    assert money_cents("1.234") == 123400
    for invalid in ["NaN", "Infinity", "-10", "abc"]:
        with pytest.raises(ValueError):
            money_cents(invalid)


def test_receipt_items_not_tax_or_payment():
    result = parse_receipt("MİGROS\n24.11.2026\nMEYVE SUYU %1 *39,90\nBULAŞIK DETERJANI %20 *89,90\nTOPKDV 15,30\nTOPLAM 129,80\nKREDİ KARTI 129,80\nPARA ÜSTÜ 0,00")
    assert result["date"] == "2026-11-24"
    assert [i["amount_cents"] for i in result["items"]] == [3990, 8990]
    assert result["document_total_cents"] == 12980
    assert result["warnings"] == []


def test_mismatch_invalid_date_discount_and_quantity():
    result = parse_receipt("MARKET\n31.02.2026\n2 X SÜT 70,00\nİNDİRİM 5,00\nTOPLAM 65,00")
    assert result["date"] is None
    assert result["items"] == [{"description":"SÜT", "amount_cents":7000}]
    assert len(result["warnings"]) == 3


def test_iso_invoice():
    result = parse_receipt("ENERJİSA\n2026-11-24\nELEKTRİK TÜKETİM BEDELİ 1.200,50\nGENEL TOPLAM 1.200,50")
    assert result["date"] == "2026-11-24"
    assert result["items"][0]["amount_cents"] == 120050


def test_ocr_decimal_spaces_and_total_tax():
    result = parse_receipt('MARKET\n24.11.2026\nMEYVE SUYU #1 *161, 00\nTOPLAM *161, 00\nTOPLAM KDV 1,59\n__BANKA/KREDİ KARTI *161, 00')
    assert result['document_total_cents'] == 16100
    assert result['items'] == [{'description':'MEYVE SUYU','amount_cents':16100}]


def test_total_abbreviation_and_spaced_date():
    result = parse_receipt('MARKET\n15. 03. 2024\nMUZ İTHAL 82,48\nARA TOPLM 82,48\nTOPLM *82,48')
    assert result['document_total_cents'] == 8248
    assert result['date'] == '2024-03-15'
    assert len(result['items']) == 1


def test_weight_unit_price_and_negative_are_not_positive_expenses():
    result = parse_receipt('MARKET\n24.11.2026\n1,180 kg X 69,90\nMUZ İTHAL %1 82,48\nSÜT -35,50\nTOPLAM 82,48')
    assert result['items'] == [{'description':'MUZ İTHAL','amount_cents':8248}]
    assert any('Negatif' in w for w in result['warnings'])


def test_split_never_shares_family_or_normalized_text():
    rows = build_rows()
    family_sets = {s:{r["group"] for r in rows if r["split"] == s} for s in ["train","validation","test"]}
    assert family_sets["train"].isdisjoint(family_sets["validation"])
    assert family_sets["test"].isdisjoint(family_sets["train"] | family_sets["validation"])
    seen = {}
    for row in rows:
        key = normalize(row["description"])
        assert key not in seen or seen[key] == row["split"]
        seen[key] = row["split"]


def test_anomaly_cold_start_and_extreme():
    assert detect(400000, [50000]*3)["status"] == "insufficient_history"
    history = [30000+i*1000 for i in range(40)]
    assert detect(400000, history)["is_anomaly"]
    assert not detect(50000, history)["is_anomaly"]


def test_retrieval_metrics(tmp_path,monkeypatch):
    import scripts.evaluate as evaluation
    monkeypatch.setattr(evaluation,'REPORTS',tmp_path)
    result = evaluate_rag()
    assert result["recall_at_3"] >= .8
    assert result["mrr"] >= .7


def test_actual_turkish_ocr():
    from PIL import Image, ImageDraw, ImageFont
    image = Image.new("RGB", (1200, 700), "white")
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 36)
    draw.multiline_text((45,35), "TEST MARKET\n24.11.2026\nMEYVE SUYU 39,90\nSUT 35,50\nTOPLAM 75,40", fill="black", font=font, spacing=30)
    buffer = io.BytesIO(); image.save(buffer,format="PNG")
    text = extract_text(buffer.getvalue(),"fis.png")
    result = parse_receipt(text)
    assert result["document_total_cents"] == 7540
    assert len(result["items"]) == 2


def test_pdf_text_extraction_and_invalid_upload():
    import fitz
    document = fitz.open(); page = document.new_page()
    page.insert_text((30,30), "TEST MARKET\n24.11.2026\nMEYVE SUYU 39,90\nTOPLAM 39,90")
    text = extract_text(document.tobytes(),"invoice.pdf")
    assert parse_receipt(text)["document_total_cents"] == 3990
    with pytest.raises(ValueError):
        extract_text(b"not a png", "receipt.png")
