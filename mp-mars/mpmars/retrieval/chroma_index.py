"""Semantic retrieval over corpus/processed/*.jsonl using a local Chroma
vector database with real sentence embeddings.

Replaces the TF-IDF/LSA stand-in in dense_index.py (which is kept as the
fallback if chromadb or its embedding model is unavailable - see hybrid.py).

Pages are 2-8k characters but sentence-embedding models only read the first
few hundred tokens, so each page is split into overlapping windows
("passages"); every passage is embedded and stored with a pointer to its
parent page chunk. A query matches passages, and results are collapsed back to
one hit per page, so callers still get the same chunk dicts as BM25Index.

Embeddings (set before starting the process):
  MPMARS_EMBED_BACKEND=default  Chroma's bundled all-MiniLM-L6-v2 (ONNX, CPU,
                                no server; the model is downloaded once to
                                ~/.cache/chroma). This is the default.
  MPMARS_EMBED_BACKEND=ollama   an embedding model served by the local Ollama,
                                named by MPMARS_EMBED_MODEL
                                (default nomic-embed-text; `ollama pull` it).

The index persists under corpus/chroma/ and is rebuilt automatically when the
processed corpus or the embedding backend changes.

Build ahead of time (otherwise the first search builds it):
  python -m mpmars.retrieval.chroma_index
"""
from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from mpmars.retrieval.bm25_index import _matches_target
from mpmars.retrieval.ingest import load_chunks, span_label

PERSIST_DIR = Path(__file__).resolve().parents[2] / "corpus" / "chroma"
EMBED_BACKEND = os.environ.get("MPMARS_EMBED_BACKEND", "default").lower()
EMBED_MODEL = os.environ.get("MPMARS_EMBED_MODEL", "nomic-embed-text")
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")

WINDOW_CHARS = 900     # ~200 tokens: inside MiniLM's 256-token limit
WINDOW_OVERLAP = 150
MIN_PASSAGE_CHARS = 20
BATCH = 64
OVERFETCH = 4          # passages fetched per wanted page, before collapsing


class ChromaUnavailableError(RuntimeError):
    pass


def _embedding_function():
    from chromadb.utils import embedding_functions as ef
    if EMBED_BACKEND == "ollama":
        return ef.OllamaEmbeddingFunction(url=OLLAMA_HOST, model_name=EMBED_MODEL, timeout=120)
    return ef.DefaultEmbeddingFunction()


def _collection_name() -> str:
    # one collection per embedding backend, so vectors of different
    # dimensions / models never mix
    tag = "minilm" if EMBED_BACKEND != "ollama" else re.sub(r"[^a-z0-9]+", "_", EMBED_MODEL.lower())
    return f"mpmars_{tag}"[:60]


def split_passages(text: str, size: int = WINDOW_CHARS, overlap: int = WINDOW_OVERLAP) -> list[str]:
    """Overlapping windows cut at whitespace so words are not split."""
    text = text.strip()
    if len(text) <= size:
        return [text] if len(text) >= MIN_PASSAGE_CHARS else []
    passages, start = [], 0
    while start < len(text):
        end = min(start + size, len(text))
        if end < len(text):
            cut = max(text.rfind("\n", start, end), text.rfind(" ", start, end))
            if cut > start + size // 2:
                end = cut
        piece = text[start:end].strip()
        if len(piece) >= MIN_PASSAGE_CHARS:
            passages.append(piece)
        if end >= len(text):
            break
        start = max(end - overlap, start + 1)
    return passages


def _fingerprint(chunks: list[dict]) -> str:
    h = hashlib.sha1()
    for c in chunks:
        h.update(f"{c['chunk_id']}|{len(c['text'])}|{c.get('rhetorical_role', '')};".encode("utf-8"))
    h.update(f"|{WINDOW_CHARS}|{WINDOW_OVERLAP}".encode("utf-8"))
    return h.hexdigest()


class ChromaIndex:
    def __init__(self, chunks: list[dict] | None = None):
        try:
            import chromadb
            from chromadb.config import Settings
        except ImportError as exc:
            raise ChromaUnavailableError("chromadb is not installed (pip install chromadb).") from exc

        self.chunks = chunks if chunks is not None else load_chunks()
        self._by_id = {c["chunk_id"]: c for c in self.chunks}
        PERSIST_DIR.mkdir(parents=True, exist_ok=True)
        try:
            self._client = chromadb.PersistentClient(
                path=str(PERSIST_DIR), settings=Settings(anonymized_telemetry=False))
            self._embed = _embedding_function()
            self._collection = self._open_or_build()
        except ChromaUnavailableError:
            raise
        except Exception as exc:  # embedding model download / Ollama / disk problems
            raise ChromaUnavailableError(f"Chroma index unavailable: {exc}") from exc

    def _open_or_build(self):
        name = _collection_name()
        fingerprint = _fingerprint(self.chunks)
        try:
            existing = self._client.get_collection(name, embedding_function=self._embed)
            if (existing.metadata or {}).get("fingerprint") == fingerprint and existing.count() > 0:
                return existing
            self._client.delete_collection(name)
        except Exception:
            pass  # collection does not exist yet
        return self._build(name, fingerprint)

    def _build(self, name: str, fingerprint: str):
        collection = self._client.create_collection(
            name, embedding_function=self._embed,
            metadata={"hnsw:space": "cosine", "fingerprint": fingerprint})
        ids, docs, metas = [], [], []
        for chunk in self.chunks:
            for n, passage in enumerate(split_passages(chunk["text"])):
                ids.append(f"{chunk['chunk_id']}#{n}")
                docs.append(passage)
                metas.append({"chunk_id": chunk["chunk_id"], "doc_id": chunk["doc_id"],
                              "rhetorical_role": chunk.get("rhetorical_role", "")})
        print(f"[chroma] embedding {len(docs)} passages from {len(self.chunks)} pages "
              f"(backend={EMBED_BACKEND}) - first build only...", flush=True)
        for i in range(0, len(docs), BATCH):
            collection.add(ids=ids[i:i + BATCH], documents=docs[i:i + BATCH],
                           metadatas=metas[i:i + BATCH])
            if (i // BATCH) % 10 == 0:
                print(f"[chroma]   {min(i + BATCH, len(docs))}/{len(docs)}", flush=True)
        return collection

    @staticmethod
    def _where(target: str | None) -> dict | None:
        if target == "statute":
            return {"rhetorical_role": "statute"}
        if target == "rules":
            return {"rhetorical_role": "rule"}
        if target == "judgment":
            return {"rhetorical_role": {"$nin": ["statute", "rule"]}}
        return None

    def search(self, query: str, k: int = 5, target: str | None = None) -> list[dict]:
        if not query.strip() or self._collection.count() == 0:
            return []
        kwargs = {"query_texts": [query], "n_results": min(max(k * OVERFETCH, 10), self._collection.count())}
        where = self._where(target)
        if where:
            kwargs["where"] = where
        res = self._collection.query(**kwargs)
        metas, dists, docs = res["metadatas"][0], res["distances"][0], res["documents"][0]

        best: dict[str, tuple[float, str]] = {}
        for meta, dist, doc in zip(metas, dists, docs):
            score = 1.0 - float(dist)  # cosine distance -> similarity
            cid = meta["chunk_id"]
            if score > best.get(cid, (-1.0, ""))[0]:
                best[cid] = (score, doc)

        results = []
        for cid, (score, passage) in sorted(best.items(), key=lambda kv: kv[1][0], reverse=True):
            chunk = self._by_id.get(cid)
            if chunk is None or score <= 0 or (target and not _matches_target(chunk, target)):
                continue
            hit = {**chunk, "score": score, "matched_passage": passage}
            if chunk.get("rhetorical_role") == "statute":
                start = chunk["text"].find(passage)
                if start >= 0:
                    label = span_label(chunk["doc_id"], chunk["text"], start, start + len(passage))
                    if label:
                        hit["section_or_para"] = label  # the section that matched, not the page's first
            results.append(hit)
            if len(results) >= k:
                break
        return results


def main() -> None:
    import time
    t0 = time.time()
    index = ChromaIndex()
    print(f"[chroma] ready: {index._collection.count()} passages in {PERSIST_DIR} "
          f"({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    main()
