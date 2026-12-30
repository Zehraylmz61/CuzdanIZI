"""Kullanıcının verdiği dört Kaggle kaynağını arşiv/hash/şema ile denetle."""
import csv
import hashlib
import io
import json
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import httpx

from src.config import ROOT

REFERENCES = ["ramyapintchy/personal-finance-data", "bukolafatunde/personal-finance", "tharunprabu/my-expenses-data", "ismetsemedov/personal-budget-transactions-dataset"]


def csv_rows(path):
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp1252")
    try:
        dialect = csv.Sniffer().sniff(text[:10000],delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    return list(csv.DictReader(io.StringIO(text),dialect=dialect))


def main():
    audits=[]
    with httpx.Client(follow_redirects=True,timeout=90) as client:
        for ref in REFERENCES:
            folder=ROOT / "data/raw/references" / ref.replace("/","--")
            folder.mkdir(parents=True,exist_ok=True)
            report={"source":ref,"url":"https://www.kaggle.com/datasets/"+ref,"downloaded_at":datetime.now(timezone.utc).isoformat(),"files":[]}
            try:
                response=client.get("https://www.kaggle.com/api/v1/datasets/view/"+ref)
                if response.is_success and response.headers.get('content-type','').startswith('application/json'):
                    metadata=response.json()
                    (folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
                    report['license']=metadata.get('licenseName') or metadata.get('licenses')
                archive_path=folder/'source.zip'
                if not archive_path.exists():
                    content=bytearray()
                    with client.stream('GET','https://www.kaggle.com/api/v1/datasets/download/'+ref) as response:
                        response.raise_for_status()
                        for part in response.iter_bytes():
                            content.extend(part)
                            if len(content)>50_000_000:
                                raise ValueError('Arşiv 50 MB sınırını aşıyor.')
                    with zipfile.ZipFile(io.BytesIO(content)) as archive:
                        if sum(f.file_size for f in archive.infolist())>100_000_000:
                            raise ValueError('Açılmış arşiv 100 MB sınırını aşıyor.')
                    archive_path.write_bytes(content)
                content=archive_path.read_bytes()
                report['sha256']=hashlib.sha256(content).hexdigest()
                with zipfile.ZipFile(io.BytesIO(content)) as archive:
                    for entry in archive.infolist():
                        if Path(entry.filename).suffix.lower() not in {'.csv','.tsv','.xlsx','.xls','.json'}:
                            continue
                        path=folder/Path(entry.filename).name
                        path.write_bytes(archive.read(entry))
                        info={'name':path.name,'bytes':entry.file_size}
                        if path.suffix.lower() in {'.csv','.tsv'}:
                            rows=csv_rows(path)
                            info.update(rows=len(rows),columns=list(rows[0]) if rows else [],examples=rows[:3])
                            for key in info['columns']:
                                if any(t in key.lower() for t in ['category','subcategory','type','expense']):
                                    from collections import Counter
                                    info.setdefault('values',{})[key]=dict(Counter(r[key] for r in rows).most_common(100))
                        report['files'].append(info)
                report['status']='downloaded'
            except (httpx.HTTPError,ValueError,zipfile.BadZipFile) as exc:
                report.update(status='unavailable',error=str(exc))
            (folder/'audit.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
            audits.append(report)
            print(json.dumps(report,ensure_ascii=False,indent=2),flush=True)
    (ROOT/'data/raw/references/audit.json').write_text(json.dumps(audits,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':
    main()
