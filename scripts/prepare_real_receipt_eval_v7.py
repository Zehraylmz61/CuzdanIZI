"""Reserve source-provided full receipt test photos for an exploratory regression."""
import asyncio
import hashlib
import json
import random
from pathlib import Path
from urllib.parse import quote

import httpx

from src.config import ROOT


async def main():
    raw=ROOT/'data/raw/additional-sources/SCU-CENG--Receipt-Dataset'
    annotations=json.loads((raw/'Receipt Field Dataset/images/test.json').read_text(encoding='utf-8'))
    tree=json.loads((raw/'tree.json').read_text());commit=tree['sha'];files={f['path'] for f in tree['tree'] if f['type']=='blob'}
    cases=list(annotations['images']);random.Random(271).shuffle(cases)
    output=ROOT/'data/raw/real-receipt-eval-v7';output.mkdir(exist_ok=True)
    selected=[]
    async with httpx.AsyncClient(follow_redirects=True,timeout=90) as client:
        async def fetch(path):
            response=await client.get(f'https://raw.githubusercontent.com/SCU-CENG/Receipt-Dataset/{commit}/'+quote(path))
            response.raise_for_status();return response.content
        for batch in range(0,min(90,len(cases)),12):
            candidates=[]
            for row in cases[batch:batch+12]:
                name=Path(row['file_name']).name
                image='Original Image/'+name;label='Infromation Extraction Json/'+Path(name).stem+'.json'
                if image in files and label in files:candidates.append((row,image,label))
            labels=await asyncio.gather(*(fetch(label) for _,image,label in candidates))
            for (row,image,label),content in zip(candidates,labels):
                gold=json.loads(content)
                if len(gold.get('item_list',[]))<2 or not gold.get('total_amount'):continue
                filename=Path(image).name;destination=output/filename
                if not destination.exists():destination.write_bytes(await fetch(image))
                (output/(filename+'.json')).write_bytes(content)
                selected.append({'image':filename,'annotation':filename+'.json','sha256':hashlib.sha256(destination.read_bytes()).hexdigest(),
                                 'source_image_id':row['id'],'items':len(gold.get('item_list',[]))})
                if len(selected)>=6:break
            if len(selected)>=6:break
    if len(selected)<4:raise ValueError('Insufficient full receipt test samples')
    (output/'manifest.json').write_text(json.dumps({'source':'SCU-CENG/Receipt-Dataset','commit':commit,'official_field_split':'test',
        'cases':selected,'limitation':'Exploratory full-receipt regression. SCU OCR crop parent IDs are unavailable; independence from recognition crops cannot be proven.'},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'photos':len(selected),'items':[r['items'] for r in selected]},ensure_ascii=True),flush=True)


if __name__=='__main__':asyncio.run(main())
