"""Sabit resmî PaddleOCR kaynağını ve Latin başlangıç ağırlıklarını indirir."""
import hashlib
import io
import json
import tarfile

import httpx

from src.config import MODELS


def main():
    folder=MODELS/'ocr-adaptation';folder.mkdir(parents=True,exist_ok=True)
    with httpx.Client(follow_redirects=True,timeout=180) as client:
        source=folder/'vendor'
        if not (source/'ppocr').exists():
            r=client.get('https://api.github.com/repos/PaddlePaddle/PaddleOCR/commits/v3.3.2');r.raise_for_status();commit=r.json()['sha']
            r=client.get(f'https://codeload.github.com/PaddlePaddle/PaddleOCR/tar.gz/{commit}');r.raise_for_status()
            source.mkdir(exist_ok=True)
            with tarfile.open(fileobj=io.BytesIO(r.content),mode='r:gz') as archive:
                for member in archive.getmembers():
                    parts=member.name.split('/')[1:]
                    if not parts or parts[0] not in {'ppocr','tools','configs','LICENSE'} or not member.isfile():continue
                    target=source.joinpath(*parts).resolve()
                    if not target.is_relative_to(source.resolve()):raise ValueError('Güvensiz arşiv yolu.')
                    target.parent.mkdir(parents=True,exist_ok=True);target.write_bytes(archive.extractfile(member).read())
            (folder/'source.json').write_text(json.dumps({'repository':'PaddlePaddle/PaddleOCR','tag':'v3.3.2','commit':commit,'archive_sha256':hashlib.sha256(r.content).hexdigest()},indent=2),encoding='utf-8')
        weights=folder/'latin_pretrained.pdparams'
        if not weights.exists():
            r=client.get('https://paddle-model-ecology.bj.bcebos.com/paddlex/official_pretrained_model/latin_PP-OCRv5_mobile_rec_pretrained.pdparams');r.raise_for_status();weights.write_bytes(r.content)
        print(json.dumps({'source':str(source),'weights':str(weights),'weights_sha256':hashlib.sha256(weights.read_bytes()).hexdigest()}))


if __name__=='__main__':main()
