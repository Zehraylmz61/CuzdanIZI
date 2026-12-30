"""Download pinned CORU OCR archives, retaining hashes and safe zip metadata."""
import hashlib
import json
import zipfile

import httpx

from src.config import ROOT,REPORTS


def main():
    folder=ROOT/'data/raw/additional-sources/Timokerr--CORU'
    meta=json.loads((folder/'metadata.json').read_text(encoding='utf-8'));commit=meta['sha'];summary={}
    with httpx.Client(follow_redirects=True,timeout=300) as client:
        for name in ['OCR/train.zip','OCR/val.zip','OCR/test.zip']:
            path=folder/name;path.parent.mkdir(parents=True,exist_ok=True)
            expected=next(f for f in meta['siblings'] if f['rfilename']==name)
            size=expected.get('size',expected.get('lfs',{}).get('size'))
            if not path.exists() or path.stat().st_size!=size:
                temporary=path.with_suffix('.zip.part');count=0
                with client.stream('GET',f'https://huggingface.co/datasets/Timokerr/CORU/resolve/{commit}/{name}') as response:
                    response.raise_for_status()
                    with temporary.open('wb') as output:
                        for chunk in response.iter_bytes(1024*1024):
                            count+=len(chunk)
                            if count>size+1024:raise ValueError('Unexpected archive size')
                            output.write(chunk)
                if temporary.stat().st_size!=size:raise ValueError('Incomplete archive')
                temporary.replace(path)
            with zipfile.ZipFile(path) as archive:
                names=archive.namelist();labels=[n for n in names if n.lower().endswith(('.txt','.csv','.json','.jsonl','.tsv'))]
                examples={n:archive.read(n).decode('utf-8-sig',errors='replace')[:1800] for n in labels[:3]}
                summary[name]={'bytes':size,'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
                               'entries':len(names),'label_files':labels[:20],'names':names[:12],'label_examples':examples}
            print(json.dumps({name:summary[name]},ensure_ascii=True),flush=True)
    (REPORTS/'coru-ocr-archives.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding='utf-8')


if __name__=='__main__':main()
