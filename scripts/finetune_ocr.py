"""Latin PP-OCRv5'in CTC çıktı katmanını kaynak etiketli Türkçe fişlerle uyarlar.

Görsel omurga ve dizi kodlayıcı sabit tutulur. Tahmin/sözlük eğitimi değildir:
gerçek kırpımların görsel özelliklerinden karakter ağırlıklarına CTC kaybıyla
geri yayılım uygulanır. CPU için özellikler bir kez hesaplanır.
"""
import argparse
import copy
import hashlib
import json
import math
import random
import sys
from datetime import datetime, timezone
from pathlib import Path

import cv2
import numpy as np
import paddle
import yaml

from src.config import ROOT,MODELS,REPORTS
from src.text import normalize


def distance(a,b):
    previous=list(range(len(b)+1))
    for i,x in enumerate(a,1):
        current=[i]
        for j,y in enumerate(b,1):current.append(min(current[-1]+1,previous[j]+1,previous[j-1]+(x!=y)))
        previous=current
    return previous[-1]


def input_image(path):
    image=cv2.imread(str(path))
    if image is None:raise ValueError(f'Görüntü okunamadı: {path}')
    height,width=image.shape[:2]
    target_width=min(960,max(320,int(math.ceil(48*width/height/32))*32))
    resized_width=min(target_width,int(math.ceil(48*width/height)))
    resized=cv2.resize(image,(resized_width,48)).astype('float32').transpose(2,0,1)/127.5-1
    padded=np.zeros((3,48,target_width),dtype='float32');padded[:,:,:resized_width]=resized
    return padded


def batch_features(features):
    length=max(len(f) for f in features);dimension=features[0].shape[1]
    result=np.zeros((len(features),length,dimension),dtype='float32')
    for i,feature in enumerate(features):result[i,:len(feature)]=feature
    return paddle.to_tensor(result),paddle.to_tensor([len(f) for f in features],dtype='int64')


def evaluate(head,records,features,characters,batch_size=32):
    head.eval();predictions=[]
    with paddle.no_grad():
        for offset in range(0,len(records),batch_size):
            rows=records[offset:offset+batch_size]
            inputs,lengths=batch_features([features[r['image']] for r in rows])
            probabilities=head(inputs).numpy()
            for row,probability,length in zip(rows,probabilities,lengths.numpy()):
                indices=probability[:length].argmax(axis=-1)
                selected=[int(x) for i,x in enumerate(indices) if x!=0 and (i==0 or x!=indices[i-1])]
                predictions.append({'image':row['image'],'truth':row['text'],'prediction':''.join(characters[x] for x in selected)})
    char_count=sum(len(r['truth']) for r in predictions);word_count=sum(len(r['truth'].split()) for r in predictions)
    return {'samples':len(predictions),'accuracy':sum(r['truth']==r['prediction'] for r in predictions)/len(predictions),
            'cer':sum(distance(r['truth'],r['prediction']) for r in predictions)/max(1,char_count),
            'wer':sum(distance(r['truth'].split(),r['prediction'].split()) for r in predictions)/max(1,word_count)},predictions


class InferenceModel(paddle.nn.Layer):
    def __init__(self,model):
        super().__init__();self.backbone=model.backbone;self.encoder=model.head.ctc_encoder;self.head=model.head.ctc_head

    def forward(self,x):return self.head(self.encoder(self.backbone(x)))


def main(epochs,learning_rate,source_dir=None,output_dir=None,init_checkpoint=None):
    folder=ROOT/output_dir if output_dir else MODELS/'ocr-adaptation';folder.mkdir(parents=True,exist_ok=True)
    vendor=MODELS/'ocr-adaptation/vendor'
    sys.path.insert(0,str(vendor))
    from ppocr.modeling.architectures import build_model
    source=ROOT/source_dir if source_dir else ROOT/'data/raw/ocr-adaptation'
    manifest=json.loads((source/'manifest.json').read_text(encoding='utf-8'))
    dictionary=(vendor/'ppocr/utils/dict/ppocrv5_latin_dict.txt').read_text(encoding='utf-8').splitlines()
    characters=['blank']+dictionary+[' '];character_ids={c:i for i,c in enumerate(characters) if i}
    rows={};unsupported=[]
    for split in ['train','validation','test']:
        candidates=[json.loads(line) for line in (source/(split+'.jsonl')).read_text(encoding='utf-8').splitlines()]
        rows[split]=[]
        for row in candidates:
            if all(c in character_ids for c in row['text']):rows[split].append(row)
            else:unsupported.append({'image':row['image'],'characters':sorted(set(c for c in row['text'] if c not in character_ids))})
    if min(map(len,rows.values()))<20:raise ValueError('Her bölümde en az 20 geçerli kaynak etiketi gerekli.')
    for a,b in [('train','validation'),('train','test'),('validation','test')]:
        for key in ['image_sha256','text_group']:
            if {r[key] for r in rows[a]} & {r[key] for r in rows[b]}:raise ValueError('Eğitim/değerlendirme sızıntısı.')
    random.seed(143);np.random.seed(143);paddle.seed(143);paddle.set_device('cpu');cv2.setNumThreads(2)
    config=yaml.safe_load((vendor/'configs/rec/PP-OCRv5/multi_language/latin_PP-OCRv5_mobile_rec.yml').read_text())
    architecture=copy.deepcopy(config['Architecture'])
    architecture['Head']['out_channels_list']={'CTCLabelDecode':len(characters),'NRTRLabelDecode':len(characters)+3}
    model=build_model(architecture)
    initial=ROOT/init_checkpoint if init_checkpoint else MODELS/'ocr-adaptation/latin_pretrained.pdparams'
    pretrained=paddle.load(str(initial))
    if set(pretrained)!=set(model.state_dict()) or any(list(pretrained[k].shape)!=list(v.shape) for k,v in model.state_dict().items()):
        raise ValueError('Başlangıç ağırlığı/mimari uyuşmuyor; rastgele ağırlıklarla devam edilmez.')
    model.set_state_dict(pretrained);model.eval()
    for parameter in model.parameters():parameter.stop_gradient=True
    head=model.head.ctc_head
    for parameter in head.parameters():parameter.stop_gradient=False
    all_rows=sum(rows.values(),[]);features={}
    cache=folder/'features.npz';cache_manifest=folder/'features-manifest.json'
    cache_key=hashlib.sha256((manifest['dataset_sha256']+hashlib.sha256(initial.read_bytes()).hexdigest()+'bgr48-width320-960-v1').encode()).hexdigest()
    if cache.exists() and cache_manifest.exists() and json.loads(cache_manifest.read_text())['key']==cache_key:
        with np.load(cache) as cached:
            features={row['image']:cached[str(i)] for i,row in enumerate(all_rows)}
        print('Sabit görsel özellikler önbellekten yüklendi.',flush=True)
    else:
        with paddle.no_grad():
            for i,row in enumerate(all_rows):
                image=source/row['image']
                if hashlib.sha256(image.read_bytes()).hexdigest()!=row['image_sha256']:raise ValueError('Görüntü hashı değişmiş.')
                tensor=paddle.to_tensor(input_image(image)[None])
                features[row['image']]=model.head.ctc_encoder(model.backbone(tensor)).numpy()[0]
                if (i+1)%50==0:print(f'Görsel özellik çıkarımı: {i+1}/{len(all_rows)}',flush=True)
        np.savez_compressed(cache,**{str(i):features[row['image']] for i,row in enumerate(all_rows)})
        cache_manifest.write_text(json.dumps({'key':cache_key,'samples':len(all_rows)}))
    # Reject structurally impossible source labels before any CTC update.
    for split in rows:
        valid=[]
        for row in rows[split]:
            required=len(row['text'])+sum(a==b for a,b in zip(row['text'],row['text'][1:]))
            if required<=len(features[row['image']]):valid.append(row)
            else:unsupported.append({'image':row['image'],'reason':'ctc_sequence_too_short'})
        rows[split]=valid
    baseline_validation,_=evaluate(head,rows['validation'],features,characters)
    legacy_validation=[r for r in rows['validation'] if r.get('legacy_split')=='validation']
    scu_validation=[r for r in rows['validation'] if r.get('source')=='SCU-CENG/Receipt-Dataset']
    guard_sets={name:subset for name,subset in [('legacy',legacy_validation),('scu',scu_validation)] if len(subset)>=20}
    baseline_guards={name:evaluate(head,subset,features,characters)[0] for name,subset in guard_sets.items()}
    baseline_test,base_predictions=evaluate(head,rows['test'],features,characters)
    print(json.dumps({'baseline_validation':baseline_validation,'baseline_test':baseline_test}),flush=True)
    initial_head=[p.numpy().copy() for p in head.parameters()]
    optimizer=paddle.optimizer.Adam(learning_rate=learning_rate,parameters=head.parameters(),grad_clip=paddle.nn.ClipGradByGlobalNorm(5))
    loss_fn=paddle.nn.CTCLoss(blank=0,reduction='mean');history=[];best=None;best_weights=None
    for epoch in range(1,epochs+1):
        head.train();training=list(rows['train']);random.Random(143+epoch).shuffle(training);losses=[]
        for offset in range(0,len(training),32):
            batch=training[offset:offset+32]
            inputs,input_lengths=batch_features([features[r['image']] for r in batch])
            targets=[[character_ids[c] for c in r['text']] for r in batch];max_length=max(map(len,targets))
            labels=np.zeros((len(batch),max_length),dtype='int32')
            for i,target in enumerate(targets):labels[i,:len(target)]=target
            logits=head(inputs)
            loss=loss_fn(paddle.nn.functional.log_softmax(logits,axis=-1).transpose([1,0,2]),paddle.to_tensor(labels),input_lengths,paddle.to_tensor([len(t) for t in targets],dtype='int64'))
            if not np.isfinite(float(loss)):raise ValueError('Sonlu olmayan CTC kaybı.')
            loss.backward();optimizer.step();optimizer.clear_grad();losses.append(float(loss))
        validation,_=evaluate(head,rows['validation'],features,characters)
        guards={name:evaluate(head,subset,features,characters)[0] for name,subset in guard_sets.items()}
        guard_pass=all(guards[name]['cer']<=baseline_guards[name]['cer']+(.005 if name=='legacy' else .002) for name in guards)
        record={'epoch':epoch,'train_ctc_loss':float(np.mean(losses)),'validation':validation,
                'validation_guards':guards,'guard_pass':guard_pass};history.append(record)
        print(json.dumps(record),flush=True)
        if best is None or (not guard_pass,validation['cer'],-validation['accuracy'])<(not best.get('guard_pass',True),best['validation']['cer'],-best['validation']['accuracy']):
            best=record;best_weights={k:v.numpy().copy() for k,v in head.state_dict().items()}
    head.set_state_dict({k:paddle.to_tensor(v) for k,v in best_weights.items()});head.eval()
    adapted_test,adapted_predictions=evaluate(head,rows['test'],features,characters)
    changed=sum(int(np.count_nonzero(p.numpy()!=original)) for p,original in zip(head.parameters(),initial_head))
    if not changed:raise ValueError('Ağırlıklar değişmedi; fine-tuning tamamlanmış sayılamaz.')
    paddle.save(model.state_dict(),str(folder/'best.pdparams'))
    model.eval();inference=InferenceModel(model);inference.eval()
    export_dir=folder/'inference';export_dir.mkdir(exist_ok=True)
    static=paddle.jit.to_static(inference,input_spec=[paddle.static.InputSpec(shape=[None,3,48,None],dtype='float32',name='x')],full_graph=True)
    paddle.jit.save(static,str(export_dir/'inference'))
    base_yaml=Path('/home/fintrack/.paddlex/official_models/latin_PP-OCRv5_mobile_rec/inference.yml')
    if not base_yaml.exists():raise ValueError('Temel modelin inference.yml dosyası bulunamadı.')
    (export_dir/'inference.yml').write_bytes(base_yaml.read_bytes())
    accepted=best.get('guard_pass',True) and best['validation']['cer']<baseline_validation['cer'] and best['validation']['accuracy']>=baseline_validation['accuracy']-.01
    deployment={'accepted':accepted,'criterion':'Yalnız validation CER iyileşmesi ve accuracy kaybının <=0.01 olması; test seçimde kullanılmaz.',
                'best_epoch':best['epoch'],'baseline_validation':baseline_validation,'adapted_validation':best['validation'],
                'model_sha256':hashlib.sha256((folder/'best.pdparams').read_bytes()).hexdigest(),
                'initial_checkpoint':str(initial.relative_to(ROOT)),'initial_sha256':hashlib.sha256(initial.read_bytes()).hexdigest(),
                'baseline_validation_guards':baseline_guards,'adapted_validation_guards':best.get('validation_guards',{})}
    (folder/'deployment.json').write_text(json.dumps(deployment,ensure_ascii=False,indent=2),encoding='utf-8')
    report={'created_at':datetime.now(timezone.utc).isoformat(),'status':'completed','base_model':'latin_PP-OCRv5_mobile_rec',
            'method':'Supervised CTC fine-tuning of character output head; visual backbone and sequence encoder frozen',
            'device':'cpu','epochs':epochs,'learning_rate':learning_rate,'best_epoch':best['epoch'],
            'trainable_parameters':sum(int(np.prod(p.shape)) for p in head.parameters()),'changed_parameter_values':changed,
            'split_counts':{s:len(r) for s,r in rows.items()},'unsupported_labels':unsupported,'data':manifest,
            'selection':'validation CER, then accuracy; test excluded from training and selection',
            'baseline_validation':baseline_validation,'adapted_validation':best['validation'],
            'baseline_test':baseline_test,'adapted_test':adapted_test,'history':history,'deployment':deployment,
            'limitation':manifest['limitation']+' CER/WER ve accuracy kırpım tanıma metrikleridir; tam fiş okuma veya ürün kategorisi başarısı değildir.'}
    REPORTS.mkdir(exist_ok=True)
    report_path=REPORTS/('ocr-finetuning-v7.json' if output_dir else 'ocr-finetuning.json')
    report_path.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    (folder/'test-predictions.json').write_text(json.dumps({'baseline':base_predictions,'adapted':adapted_predictions},ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({k:report[k] for k in ['baseline_test','adapted_test','deployment','changed_parameter_values']},ensure_ascii=False,indent=2),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--epochs',type=int,default=8);parser.add_argument('--lr',type=float,default=.0003)
    parser.add_argument('--source-dir');parser.add_argument('--output-dir');parser.add_argument('--init-checkpoint')
    args=parser.parse_args()
    if not 1<=args.epochs<=50 or not 0<args.lr<=.01:parser.error('epochs 1–50, lr 0–0.01 aralığında olmalı')
    main(args.epochs,args.lr,args.source_dir,args.output_dir,args.init_checkpoint)
