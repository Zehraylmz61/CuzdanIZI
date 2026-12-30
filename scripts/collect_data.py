"""Seçilen küçük Kaggle kaynağını indirir; belirsiz etiketleri sessizce tahmin etmez."""
import argparse
import csv
import hashlib
import io
import json
import zipfile
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.config import ROOT, CATEGORIES
from src.text import normalize

DATASET = "bipin2/transaction-categorization"
URL = f"https://www.kaggle.com/api/v1/datasets/download/{DATASET}"
MAPPING = {"groceries": "Gıda", "transportation": "Ulaşım", "transport": "Ulaşım", "utilities": "Fatura", "rent": "Fatura", "housing": "Fatura", "entertainment": "Eğlence", "healthcare": "Sağlık", "health": "Sağlık", "education": "Eğitim", "clothing": "Giyim", "dining": "Restoran", "food_dining": "Restoran", "restaurants": "Restoran"}


def convert(input_path, output_path, description="description", category="category", source=DATASET, synthetic=True):
    import re
    seen, cleaned, rejected = {}, [], Counter()
    with input_path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if not {description, category}.issubset(reader.fieldnames or []):
            raise ValueError(f"Beklenen sütunlar: {description}, {category}; bulunanlar: {reader.fieldnames}")
        for row in reader:
            if normalize(row.get("Type", "expense")) not in {"expense", "debit", "harcama", "gider"}:
                rejected["not_expense"] += 1
                continue
            text = row.get(description, "").strip()
            label = row.get(category, "").strip()
            if not text:
                rejected["missing_description"] += 1
                continue
            mapped = label if label in CATEGORIES else MAPPING.get(normalize(label))
            if normalize(label) in {"food & drink", "food and drink", "food & dining"}:
                q = normalize(text)
                if any(t in q for t in ["grocery", "supermarket", "groceries"]):
                    mapped = "Gıda"
                elif any(t in q for t in ["restaurant", "dining", "cafe", "coffee shop"]):
                    mapped = "Restoran"
            if not mapped:
                rejected[f"unmapped:{label}"] += 1
                continue
            # Rastgele işlem numaralarını çıkar; merchant bazında veri ayrımı yap.
            text = re.sub(r"\b\d{5,}\b", "", text).strip()
            text = re.sub(r"\s+", " ", text)
            key = normalize(text)
            if key in seen:
                if seen[key] != mapped:
                    raise ValueError(f"Çelişkili etiket: {text}")
                rejected["duplicate_description"] += 1
                continue
            seen[key] = mapped
            group = normalize(row.get("merchant_name") or text)
            cleaned.append({"description": text, "category": mapped, "group": group, "source": source, "synthetic": str(synthetic).lower()})
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=["description", "category", "group", "source", "synthetic"])
        writer.writeheader()
        writer.writerows(cleaned)
    return {"accepted_unique": len(cleaned), "rejected": dict(rejected), "by_category": dict(Counter(r["category"] for r in cleaned))}


def download():
    folder = ROOT / "data/raw/kaggle"
    folder.mkdir(parents=True, exist_ok=True)
    with httpx.stream("GET", URL, follow_redirects=True, timeout=60) as response:
        response.raise_for_status()
        content = bytearray()
        for chunk in response.iter_bytes():
            content.extend(chunk)
            if len(content) > 50_000_000:
                raise ValueError("Kaynak 50 MB sınırını aşıyor.")
    try:
        archive = zipfile.ZipFile(io.BytesIO(content))
    except zipfile.BadZipFile as exc:
        raise ValueError("Kaggle arşivi alınamadı. Veri setini tarayıcıdan indirip --csv ile aktarın.") from exc
    results = []
    for entry in archive.infolist():
        if not entry.filename.lower().endswith(".csv"):
            continue
        if entry.file_size > 50_000_000:
            raise ValueError("CSV 50 MB sınırını aşıyor.")
        # Dizin yollarını kullanmadan güvenli dosya adıyla kaydet.
        path = folder / Path(entry.filename).name
        path.write_bytes(archive.read(entry))
        output = ROOT / "data/raw" / f"kaggle-{path.stem}.normalized.csv"
        results.append({"filename": path.name, **convert(path, output)})
    if not results:
        raise ValueError("Arşivde CSV bulunamadı.")
    manifest = {"source": DATASET, "url": f"https://www.kaggle.com/datasets/{DATASET}", "downloaded_at": datetime.now(timezone.utc).isoformat(), "archive_sha256": hashlib.sha256(content).hexdigest(), "synthetic": True, "language": "en", "purpose": "auxiliary classification, not Turkish OCR", "results": results}
    (folder / "provenance.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(manifest, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--description-column", default="description")
    parser.add_argument("--category-column", default="category")
    parser.add_argument("--source", default=DATASET)
    parser.add_argument("--real", action="store_true", help="Yalnızca doğrulanmış gerçek veri için sentetik işaretini kaldırır.")
    args = parser.parse_args()
    if args.csv:
        result = convert(args.csv, ROOT / "data/raw" / f"{args.csv.stem}.normalized.csv", args.description_column, args.category_column, args.source, not args.real)
        print(json.dumps(result, ensure_ascii=False))
    else:
        download()
