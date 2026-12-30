"""Download pinned small source tables and receipt annotation metadata."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import httpx

from src.config import ROOT,REPORTS


def main():
    root=ROOT/'data/raw/additional-sources';summary={}
    with httpx.Client(follow_redirects=True,timeout=180) as client:
        for repo,names in {
            'gururaser/turkish-ecommerce-ner-dataset':['train.jsonl'],
            'Timokerr/CORU':['IE/train.csv','IE/val.csv','IE/test.csv','Receipt/labels.txt'],
        }.items():
            folder=root/repo.replace('/','--');meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8'));commit=meta['sha']
            downloads={}
            for name in names:
                path=folder/name;path.parent.mkdir(exist_ok=True,parents=True)
                if not path.exists():
                    r=client.get(f'https://huggingface.co/datasets/{repo}/resolve/{commit}/'+quote(name));r.raise_for_status();path.write_bytes(r.content)
                downloads[name]={'bytes':path.stat().st_size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest()}
            (folder/'downloads.json').write_text(json.dumps(downloads,indent=2),encoding='utf-8')
            if 'ner' in repo:
                rows=[json.loads(s) for s in (folder/'train.jsonl').read_text(encoding='utf-8').splitlines() if s.strip()]
                summary[repo]={'rows':len(rows),'keys':list(rows[0]),'categories':dict(Counter(str(r.get('category')) for r in rows)),
                               'examples':rows[:3]}
            else:
                files={}
                for name in names:
                    if not name.endswith('.csv'):continue
                    rows=list(csv.DictReader((folder/name).open(encoding='utf-8-sig')))
                    files[name]={'rows':len(rows),'columns':list(rows[0]),'examples':rows[:2]}
                summary[repo]=files
        repo='SCU-CENG/Receipt-Dataset';folder=root/repo.replace('/','--');tree=json.loads((folder/'tree.json').read_text())
        commit=tree['sha']
        for name in ['Receipt Field Dataset/images/all.json','Receipt Field Dataset/images/train.json','Receipt Field Dataset/images/test.json','LICENSE']:
            path=folder/name;path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                r=client.get(f'https://raw.githubusercontent.com/{repo}/{commit}/'+quote(name));r.raise_for_status();path.write_bytes(r.content)
        data=json.loads((folder/'Receipt Field Dataset/images/all.json').read_text(encoding='utf-8-sig'))
        summary[repo]={'keys':list(data),'categories':data.get('categories'),
                       'images':len(data.get('images',[])),'annotations':len(data.get('annotations',[])),
                       'image_example':data.get('images',[])[:1],'annotation_examples':data.get('annotations',[])[:2]}
    (REPORTS/'new-source-schemas.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=True,indent=2),flush=True)


if __name__=='__main__':main()
