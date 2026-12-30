"""Prepare real SCU + Latin-compatible CORU OCR crops in an isolated corpus."""
import argparse
import asyncio
import hashlib
import io
import json
import random
import re
import zipfile
from collections import Counter,defaultdict
from pathlib import Path
from urllib.parse import quote

import httpx
from PIL import Image

from src.config import ROOT,MODELS,REPORTS
from src.text import normalize

RANK={'train':0,'validation':1,'test':2}


async def main(scu_limit,coru_limit):
    folder=ROOT/'data/raw/receipt-training-v7';folder.mkdir(parents=True,exist_ok=True)
    for name in ['scu','coru']:(folder/name).mkdir(exist_ok=True)
    dictionary=(MODELS/'ocr-adaptation/vendor/ppocr/utils/dict/ppocrv5_latin_dict.txt').read_text(encoding='utf-8').splitlines()
    supported=set(dictionary+[' ']);audit=Counter();records=[]
    old=ROOT/'data/raw/ocr-adaptation'
    for split in RANK:
        for line in (old/(split+'.jsonl')).read_text(encoding='utf-8').splitlines():
            row=json.loads(line)
            destination=folder/'scu'/Path(row['image']).name
            if not destination.exists():destination.write_bytes((old/row['image']).read_bytes())
            records.append({**row,'image':destination.relative_to(folder).as_posix(),'split':split,
                            'source':'SCU-CENG/Receipt-Dataset','legacy_split':split})
    legacy_locks={r['text_group']:r['split'] for r in records};old_ids={r['source_id'] for r in records}
    tree=json.loads((ROOT/'data/raw/additional-sources/SCU-CENG--Receipt-Dataset/tree.json').read_text())
    files={r['path']:r for r in tree['tree'] if r['type']=='blob'};commit=tree['sha']
    candidates=sorted(p for p in files if p.startswith('OCR Dataset/') and p.endswith('.tif') and p[:-4]+'.gt.txt' in files and Path(p).stem not in old_ids)
    random.Random(143).shuffle(candidates);semaphore=asyncio.Semaphore(12)
    async with httpx.AsyncClient(follow_redirects=True,timeout=90,limits=httpx.Limits(max_connections=14)) as client:
        async def fetch(path):
            for attempt in range(4):
                try:
                    response=await client.get(f'https://raw.githubusercontent.com/SCU-CENG/Receipt-Dataset/{commit}/'+quote(path))
                    response.raise_for_status();return response.content
                except httpx.HTTPError:
                    if attempt==3:raise
                    await asyncio.sleep(1+attempt)
        async def collect(path):
            async with semaphore:
                stem=Path(path).stem;image_path=folder/'scu'/(stem+'.png');label_path=folder/'scu'/(stem+'.txt')
                if label_path.exists():text=label_path.read_text(encoding='utf-8')
                else:
                    text=(await fetch(path[:-4]+'.gt.txt')).decode('utf-8-sig').strip();label_path.write_text(text,encoding='utf-8')
                if not 2<=len(text)<=96 or any(c not in supported for c in text):audit['scu_unsupported_or_invalid']+=1;return None
                if not image_path.exists():
                    with Image.open(io.BytesIO(await fetch(path))) as image:
                        if image.width*image.height>3_000_000:audit['scu_oversized']+=1;return None
                        image.convert('RGB').save(image_path)
                group=normalize(text)
                split=legacy_locks.get(group)
                if split is None:
                    bucket=int(hashlib.sha256(('scu-v7:'+group).encode()).hexdigest()[:8],16)%100
                    split='test' if bucket<15 else 'validation' if bucket<30 else 'train'
                return {'image':image_path.relative_to(folder).as_posix(),'text':text,'source_id':stem,
                        'image_sha256':hashlib.sha256(image_path.read_bytes()).hexdigest(),'text_group':group,'split':split,
                        'source':'SCU-CENG/Receipt-Dataset','source_image':path,'source_label':path[:-4]+'.gt.txt',
                        'label_provenance':'source_provided_transcript'}
        for offset in range(0,len(candidates),100):
            if len(records)>=scu_limit:break
            batch=await asyncio.gather(*(collect(p) for p in candidates[offset:offset+100]))
            records.extend(r for r in batch if r)
            print(f'SCU source crops: {len(records)}/{scu_limit}',flush=True)
    records=records[:scu_limit]
    scu_texts={r['text_group'] for r in records}
    parent_splits={};coru_candidates=[];coru_folder=ROOT/'data/raw/additional-sources/Timokerr--CORU'
    for archive_name,split in [('train.zip','train'),('val.zip','validation'),('test.zip','test')]:
        with zipfile.ZipFile(coru_folder/'OCR'/archive_name) as archive:
            available=set(archive.namelist())
            for name in sorted(available):
                if not name.endswith('.txt'):continue
                stem=Path(name).stem;match=re.match(r'^([a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12})(?:_|$)',stem,re.I)
                if not match:audit['coru_non_receipt_identifier']+=1;continue
                parent=match[1].lower();parent_splits[parent]=max(parent_splits.get(parent,'train'),split,key=lambda s:RANK[s])
                try:tokens=json.loads(archive.read(name).decode('utf-8-sig'))
                except (ValueError,UnicodeError):audit['coru_invalid_label']+=1;continue
                if not isinstance(tokens,list) or not all(isinstance(t,str) for t in tokens):audit['coru_invalid_label']+=1;continue
                text=' '.join(t.strip() for t in tokens if t.strip())
                if not 2<=len(text)<=96 or any(c not in supported for c in text) or '<' in text:
                    audit['coru_non_latin_or_invalid']+=1;continue
                if normalize(text) in scu_texts:audit['coru_transcript_overlaps_scu']+=1;continue
                image_name=next((name[:-4]+ext for ext in ['.jpg','.png','.jpeg'] if name[:-4]+ext in available),None)
                if not image_name:audit['coru_missing_image']+=1;continue
                coru_candidates.append({'archive':archive_name,'source_image':image_name,'source_label':name,
                                        'parent_id':parent,'text':text,'text_group':normalize(text)})
    groups=defaultdict(set)
    for row in coru_candidates:
        row['split']=parent_splits[row['parent_id']];groups[row['text_group']].add(row['split'])
    candidates=[r for r in coru_candidates if len(groups[r['text_group']])==1]
    audit['coru_cross_split_repeated_transcripts']=len(coru_candidates)-len(candidates)
    # Source splits have crops of the same receipt in multiple partitions;
    # the strictest parent split wins. Shared transcript labels are excluded.
    chosen=[];rng=random.Random(143)
    for split,ratio in [('train',.7),('validation',.15),('test',.15)]:
        subset=[r for r in candidates if r['split']==split];rng.shuffle(subset)
        chosen.extend(subset[:round(coru_limit*ratio)])
    archives={name:zipfile.ZipFile(coru_folder/'OCR'/name) for name in ['train.zip','val.zip','test.zip']}
    try:
        for row in chosen:
            raw=archives[row['archive']].read(row['source_image'])
            digest=hashlib.sha256(raw).hexdigest();path=folder/'coru'/(digest+'.png')
            with Image.open(io.BytesIO(raw)) as image:
                if image.width*image.height>3_000_000:audit['coru_oversized']+=1;continue
                image.convert('RGB').save(path)
            records.append({**row,'source':'Timokerr/CORU','image':path.relative_to(folder).as_posix(),
                            'image_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'label_provenance':'source_provided_word_tokens_joined_with_spaces'})
    finally:
        for archive in archives.values():archive.close()
    # Exclude image duplicates; never let an old trained crop become a new test.
    by_hash={};clean=[]
    for row in records:
        if row['image_sha256'] in by_hash:
            audit['duplicate_images']+=1;continue
        by_hash[row['image_sha256']]=row;clean.append(row)
    for a,b in [('train','validation'),('train','test'),('validation','test')]:
        for key in ['image_sha256','text_group']:
            if {r[key] for r in clean if r['split']==a}&{r[key] for r in clean if r['split']==b}:raise ValueError('OCR split leakage: '+key)
        if {r.get('parent_id') for r in clean if r['split']==a and r.get('parent_id')}&{r.get('parent_id') for r in clean if r['split']==b and r.get('parent_id')}:raise ValueError('CORU parent receipt leakage')
    for split in RANK:
        (folder/(split+'.jsonl')).write_text(''.join(json.dumps(r,ensure_ascii=False)+'\n' for r in clean if r['split']==split),encoding='utf-8')
    manifest={'sources':{'SCU-CENG/Receipt-Dataset':commit,'Timokerr/CORU':json.loads((coru_folder/'metadata.json').read_text())['sha']},
              'license':'MIT','records':len(clean),'split_counts':dict(Counter(r['split'] for r in clean)),
              'source_split_counts':{s:dict(Counter(r['split'] for r in clean if r['source']==s)) for s in sorted({r['source'] for r in clean})},
              'legacy_split_counts':dict(Counter(r['legacy_split'] for r in clean if r.get('legacy_split'))),'audit':dict(audit),
              'dataset_sha256':hashlib.sha256(json.dumps(clean,ensure_ascii=False,sort_keys=True).encode()).hexdigest(),
              'limitation':'SCU crop-to-parent mapping is unavailable, so SCU market/receipt independence is not established. Old crop/text splits retained. CORU is Latin-compatible only; MRZ/non-receipt file IDs excluded, upstream parent receipt holdouts promoted, repeated cross-split transcripts excluded. Recognition crop metrics do not measure full receipt extraction.'}
    (folder/'manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    (REPORTS/'receipt-training-v7-data.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(manifest,ensure_ascii=True,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--scu-limit',type=int,default=5000);parser.add_argument('--coru-limit',type=int,default=1000)
    args=parser.parse_args();asyncio.run(main(args.scu_limit,args.coru_limit))
