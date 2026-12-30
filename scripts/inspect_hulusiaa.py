"""Pin and download the two user-requested sources; print schema diagnostics."""
import hashlib
import argparse
import json
import urllib.request
from collections import Counter
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
SOURCES={
    'tr_food_product_catalog_with_ingredients':('ff9a4e1fd6ce3c9aa7733495996226d7b5bd3867',['README.md','train.jsonl']),
    'turkish-product-category-finetune-openai':('cc456a0190f2b88aff1731cf0bbd2369db385cf2',['README.md','Data/train_data.jsonl','Data/eval_data.jsonl']),
}

def download(verbose=False):
    for name,(revision,files) in SOURCES.items():
        folder=ROOT/'data/raw/hulusiaa'/name
        folder.mkdir(parents=True,exist_ok=True)
        manifest={'repo':'Hulusiaa/'+name,'revision':revision,'license':'cc-by-nc-4.0','files':{}}
        for filename in files:
            target=folder/filename;target.parent.mkdir(parents=True,exist_ok=True)
            url=f'https://huggingface.co/datasets/Hulusiaa/{name}/resolve/{revision}/{filename}'
            if not target.exists():
                with urllib.request.urlopen(url,timeout=120) as response:target.write_bytes(response.read())
            data=target.read_bytes()
            manifest['files'][filename]={'url':url,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}
            if filename.endswith('.jsonl'):
                rows=[json.loads(line) for line in data.decode('utf-8-sig').splitlines() if line.strip()]
                print(name,filename,'rows',len(rows),flush=True)
                if verbose:print('sample',json.dumps(rows[:1],ensure_ascii=False)[:2000],flush=True)
                if 'category' in rows[0]:print('CATEGORIES',Counter(c for r in rows for c in r['category'] if isinstance(r['category'],list)).most_common(15),flush=True)
                if 'messages' in rows[0]:
                    counts=Counter(m['content'] for r in rows for m in r['messages'] if m['role']=='assistant')
                    print('ASSISTANTS unique',len(counts),flush=True)
            elif verbose:print(data.decode('utf-8-sig')[:8000],flush=True)
        (folder/'metadata.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')

if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--verbose',action='store_true')
    download(parser.parse_args().verbose)
