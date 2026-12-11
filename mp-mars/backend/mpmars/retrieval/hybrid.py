"""Combines BM25 (lexical) and the TF-IDF/LSA dense stand-in (semantic) into
one ranked list. Both sub-indices are built once and cached for the process
lifetime - rebuild by calling `reset()` after re-running ingest.py.
"""
from __future__ import annotations

import math
import os

from mpmars.retrieval.bm25_index import BM25Index, tokenize
from mpmars.retrieval.dense_index import DenseIndex
from mpmars.retrieval.ingest import load_chunks, section_spans

BM25_WEIGHT = float(os.environ.get("MPMARS_BM25_WEIGHT", "0.6"))
DENSE_WEIGHT = 1.0 - BM25_WEIGHT

_bm25: BM25Index | None = None
_dense = None  # ChromaIndex when available, else the TF-IDF/LSA DenseIndex
dense_backend = "unbuilt"


def _build_dense(chunks: list[dict]):
    """Chroma vector DB with real embeddings; falls back to the TF-IDF/LSA
    stand-in if chromadb or its embedding model cannot be loaded."""
    global dense_backend
    if os.environ.get("MPMARS_DENSE_BACKEND", "chroma").lower() != "tfidf":
        try:
            from mpmars.retrieval.chroma_index import ChromaIndex, ChromaUnavailableError
            try:
                index = ChromaIndex(chunks)
                dense_backend = "chroma"
                return index
            except ChromaUnavailableError as exc:
                print(f"[retrieval] {exc} - falling back to TF-IDF/LSA", flush=True)
        except ImportError as exc:
            print(f"[retrieval] chroma_index import failed ({exc}) - falling back to TF-IDF/LSA", flush=True)
    dense_backend = "tfidf"
    return DenseIndex(chunks)


def _ensure_built() -> None:
    global _bm25, _dense
    if _bm25 is None or _dense is None:
        chunks = load_chunks()
        _bm25 = BM25Index(chunks)
        _dense = _build_dense(chunks)


def reset() -> None:
    global _bm25, _dense
    _bm25 = None
    _dense = None


def _refine_label(hit: dict, query: str) -> dict:
    """A statute page usually holds several sections, so the stored label is
    only a range. Pick the section on the page that best matches the query
    (IDF-weighted term overlap), restricted to the sections the matched
    passage touches when there is one, so a citation names s.528 rather than
    s.524-531."""
    if hit.get("rhetorical_role") != "statute":
        return hit
    text = hit["text"]
    spans = section_spans(text)
    if len(spans) < 2:
        return hit
    candidates = spans
    passage = hit.get("matched_passage")
    if passage:
        start = text.find(passage)
        if start >= 0:
            end = start + len(passage)
            candidates = [s for s in spans if s[2] > start and s[1] < end] or spans
    q_tokens = set(tokenize(query))
    section_tokens = {s[0]: set(tokenize(text[s[1]:s[2]])) for s in spans}
    n = len(spans)
    best, best_score = None, 0.0
    for number, _, _ in candidates:
        score = sum(math.log(1 + n / sum(1 for toks in section_tokens.values() if t in toks))
                    for t in q_tokens & section_tokens[number])
        if score > best_score:
            best, best_score = number, score
    if best is None:
        return hit
    return {**hit, "section_or_para": f"s.{best} {hit['doc_id']}"}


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
        if r["chunk_id"] in by_id:
            # keep the vector hit's passage and its passage-level section label
            for field in ("matched_passage", "section_or_para"):
                if field in r:
                    by_id[r["chunk_id"]] = {**by_id[r["chunk_id"]], field: r[field]}
        else:
            by_id[r["chunk_id"]] = r

    bm25_norm = _normalise(bm25_results)
    dense_norm = _normalise(dense_results)

    scored = []
    for chunk_id, chunk in by_id.items():
        combined = BM25_WEIGHT * bm25_norm.get(chunk_id, 0.0) + DENSE_WEIGHT * dense_norm.get(chunk_id, 0.0)
        scored.append({**chunk, "score": combined})
    scored.sort(key=lambda r: r["score"], reverse=True)
    return [_refine_label(r, query) for r in scored[:k]]
