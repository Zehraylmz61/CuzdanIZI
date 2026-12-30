"""CORD-v2 kartı ve birkaç gerçek etiket örneğini inceler; model eğitmez."""
import json
from collections import Counter
from html.parser import HTMLParser

import httpx

from src.config import ROOT,REPORTS

DATASET='naver-clova-ix/cord-v2'


class DatasetPreview(HTMLParser):
    def __init__(self):
        super().__init__();self.data=None

    def handle_starttag(self,tag,attrs):
        for key,value in attrs:
            if key=='data-props' and value and 'DatasetAndSampleData' in value:
                self.data=self.find_preview(json.loads(value))

    @classmethod
    def find_preview(cls,value):
        if isinstance(value,dict):
            if value.get('kind')=='DatasetAndSampleData':return value
            for child in value.values():
                found=cls.find_preview(child)
                if found:return found
        elif isinstance(value,list):
            for child in value:
                found=cls.find_preview(child)
                if found:return found
        return None


def mapped_role(category):
    if category.startswith(('menu.','void_menu.')):return 'product' if category.startswith('menu.') else 'void_product'
    if 'discount' in category:return 'discount'
    if 'tax' in category:return 'tax'
    if any(k in category for k in ['cashprice','creditcardprice','emoneyprice','changeprice']):return 'payment'
    if 'subtotal' in category:return 'subtotal'
    if category=='total.total_price':return 'total'
    return 'other'


def main():
    folder=ROOT/'data/raw/cord-v2';folder.mkdir(parents=True,exist_ok=True)
    examples=[];counts=Counter();splits={}
    with httpx.Client(follow_redirects=True,timeout=60) as client:
        result=client.get(f'https://huggingface.co/api/datasets/{DATASET}');result.raise_for_status()
        metadata=result.json();revision=metadata.get('sha')
        for split in ['train']:
            # Veri görüntüleyicisinin /rows servisi zaman zaman 500 döndürüyor.
            # Aynı resmî sayfanın sunucuda oluşturduğu önizleme etiketlerini oku.
            response=client.get(f'https://huggingface.co/datasets/{DATASET}')
            response.raise_for_status();parser=DatasetPreview();parser.feed(response.text)
            if not parser.data:raise ValueError('Hugging Face veri önizlemesi bulunamadı.')
            sample=parser.data['sampleData']
            if sample.get('split')!=split:raise ValueError(f'İstenen veri bölümü alınamadı: {split}')
            payload=sample['sampleData']
            splits.update({s['name']:s['numRows'] for s in parser.data['splitsData']['splitInfos']})
            for row in payload['rows'][:5]:
                truth=json.loads(row['cells']['ground_truth']['value'])
                lines=[]
                for annotation in truth.get('valid_line',[]):
                    category=annotation['category'];counts[category]+=1
                    lines.append({'text':' '.join(w['text'] for w in annotation['words']),'source_category':category,'role':mapped_role(category),'group_id':annotation.get('group_id'),'words':annotation['words']})
                examples.append({'split':split,'row_index':row['rowIdx'],'gt_parse':truth.get('gt_parse'),'lines':lines})
    report={'dataset':DATASET,'url':f'https://huggingface.co/datasets/{DATASET}','revision':revision,'license':'CC-BY-4.0','language':'Indonesian receipts','split_sizes':splits,'inspected_documents':len(examples),'inspected_splits':['train'],'sample_categories':dict(counts),
            'use':'Ürün/toplam/indirim/ödeme alanlarını ayıran post-OCR belge ayrıştırma araştırması. Türkçe ürün kategorisi veya market kısaltması eğitimi değildir.','limitations':'Bu komut örnek incelemesidir; CORD ile OCR veya ayrıştırıcı modeli eğitildiği iddia edilmez. Görüntüler indirilmedi.'}
    (folder/'examples.json').write_text(json.dumps(examples,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'inspection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    REPORTS.mkdir(exist_ok=True);(REPORTS/'cord-inspection.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
