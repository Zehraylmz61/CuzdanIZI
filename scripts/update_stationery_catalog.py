"""Apply the explicit stationery taxonomy to editable seed dictionaries."""
import json
from src.config import ROOT

def main():
    move={'data/catalog.json':{'okul defteri','kurşun kalem','silgi kırtasiye','okul çantası','boya kalemi','hesap makinesi','stationery notebook'},
          'data/product_aliases.json':{'defter','kalem','silgi','kırtasiye','okul çantası','boya kalemi','hesap makinesi'}}
    extra={'data/catalog.json':['sticker etiket','sıvı yapıştırıcı','bant yapıştırıcı','resim kağıdı','cetvel','makas','kalemlik','fosforlu kalem','zımba','dosya'],
           'data/product_aliases.json':['sticker','etiket','sıvı yapıştırıcı','yapıştırıcı','sıvı yapışt','sivi yapist','stick çift taraflı','çift taraflı bant','cetvel','makas','kalemlik','zımba','dosya','kırtasiye malzemesi']}
    for filename,terms in move.items():
        path=ROOT/filename;data=json.loads(path.read_text(encoding='utf-8'))
        moved=[v for v in data['Eğitim'] if v in terms]
        data['Eğitim']=[v for v in data['Eğitim'] if v not in terms]
        data['Kırtasiye']=list(dict.fromkeys(data.get('Kırtasiye',[])+moved+extra[filename]))
        path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

if __name__=='__main__':main()
