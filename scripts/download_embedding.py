import hashlib
import json

import httpx

from src.config import MODELS

REPOSITORY='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
REVISION='e8f8c211226b894fcb81acc59f3b34ba3efd5f42'


def main(encoder='minilm'):
    repository,revision=REPOSITORY,REVISION
    folder=MODELS/'embedding'
    model_file='onnx/model_quint8_avx2.onnx'
    if encoder=='e5':
        repository='intfloat/multilingual-e5-small';revision='614241f622f53c4eeff9890bdc4f31cfecc418b3'
        folder=MODELS/'embedding-e5';model_file='onnx/model_qint8_avx512_vnni.onnx'
    folder.mkdir(parents=True,exist_ok=True)
    files={'model.onnx':model_file,'tokenizer.json':'tokenizer.json','tokenizer_config.json':'tokenizer_config.json','sentence_bert_config.json':'sentence_bert_config.json','pooling.json':'1_Pooling/config.json'}
    manifest={'repository':repository,'revision':revision,'format':'ONNX int8 CPU','pooling':'attention mask mean + L2 normalization','files':{}}
    with httpx.Client(follow_redirects=True,timeout=180) as client:
        for local,remote in files.items():
            path=folder/local
            if not path.exists():
                temporary=path.with_suffix(path.suffix+'.part')
                size=0
                with client.stream('GET',f'https://huggingface.co/{repository}/resolve/{revision}/{remote}') as response:
                    response.raise_for_status()
                    with temporary.open('wb') as file:
                        for chunk in response.iter_bytes():
                            size+=len(chunk)
                            if size>600_000_000:raise ValueError('Model dosyası sınırı aşıldı.')
                            file.write(chunk)
                temporary.replace(path)
            manifest['files'][local]={'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'bytes':path.stat().st_size}
            print(local,path.stat().st_size,flush=True)
    (folder/'manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')


if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser();parser.add_argument('--encoder',choices=['minilm','e5'],default='minilm')
    main(parser.parse_args().encoder)
