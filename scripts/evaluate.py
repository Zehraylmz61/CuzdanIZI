import argparse
import csv
import json

import numpy as np
from sklearn.ensemble import IsolationForest
from sklearn.metrics import precision_recall_fscore_support, roc_auc_score

from src.config import ROOT, REPORTS
from src.rag import retrieve, knowledge


def evaluate_rag(backend="tfidf"):
    cases = json.loads((ROOT / "data/evaluation/rag.json").read_text(encoding="utf-8"))
    corpus, scores = knowledge(), []
    for case in cases:
        hits = retrieve(case["question"], 3, backend=backend, corpus=corpus)
        ids, relevant = [h["id"] for h in hits], set(case["relevant"])
        found = relevant.intersection(ids)
        rank = next((i + 1 for i, key in enumerate(ids) if key in relevant), None)
        scores.append({"question": case["question"], "precision_at_3": len(found)/3, "recall_at_3": len(found)/len(relevant), "reciprocal_rank": 1/rank if rank else 0, "retrieved": ids})
    report = {"backend": backend, "corpus": "5 authored knowledge sections; no private receipts", "queries": len(cases), "precision_at_3": float(np.mean([s["precision_at_3"] for s in scores])), "recall_at_3": float(np.mean([s["recall_at_3"] for s in scores])), "mrr": float(np.mean([s["reciprocal_rank"] for s in scores])), "cases": scores, "limitation": "Küçük, elle yazılmış retrieval testi. Üretim cevabı doğruluğu/faithfulness veya gerçek fiş retrieval başarısı değildir."}
    (REPORTS / "rag.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (REPORTS / f"rag-{backend}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def evaluate_anomaly():
    rng = np.random.default_rng(42)
    train = np.log1p(rng.lognormal(9.5, .35, 600)).reshape(-1, 1)
    def testset():
        normal = rng.lognormal(9.5, .35, 180)
        anomalies = rng.lognormal(11.5, .2, 20)
        return np.log1p(np.r_[normal, anomalies]).reshape(-1, 1), np.r_[np.zeros(180), np.ones(20)]
    validation_x, validation_y = testset()
    test_x, test_y = testset()
    experiments, models = {}, {}
    for contamination in (.03, .05, .1):
        model = IsolationForest(n_estimators=100, contamination=contamination, random_state=42).fit(train)
        pred = (model.predict(validation_x) == -1).astype(int)
        p, r, f, _ = precision_recall_fscore_support(validation_y, pred, average="binary", zero_division=0)
        experiments[str(contamination)] = {"precision": float(p), "recall": float(r), "f1": float(f)}
        models[str(contamination)] = model
    best = max(experiments, key=lambda c: experiments[c]["f1"])
    model = models[best]
    pred = (model.predict(test_x) == -1).astype(int)
    p, r, f, _ = precision_recall_fscore_support(test_y, pred, average="binary", zero_division=0)
    report = {"synthetic_only": True, "seed": 42, "validation_experiments": experiments, "selected_contamination": float(best), "test": {"precision": float(p), "recall": float(r), "f1": float(f), "roc_auc": float(roc_auc_score(test_y, -model.score_samples(test_x)))}, "limitation": "Kontrollü sentetik tutar testi; gerçek kullanıcı anomali doğruluğu değildir. Uygulama başlangıçta sabit contamination=0.05 kullanır."}
    (REPORTS / "anomaly.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def edit_distance(a, b):
    previous = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        current = [i]
        for j, y in enumerate(b, 1):
            current.append(min(current[-1]+1, previous[j]+1, previous[j-1]+(x != y)))
        previous = current
    return previous[-1]


def evaluate_ocr(manifest):
    from src.receipts import extract_text, parse_receipt
    manifest = manifest.resolve()
    cases, chars, words, char_errors, word_errors, total_hits, total_count = [], 0, 0, 0, 0, 0, 0
    with manifest.open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            image_path = (manifest.parent / row["image"]).resolve()
            truth_path = (manifest.parent / row["transcript"]).resolve()
            # Manifest içindeki yollar manifest klasörünün altında kalmalı.
            if not image_path.is_relative_to(manifest.parent) or not truth_path.is_relative_to(manifest.parent):
                raise ValueError("OCR yolları manifest klasörü altında olmalı.")
            expected = truth_path.read_text(encoding="utf-8").strip()
            actual = extract_text(image_path.read_bytes(), image_path.name).strip()
            char_errors += edit_distance(expected, actual)
            chars += len(expected)
            word_errors += edit_distance(expected.split(), actual.split())
            words += len(expected.split())
            parsed = parse_receipt(actual)
            if row.get("total_cents"):
                total_count += 1
                total_hits += parsed["document_total_cents"] == int(row["total_cents"])
            cases.append({"image": row["image"], "cer": edit_distance(expected, actual)/max(1, len(expected)), "parsed_items": len(parsed["items"])})
    if not cases:
        raise ValueError("OCR manifesti boş.")
    report = {"cases": cases, "cer": char_errors/max(1, chars), "wer": word_errors/max(1, words), "total_exact_match": total_hits/total_count if total_count else None}
    (REPORTS / "ocr.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


def evaluate_all(backend='tfidf'):
    REPORTS.mkdir(exist_ok=True)
    if (ROOT/'data/processed/reference-amounts.csv').exists():
        from scripts.train_reference_anomaly import main as train_reference
        train_reference()
        anomaly=json.loads((REPORTS/'anomaly.json').read_text(encoding='utf-8'))
    else:anomaly=evaluate_anomaly()
    return {"rag": evaluate_rag(backend), "anomaly":anomaly}


if __name__ == "__main__":
    from pathlib import Path
    parser = argparse.ArgumentParser()
    parser.add_argument("--ocr-manifest", type=Path)
    parser.add_argument("--rag-backend", choices=["tfidf", "semantic"], default="tfidf")
    args = parser.parse_args()
    REPORTS.mkdir(exist_ok=True)
    if args.ocr_manifest:
        print(json.dumps(evaluate_ocr(args.ocr_manifest), ensure_ascii=False))
    else:
        print(json.dumps(evaluate_all(args.rag_backend),ensure_ascii=False))
