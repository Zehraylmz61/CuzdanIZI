"""Çok dilli MiniLM ONNX çıkarımı; API konteynerinde PyTorch gerektirmez."""
import json
from functools import lru_cache
from pathlib import Path

import numpy as np
from sklearn.base import BaseEstimator,TransformerMixin

from src.config import ROOT


@lru_cache(maxsize=2)
def runtime(model_dir):
    import onnxruntime as ort
    from tokenizers import Tokenizer
    folder=ROOT/model_dir
    tokenizer=Tokenizer.from_file(str(folder/'tokenizer.json'))
    config=json.loads((folder/'tokenizer_config.json').read_text(encoding='utf-8'))
    pad=config.get('pad_token','[PAD]')
    if isinstance(pad,dict):pad=pad['content']
    pad_id=tokenizer.token_to_id(pad)
    if pad_id is None:raise ValueError('Tokenizer padding belirteci bulunamadı.')
    tokenizer.enable_padding(pad_id=pad_id,pad_token=pad)
    sentence_config=json.loads((folder/'sentence_bert_config.json').read_text(encoding='utf-8'))
    tokenizer.enable_truncation(max_length=min(128,int(sentence_config.get('max_seq_length',128))))
    options=ort.SessionOptions();options.intra_op_num_threads=4;options.inter_op_num_threads=1
    session=ort.InferenceSession(str(folder/'model.onnx'),sess_options=options,providers=['CPUExecutionProvider'])
    return tokenizer,session


class SentenceEncoder(BaseEstimator,TransformerMixin):
    def __init__(self,model_dir='models/embedding',batch_size=32,prefix=''):
        self.model_dir=model_dir;self.batch_size=batch_size;self.prefix=prefix
    @property
    def vector_key(self):return self.model_dir
    def fit(self,X,y=None):return self
    def transform(self,X):
        values=list(X)
        tokenizer,session=runtime(self.model_dir)
        names={entry.name for entry in session.get_inputs()}
        output=[]
        for offset in range(0,len(values),self.batch_size):
            tokens=tokenizer.encode_batch([self.prefix+str(v).strip() for v in values[offset:offset+self.batch_size]])
            arrays={'input_ids':np.array([t.ids for t in tokens],dtype=np.int64),
                    'attention_mask':np.array([t.attention_mask for t in tokens],dtype=np.int64),
                    'token_type_ids':np.array([t.type_ids for t in tokens],dtype=np.int64)}
            hidden=session.run(None,{name:arrays[name] for name in names})[0]
            if hidden.ndim==3:
                mask=arrays['attention_mask'][...,None]
                vectors=(hidden*mask).sum(axis=1)/np.maximum(mask.sum(axis=1),1)
            else:vectors=hidden
            vectors=vectors/np.maximum(np.linalg.norm(vectors,axis=1,keepdims=True),1e-12)
            output.append(vectors.astype(np.float32))
        return np.concatenate(output) if output else np.empty((0,384),dtype=np.float32)


class HybridEncoder(SentenceEncoder):
    def __init__(self,model_dir='models/embedding-e5',batch_size=32,prefix='query: ',semantic_weight=2):
        super().__init__(model_dir,batch_size,prefix)
        self.semantic_weight=semantic_weight
    @property
    def vector_key(self):return f'hybrid:{self.model_dir}:{self.semantic_weight}'
    def fit(self,X,y=None):
        from src.classification import text_features
        self.lexical_=text_features().fit(X)
        return self
    def transform(self,X):
        from scipy.sparse import csr_matrix,hstack
        values=list(X)
        return hstack([self.lexical_.transform(values),csr_matrix(super().transform(values)*self.semantic_weight)],format='csr')
