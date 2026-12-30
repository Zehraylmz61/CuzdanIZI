"""Pin and inspect the three user-requested public sources before ingestion."""
import hashlib
import json
from collections import Counter
from urllib.parse import quote

import httpx

from src.config import ROOT,REPORTS

HF_SOURCES=['gururaser/turkish-ecommerce-ner-dataset','Timokerr/CORU']


def main():
    root=ROOT/'data/raw/additional-sources';root.mkdir(parents=True,exist_ok=True)
    summary={}
    with httpx.Client(follow_redirects=True,timeout=120,headers={'User-Agent':'FinTrack-AI-dataset-audit'}) as client:
        for repo in HF_SOURCES:
            folder=root/repo.replace('/','--');folder.mkdir(exist_ok=True)
            response=client.get('https://huggingface.co/api/datasets/'+repo,params={'blobs':'true'});response.raise_for_status()
            metadata=response.json();(folder/'metadata.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2),encoding='utf-8')
            sha=metadata['sha'];files=metadata['siblings']
            for filename in ['README.md']:
                r=client.get(f'https://huggingface.co/datasets/{repo}/resolve/{sha}/{filename}')
                if r.status_code==200:(folder/filename).write_bytes(r.content)
            summary[repo]={'commit':sha,'card':metadata.get('cardData'),
                           'files':[{'name':f['rfilename'],'size':f.get('size',f.get('lfs',{}).get('size'))} for f in files]}
            print(json.dumps({repo:summary[repo]},ensure_ascii=True),flush=True)
        repo='SCU-CENG/Receipt-Dataset';folder=root/repo.replace('/','--');folder.mkdir(exist_ok=True)
        r=client.get(f'https://api.github.com/repos/{repo}/commits/main');r.raise_for_status();sha=r.json()['sha']
        r=client.get(f'https://api.github.com/repos/{repo}/git/trees/{sha}',params={'recursive':'1'});r.raise_for_status();tree=r.json()
        if tree.get('truncated'):raise ValueError('Incomplete SCU source tree')
        (folder/'tree.json').write_text(json.dumps(tree),encoding='utf-8')
        files=[f for f in tree['tree'] if f['type']=='blob']
        summary[repo]={'commit':sha,'counts':dict(Counter(f['path'].split('/')[0] for f in files)),
                      'annotation_files':[f['path'] for f in files if f['path'].startswith('Receipt Field Dataset/') and f['path'].endswith('.json')],
                      'ocr_examples':[f['path'] for f in files if f['path'].startswith('OCR Dataset/')][:6]}
        print(json.dumps({repo:summary[repo]},ensure_ascii=True),flush=True)
    REPORTS.mkdir(exist_ok=True)
    (REPORTS/'additional-sources-inspection.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
