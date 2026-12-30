"""Gerçek Türkçe fişlerden deterministik bir inceleme örneklemi indirir."""
import argparse
import hashlib
import json
import random
from urllib.parse import quote

import httpx

from src.config import ROOT

REPO = "SCU-CENG/Receipt-Dataset"


def main(limit):
    directory = ROOT / "data/raw/turkish-receipts"
    directory.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=60, headers={"User-Agent":"FinTrack-AI-research"}) as client:
        response = client.get(f"https://api.github.com/repos/{REPO}/commits/main")
        response.raise_for_status()
        commit = response.json()["sha"]
        response = client.get(f"https://api.github.com/repos/{REPO}/git/trees/{commit}", params={"recursive":"1"})
        response.raise_for_status()
        tree = response.json()
        if tree.get("truncated"):
            raise ValueError("GitHub dosya listesi eksik; tam ağaç gerekli.")
        files = {r["path"]:r for r in tree["tree"] if r["type"] == "blob"}
        images = sorted(p for p in files if p.startswith("Original Image/") and p.lower().endswith((".jpg",".jpeg",".png")))
        random.Random(42).shuffle(images)
        manifest = {"source":f"https://github.com/{REPO}","commit":commit,"seed":42,"purpose":"exploratory real Turkish receipt field evaluation, NOT a full OCR transcript benchmark", "cases":[]}
        for image in images[:limit]:
            name = image.split('/')[-1]
            annotation = "Infromation Extraction Json/" + name.rsplit('.',1)[0] + ".json"
            if annotation not in files:
                continue
            def fetch(path):
                result = client.get(f"https://raw.githubusercontent.com/{REPO}/{commit}/" + quote(path))
                result.raise_for_status()
                return result.content
            content, gold = fetch(image), fetch(annotation)
            (directory / name).write_bytes(content)
            (directory / (name + ".json")).write_bytes(gold)
            manifest["cases"].append({"image":name,"annotation":name+".json","sha256":hashlib.sha256(content).hexdigest()})
        license_text = fetch("LICENSE")
        (directory / "LICENSE").write_bytes(license_text)
        (directory / "manifest.json").write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding="utf-8")
    print(f"{len(manifest['cases'])} gerçek fiş indirildi; commit {commit}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit",type=int,default=12)
    args = parser.parse_args()
    if not 1 <= args.limit <= 100:
        parser.error("limit 1–100 aralığında olmalı")
    main(args.limit)
