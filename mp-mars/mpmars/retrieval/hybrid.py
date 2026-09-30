"""Combines BM25 (lexical) and the TF-IDF/LSA dense stand-in (semantic) into
one ranked list. Both sub-indices are built once and cached for the process
lifetime - rebuild by calling `reset()` after re-running ingest.py.
"""
from __future__ import annotations

from mpmars.retrieval.bm25_index import BM25Index
from mpmars.retrieval.dense_index import DenseIndex
from mpmars.retrieval.ingest import load_chunks

BM25_WEIGHT = 0.6
DENSE_WEIGHT = 0.4

_bm25: BM25Index | None = None
_dense: DenseIndex | None = None


def _ensure_built() -> None:
    global _bm25, _dense
    if _bm25 is None or _dense is None:
        chunks = load_chunks()
        _bm25 = BM25Index(chunks)
        _dense = DenseIndex(chunks)


def reset() -> None:
    global _bm25, _dense
    _bm25 = None
    _dense = None


def _normalise(results: list[dict]) -> dict[str, float]:
    if not results:
        return {}
    scores = [r["score"] for r in results]
    lo, hi = min(scores), max(scores)
    span = (hi - lo) or 1.0
    return {r["chunk_id"]: (r["score"] - lo) / span for r in results}


def search(query: str, k: int = 5, target: str | None = None, pool: int = 30) -> list[dict]:
    _ensure_built()
    bm25_results = _bm25.search(query, k=pool, target=target)
    dense_results = _dense.search(query, k=pool, target=target)

    by_id = {r["chunk_id"]: r for r in bm25_results}
    for r in dense_results:
        by_id.setdefault(r["chunk_id"], r)

    bm25_norm = _normalise(bm25_results)
    dense_norm = _normalise(dense_results)

    scored = []
    for chunk_id, chunk in by_id.items():
        combined = BM25_WEIGHT * bm25_norm.get(chunk_id, 0.0) + DENSE_WEIGHT * dense_norm.get(chunk_id, 0.0)
        scored.append({**chunk, "score": combined})
    scored.sort(key=lambda r: r["score"], reverse=True)
    return scored[:k]
