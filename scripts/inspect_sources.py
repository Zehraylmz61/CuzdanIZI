"""Küçük Kaggle kaynaklarının lisans ve şemasını indirmeden önce denetle."""
import csv
import io
import zipfile

import httpx


if __name__ == "__main__":
    for ref in ["bipin2/transaction-categorization", "deepamchaudhary/banking-transaction-text-categorization-dataset", "bhavyasingh25/financial-transaction-description-dataset"]:
        response = httpx.get("https://www.kaggle.com/api/v1/datasets/download/" + ref, follow_redirects=True, timeout=45)
        print(ref, response.status_code, len(response.content), flush=True)
        if response.content[:2] != b"PK":
            continue
        with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
            for name in archive.namelist():
                if name.endswith(".csv"):
                    rows = list(csv.DictReader(io.StringIO(archive.read(name).decode("utf-8-sig"))))
                    print(name, "rows", len(rows), rows[:4], flush=True)
                    if rows:
                        print({k: sorted(set(x[k] for x in rows))[:40] for k in rows[0] if "categor" in k.lower()}, flush=True)
