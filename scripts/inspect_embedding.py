import httpx

if __name__=='__main__':
    ref='sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
    r=httpx.get(f'https://huggingface.co/api/models/{ref}',follow_redirects=True,timeout=45);r.raise_for_status()
    print('commit',r.json().get('sha'))
    print([x['rfilename'] for x in r.json()['siblings'] if 'onnx/' in x['rfilename'] or x['rfilename'] in ['tokenizer.json','sentence_bert_config.json']])
