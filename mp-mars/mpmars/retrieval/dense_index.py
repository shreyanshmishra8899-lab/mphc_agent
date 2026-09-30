"""Lightweight "semantic" retrieval over corpus/processed/*.jsonl.

There is no local embedding model available offline (only qwen2.5:7b-instruct
is pulled via Ollama, and this machine's bandwidth makes pulling a dedicated
embedding model impractical). As a stand-in, this builds a TF-IDF + Truncated
SVD (LSA) space with scikit-learn, which still catches synonym/paraphrase
matches that pure BM25 token overlap misses. Swap this module for real
embeddings (e.g. after `ollama pull nomic-embed-text`) by replacing `_vectorize`
- the `search()` interface is identical to BM25Index.search().
"""
from __future__ import annotations

import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.decomposition import TruncatedSVD

from mpmars.retrieval.ingest import load_chunks
from mpmars.retrieval.bm25_index import _matches_target

SVD_COMPONENTS = 128


class DenseIndex:
    def __init__(self, chunks: list[dict] | None = None):
        self.chunks = chunks if chunks is not None else load_chunks()
        texts = [c["text"] for c in self.chunks]
        if not texts:
            self._vectorizer = None
            self._svd = None
            self._matrix = None
            return
        self._vectorizer = TfidfVectorizer(max_features=20000, ngram_range=(1, 2))
        tfidf = self._vectorizer.fit_transform(texts)
        n_components = min(SVD_COMPONENTS, max(2, min(tfidf.shape) - 1))
        self._svd = TruncatedSVD(n_components=n_components, random_state=0)
        self._matrix = self._svd.fit_transform(tfidf)
        norms = np.linalg.norm(self._matrix, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        self._matrix = self._matrix / norms

    def search(self, query: str, k: int = 5, target: str | None = None) -> list[dict]:
        if self._vectorizer is None:
            return []
        q_tfidf = self._vectorizer.transform([query])
        q_vec = self._svd.transform(q_tfidf)
        norm = np.linalg.norm(q_vec)
        if norm > 0:
            q_vec = q_vec / norm
        scores = (self._matrix @ q_vec.T).ravel()
        ranked = np.argsort(-scores)
        results = []
        for i in ranked:
            chunk = self.chunks[i]
            if target and not _matches_target(chunk, target):
                continue
            score = float(scores[i])
            if score <= 0:
                continue
            results.append({**chunk, "score": score})
            if len(results) >= k:
                break
        return results
