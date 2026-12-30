"""Veri eklenmeden önce aynı test/validation sözleşmesini ve eski modeli sakla."""
import csv
import json
import shutil

from src.config import ROOT,MODELS,REPORTS
from src.text import normalize


def main():
    folder=ROOT/'data/evaluation/reference-v3'; folder.mkdir(exist_ok=True)
    lock=folder/'split-lock.json'
    if lock.exists():
        print('Sabit test/validation ayrımı zaten var; korunuyor.');return
    with (ROOT/'data/processed/expenses.csv').open(encoding='utf-8',newline='') as file:rows=list(csv.DictReader(file))
    mapping={'groups':{r['group']:r['split'] for r in rows},'descriptions':{normalize(r['description']):r['split'] for r in rows}}
    lock.write_text(json.dumps(mapping,ensure_ascii=False,indent=2),encoding='utf-8')
    for split in ['test','validation']:
        with (folder/f'{split}.jsonl').open('w',encoding='utf-8') as file:
            for row in rows:
                if row['split']==split:file.write(json.dumps(row,ensure_ascii=False)+'\n')
    archive=MODELS/'archive';archive.mkdir(exist_ok=True)
    shutil.copy2(MODELS/'classifier.joblib',archive/'before-reference-v3.joblib')
    archive_report=REPORTS/'reference-v3';archive_report.mkdir(exist_ok=True)
    shutil.copy2(REPORTS/'classification.json',archive_report/'before-classification.json')
    print('Eski model ve sabit test/validation örnekleri korundu.')


if __name__=='__main__':main()
