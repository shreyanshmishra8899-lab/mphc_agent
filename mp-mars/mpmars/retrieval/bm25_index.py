"""Lexical retrieval over corpus/processed/*.jsonl using BM25."""
from __future__ import annotations

import re

from rank_bm25 import BM25Okapi

from mpmars.retrieval.ingest import load_chunks

_TOKEN_RE = re.compile(r"[a-zA-Z]+|[0-9]+[A-Z]*")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


class BM25Index:
    def __init__(self, chunks: list[dict] | None = None):
        self.chunks = chunks if chunks is not None else load_chunks()
        self._tokenized = [tokenize(c["text"]) for c in self.chunks]
        self._bm25 = BM25Okapi(self._tokenized) if self._tokenized else None

    def search(self, query: str, k: int = 5, target: str | None = None) -> list[dict]:
        if not self._bm25:
            return []
        scores = self._bm25.get_scores(tokenize(query))
        ranked = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
        results = []
        for i in ranked:
            chunk = self.chunks[i]
            if target and not _matches_target(chunk, target):
                continue
            if scores[i] <= 0:
                continue
            results.append({**chunk, "score": float(scores[i])})
            if len(results) >= k:
                break
        return results


def _matches_target(chunk: dict, target: str) -> bool:
    role = chunk.get("rhetorical_role", "")
    if target == "judgment":
        return role not in ("statute", "rule")
    if target == "statute":
        return role == "statute"
    if target == "rules":
        return role == "rule"
    return True
