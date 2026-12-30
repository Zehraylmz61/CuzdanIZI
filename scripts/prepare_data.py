"""Etiketli Türkçe sentetik veri ve denetlenebilir, grup bazlı veri ayrımı."""
import csv
import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from src.config import ROOT
from src.text import normalize
from src.products import clean_product

FIELDS = ["description", "category", "group", "source", "synthetic", "split"]


def build_rows(exclude_paths=()):
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    rows = []
    variants = ["{}", "{} satın alımı", "{} alışverişi", "{} ödemesi", "{} 1 adet", "{} 1 paket", "{} bedeli", "{} fiş kalemi"]
    for category, terms in catalog.items():
        for term in terms:
            for i, template in enumerate(variants):
                text = template.format(term)
                if i in (4, 6):
                    text = normalize(text).upper()
                rows.append(dict(description=text, category=category, group=normalize(term), source="fintrack-tr-synthetic-v1", synthetic=True))
    # Gerçek fiş biçimleri: kısa ürünler, marka, miktar ve OCR karakter kayıpları.
    aliases = json.loads((ROOT / "data/product_aliases.json").read_text(encoding="utf-8"))
    for category, terms in aliases.items():
        for term in terms:
            group = "product:" + clean_product(term)
            for text in [term, normalize(term).upper(), f"{term} 500 GR", f"{term} 1 KG", f"{term} 1 LT", f"{term} 6 LI", f"{term} %1", f"{term} alışverişi"]:
                rows.append(dict(description=text, category=category,group=group,source="fintrack-tr-receipt-v2",synthetic=True))
    # Kullanıcı tarafından açık şemaya dönüştürülmüş Kaggle/gerçek veri.
    for path in sorted((ROOT / "data/raw").glob("*.normalized.csv")):
        if path.name in exclude_paths:continue
        with path.open(encoding="utf-8-sig", newline="") as file:
            for row in csv.DictReader(file):
                if row.get("category") not in catalog or not row.get("description", "").strip():
                    continue
                rows.append(dict(description=row["description"].strip(), category=row["category"],
                                 group=normalize(row.get("group") or row["description"]),
                                 source=row.get("source") or path.stem,
                                 synthetic={'true':True,'false':False}.get(str(row.get('synthetic','unknown')).lower()),
                                 **({'holdout_split':row['holdout_split']} if row.get('holdout_split') in {'validation','test'} else {})))
    seen = {}
    for row in rows:
        key = normalize(row["description"])
        if key in seen and seen[key]["category"] != row["category"]:
            raise ValueError(f"Çelişkili etiket: {row['description']}")
        if key not in seen:
            seen[key] = row
    # Aynı metni paylaşan grupları birleştir (kaynaklar arasında sızıntıyı önler).
    parents = {}
    def find(x):
        parents.setdefault(x, x)
        if parents[x] != x:
            parents[x] = find(parents[x])
        return parents[x]
    text_groups = {}
    for row in rows:
        for key in {normalize(row["description"]),clean_product(row['description'])}:
            if key in text_groups:
                parents[find(row["group"])] = find(text_groups[key])
            text_groups[key] = row["group"]
    for row in rows:
        row["group"] = find(row["group"])
    rows = list(seen.values())
    by_category = defaultdict(set)
    for row in rows:
        by_category[row["category"]].add(row["group"])
    mapping = {}
    for category, groups in sorted(by_category.items()):
        groups = sorted(groups)
        random.Random(42).shuffle(groups)
        if len(groups) < 5:
            raise ValueError(f"{category}: en az 5 bağımsız ürün ailesi gerekli")
        n_test = max(1, round(len(groups) * .2))
        n_val = max(1, round(len(groups) * .2))
        for i, group in enumerate(groups):
            split = "test" if i < n_test else "validation" if i < n_test+n_val else "train"
            if group in mapping and mapping[group] != split:
                raise ValueError("Kategoriler arası grup çakışması; veri etiketlerini inceleyin.")
            mapping[group] = split
    for row in rows:
        row["split"] = mapping[row["group"]]
    holdouts={}
    for row in rows:
        value=row.pop('holdout_split',None)
        if value and (value=='test' or row['group'] not in holdouts):holdouts[row['group']]=value
    for row in rows:
        if row['group'] in holdouts:row['split']=holdouts[row['group']]
    # Yeni kaynaklar eski test/validation örneklerini eğitime taşıyamaz.
    lock_path=ROOT/'data/evaluation/reference-v3/split-lock.json'
    if lock_path.exists():
        lock=json.loads(lock_path.read_text(encoding='utf-8'))
        rank={'train':0,'validation':1,'test':2}
        locked={}
        for row in rows:
            possibilities=[lock['groups'].get(row['group']),lock['descriptions'].get(normalize(row['description']))]
            for value in possibilities:
                if value is not None and rank[value]>rank.get(locked.get(row['group']),-1):locked[row['group']]=value
        for row in rows:
            if row['group'] in locked:row['split']=max(row['split'],locked[row['group']],key=rank.get)
    return rows


def prepare():
    rows = build_rows()
    output = ROOT / "data/processed"
    output.mkdir(parents=True, exist_ok=True)
    with (output / "expenses.csv").open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(file, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    for split in ("train", "validation", "test"):
        with (output / f"{split}.jsonl").open("w", encoding="utf-8") as file:
            for row in rows:
                if row["split"] == split:
                    file.write(json.dumps({**row, "output": {"category": row["category"]}}, ensure_ascii=False) + "\n")
    fingerprint = hashlib.sha256(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
    (output / "manifest.json").write_text(json.dumps({"sha256": fingerprint, "rows": len(rows), "seed": 42}, indent=2), encoding="utf-8")
    return rows, fingerprint


if __name__ == "__main__":
    rows, fingerprint = prepare()
    print(f"{len(rows)} kayıt hazırlandı. SHA256: {fingerprint}")
