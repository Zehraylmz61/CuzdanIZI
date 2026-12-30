import re
from functools import lru_cache

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

from src.config import ROOT
from src.store import connect
from src.text import normalize


def chunks(text, size=900, overlap=120):
    text = text.strip()
    step = size - overlap
    return [text[i:i+size] for i in range(0, len(text), step) if text[i:i+size].strip()]


def knowledge():
    corpus = []
    for path in sorted((ROOT / "data/knowledge").glob("*.md")):
        for i, section in enumerate(re.split(r"\n(?=# )", path.read_text(encoding="utf-8"))):
            for j, text in enumerate(chunks(section)):
                corpus.append({"id": f"kb:{path.stem}:{i}:{j}", "title": section.splitlines()[0].lstrip("# "), "text": text, "kind": "knowledge"})
    return corpus


@lru_cache(maxsize=1)
def embedder(model_name):
    from sentence_transformers import SentenceTransformer
    return SentenceTransformer(model_name)


def retrieve(question, k=4, backend="tfidf", corpus=None,user_id=None):
    import os
    if corpus is None:
        corpus = knowledge()
        with connect() as db:
            for row in db.execute("SELECT id, merchant, date, text FROM documents WHERE user_id IS ?",(user_id,)):
                for i, text in enumerate(chunks(row["text"])):
                    corpus.append({"id": f"doc:{row['id']}:{i}", "document_id": row["id"], "title": f"{row['merchant']} · {row['date']}", "text": text, "kind": "document"})
    if not corpus:
        return []
    texts = [c["text"] for c in corpus]
    if backend == "semantic":
        model = embedder(os.getenv("EMBEDDING_MODEL", "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"))
        vectors = model.encode(texts, normalize_embeddings=True)
        scores = vectors @ model.encode([question], normalize_embeddings=True)[0]
    elif backend == "tfidf":
        vectorizer = TfidfVectorizer(preprocessor=normalize, analyzer="char_wb", ngram_range=(3, 5))
        matrix = vectorizer.fit_transform(texts)
        scores = cosine_similarity(vectorizer.transform([question]), matrix)[0]
    else:
        raise ValueError("RAG_BACKEND tfidf veya semantic olmalı.")
    indices = np.argsort(-scores)[:k]
    return [{**corpus[i], "score": round(float(scores[i]), 4)} for i in indices if scores[i] > .03]
