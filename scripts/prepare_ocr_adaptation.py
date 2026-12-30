"""Türkçe fiş kırpımlarını kaynak etiketleriyle OCR uyarlamasına hazırlar."""
import argparse
import asyncio
import hashlib
import io
import json
import random
from collections import Counter
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image

from src.config import ROOT, REPORTS
from src.text import normalize

REPO='SCU-CENG/Receipt-Dataset'
COMMIT='f88a3cbf8c04be5e86460b7f19c5e11fa14df305'


async def main(limit):
    folder=ROOT/'data/raw/ocr-adaptation';folder.mkdir(parents=True,exist_ok=True)
    images=folder/'images';images.mkdir(exist_ok=True)
    semaphore=asyncio.Semaphore(10)
    async with httpx.AsyncClient(follow_redirects=True,timeout=60,limits=httpx.Limits(max_connections=12),headers={'User-Agent':'FinTrack-AI-research'}) as client:
        response=await client.get(f'https://api.github.com/repos/{REPO}/git/trees/{COMMIT}',params={'recursive':'1'})
        response.raise_for_status();tree=response.json()
        if tree.get('truncated'):raise ValueError('Kaynak ağacı eksik.')
        files={r['path']:r for r in tree['tree'] if r['type']=='blob'}
        candidates=sorted(p for p in files if p.startswith('OCR Dataset/') and p.endswith('.tif') and p[:-4]+'.gt.txt' in files)
        random.Random(143).shuffle(candidates)
        async def fetch(path):
            for attempt in range(3):
                try:
                    r=await client.get(f'https://raw.githubusercontent.com/{REPO}/{COMMIT}/'+quote(path))
                    r.raise_for_status();return r.content
                except httpx.HTTPError:
                    if attempt==2:raise
                    await asyncio.sleep(1+attempt)
        async def collect(path):
            async with semaphore:
                stem=Path(path).stem
                image_file=images/(stem+'.png');label_file=images/(stem+'.txt')
                if image_file.exists() and label_file.exists():
                    content=image_file.read_bytes();text=label_file.read_text(encoding='utf-8')
                else:
                    raw,text_bytes=await asyncio.gather(fetch(path),fetch(path[:-4]+'.gt.txt'))
                    text=text_bytes.decode('utf-8-sig').strip()
                    with Image.open(io.BytesIO(raw)) as image:
                        if image.width*image.height>2_000_000:raise ValueError('Kırpım çok büyük.')
                        image.convert('RGB').save(image_file)
                    label_file.write_text(text,encoding='utf-8');content=image_file.read_bytes()
                if not 2<=len(text)<=60 or '\n' in text or '\t' in text:return None
                return {'image':str(image_file.relative_to(folder)).replace('\\','/'),'text':text,
                        'source_id':stem,'image_sha256':hashlib.sha256(content).hexdigest(),'text_group':normalize(text),
                        'source_image':path,'source_label':path[:-4]+'.gt.txt','label_provenance':'source_provided_transcript'}
        records=[]
        # Fazladan adaylar, bozuk/uzun/tek karakterli kayıtlar elenince hedefi korur.
        for offset in range(0,min(len(candidates),limit*2),100):
            batch=await asyncio.gather(*(collect(path) for path in candidates[offset:offset+100]))
            records.extend(row for row in batch if row)
            print(f'{len(records)} geçerli kaynak kırpımı hazır',flush=True)
            if len(records)>=limit:break
        records=records[:limit]
        license_text=await fetch('LICENSE');(folder/'LICENSE').write_bytes(license_text)
    # Aynı metin/aynı görüntü bölümler arasında paylaşılmaz.
    unique=[];seen_images=set();groups={}
    for row in records:
        if row['image_sha256'] in seen_images:continue
        seen_images.add(row['image_sha256']);unique.append(row);groups.setdefault(row['text_group'],[]).append(row)
    keys=sorted(groups);random.Random(143).shuffle(keys)
    for i,key in enumerate(keys):
        split='test' if i<len(keys)*.15 else 'validation' if i<len(keys)*.3 else 'train'
        for row in groups[key]:row['split']=split
    for split in ['train','validation','test']:
        (folder/(split+'.jsonl')).write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in unique if row['split']==split),encoding='utf-8')
    manifest={'source':f'https://github.com/{REPO}','commit':COMMIT,'license':'MIT','available_source_pairs':len(candidates),
              'records':len(unique),'split_counts':dict(Counter(r['split'] for r in unique)),'seed':143,
              'split_policy':'Aynı normalize transkript ve aynı görüntü hashı bölümler arasında ayrılır; test eğitim/ayar seçimine girmez.',
              'limitation':'Kaynak OCR kırpımlarında ana fiş/market eşlemesi verilmediğinden market/fiş bazlı bağımsızlık kanıtlanamaz. Bu kaynak etiketli OCR uyarlama pilotudur; kullanıcının kendi fiş seti değildir.',
              'dataset_sha256':hashlib.sha256(json.dumps(unique,sort_keys=True,ensure_ascii=False).encode()).hexdigest()}
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    REPORTS.mkdir(exist_ok=True);(REPORTS/'ocr-adaptation-data.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=False,indent=2))


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--limit',type=int,default=1000)
    args=parser.parse_args()
    if not 100<=args.limit<=5000:parser.error('limit 100–5000 olmalı')
    asyncio.run(main(args.limit))
