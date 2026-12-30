"""Görüntüden yapılandırılmış adisyona kadar gerçek OCR hattını sınar."""
import io

from PIL import Image, ImageDraw, ImageFont

from src.receipts import extract_text, parse_receipt


def test_ocr_columns_exclude_payment_and_summary_and_preserve_discount():
    image = Image.new('RGB', (1200, 1350), 'white')
    draw = ImageDraw.Draw(image)
    font = ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf', 32)
    draw.multiline_text((40, 35), 'TEST RESTORAN\n29.07.2011\nMasa No: 9', fill='black', font=font, spacing=18)
    for index, (name, amount) in enumerate([
        ('NEW MEXICO OZEL', '14,00'), ('PAPAYA-TAVUK', '9,00'),
        ('PAPAYA-BIFTEK', '14,00'), ('BURITTOS-TAVUK', '9,00'), ('HARDTACO-TAVUK', '10,00')]):
        y = 250 + index * 90
        draw.text((40, y), name, fill='black', font=font)
        draw.text((720, y), '1 ADET', fill='black', font=font)
        draw.text((1000, y), amount, fill='black', font=font)
    draw.multiline_text((450, 770), 'Adisyon Toplam 56,00\nIndirim 5,60\nNet Toplam 50,40\nOdenecek Toplam 50,40\nTRENDYOL ODEME 50,40', fill='black', font=font, spacing=25)
    buffer = io.BytesIO(); image.save(buffer, format='PNG')
    result = parse_receipt(extract_text(buffer.getvalue(), 'adisyon.png'))
    assert len(result['items']) == 5
    assert result['document_total_cents'] == result['item_total_cents'] == 5040
    assert result['discount_allocated'] is True
    assert any(row['role'] == 'payment' for row in result['excluded_lines'])
