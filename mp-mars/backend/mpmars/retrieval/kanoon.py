"""Judgment retrieval from the Indian Kanoon API (api.indiankanoon.org).

The local corpus holds only bare acts and the MP HC Rules, so queries with
target="judgment" are answered here instead of by hybrid.py. This is the one
place the pipeline leaves localhost: it needs INDIANKANOON_API_TOKEN set, and
the caller (nodes/retrieval.py) strips party names / FIR particulars from the
query before it gets here. Every call is billed per request, so responses are
cached on disk under corpus/kanoon_cache/.

`candidates()` yields judgments best-first, each with a *focused passage*:
  1. the fragments Kanoon matched to the query (/docfragment), or
  2. if that is only the case header / too short, the paragraphs of the full
     text (/doc) that best match the query, preferring paragraphs Kanoon tags
     as the court's own reasoning or conclusion over party arguments.
Callers audit candidates in order and stop at the first one that holds up.
The advocate must still read the judgment at `source_url` before relying on it.
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
from itertools import islice
from pathlib import Path
from typing import Iterator

import requests

from mpmars.retrieval.bm25_index import tokenize

API_BASE = "https://api.indiankanoon.org"
API_TOKEN = os.environ.get("INDIANKANOON_API_TOKEN", "")
# Indian Kanoon "doctypes" filter: Supreme Court + MP High Court by default.
DOCTYPES = os.environ.get("MPMARS_KANOON_DOCTYPES", "supremecourt,madhyapradesh")
TIMEOUT = int(os.environ.get("MPMARS_KANOON_TIMEOUT", "60"))
CACHE_DIR = Path(__file__).resolve().parents[2] / "corpus" / "kanoon_cache"

MIN_PASSAGE_CHARS = 250       # shorter than this is treated as "no real passage"
PARAS_PER_PASSAGE = 3
MAX_PARA_CHARS = 700

# Kanoon's data-structure tags on paragraphs of a judgment
_REASONING_ROLES = {"CDiscource", "Conclusion", "Precedent", "Section", "Analysis of the law",
                    "Court's Reasoning", "Ratio of the decision"}
_ARGUMENT_ROLES = {"PetArg", "RespArg", "Fact", "Facts", "Issue"}  # never the court's holding

_TAG_RE = re.compile(r"<[^>]+>")
_BLOCK_RE = re.compile(r"<(p|blockquote)\b([^>]*)>(.*?)</\1>", re.S)
_ROLE_RE = re.compile(r'data-structure="([^"]+)"')
_NUM_RE = re.compile(r"^\s*(\d{1,3})\s*[.)]\s")
_STOP = {"the", "and", "for", "that", "with", "from", "are", "was", "not", "any", "may", "shall",
         "this", "which", "have", "has", "been", "such", "under", "into", "than", "also"}


class KanoonUnavailableError(RuntimeError):
    pass


def is_configured() -> bool:
    return bool(API_TOKEN)


def _cache_get(key: str):
    path = CACHE_DIR / f"{key}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def _cache_put(key: str, data) -> None:
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    (CACHE_DIR / f"{key}.json").write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _request(path: str, **params) -> dict:
    if not API_TOKEN:
        raise KanoonUnavailableError("INDIANKANOON_API_TOKEN is not set.")
    try:
        resp = requests.post(
            f"{API_BASE}{path}", params=params, timeout=TIMEOUT,
            headers={"Authorization": f"Token {API_TOKEN}", "Accept": "application/json"},
        )
        resp.raise_for_status()
        data = resp.json()
    except (requests.exceptions.RequestException, ValueError) as exc:
        raise KanoonUnavailableError(f"Indian Kanoon request to {path} failed: {exc}") from exc
    if not isinstance(data, dict) or data.get("errmsg"):
        raise KanoonUnavailableError(f"Indian Kanoon request to {path} was rejected: {data}")
    return data


def _post(path: str, form_input: str, **params) -> dict:
    params = {"formInput": form_input, **params}
    key = hashlib.sha1(json.dumps([path, params], sort_keys=True).encode("utf-8")).hexdigest()
    cached = _cache_get(key)
    if cached is not None:
        return cached
    data = _request(path, **params)
    _cache_put(key, data)
    return data


def _clean(fragment: str) -> str:
    return " ".join(html.unescape(_TAG_RE.sub(" ", fragment or "")).split())


def _fragment_passage(tid: int, query: str, fallback: str) -> str:
    try:
        data = _post(f"/docfragment/{tid}/", query)
    except KanoonUnavailableError:
        return _clean(fallback)
    headline = data.get("headline") or []
    if isinstance(headline, str):
        headline = [headline]
    return " ... ".join(t for t in (_clean(h) for h in headline) if t) or _clean(fallback)


def _is_header_like(text: str, title: str) -> bool:
    """True when the "passage" is just the case title / author block."""
    if len(text) < MIN_PASSAGE_CHARS:
        return True
    head = text[:300]
    return (title[:30] and head.startswith(title[:30])) or "Equivalent citations" in head \
        or bool(re.match(r"^\s*(Author|Bench)\s*:", head))


_ARGUMENT_TEXT_RE = re.compile(
    r"^\W*(?:\d{1,3}\W+)?(?:that\s+)?(?:the\s+)?(?:learned\s+|ld\.\s+)?(?:senior\s+|additional\s+|deputy\s+)?"
    r"(?:counsel|advocate|council|government advocate|public prosecutor|amicus)\b"
    r"|\b(?:counsel|advocate)s?\s+for\s+the\s+(?:applicant|appellant|petitioner|respondent|state|accused)s?\s+"
    r"(?:has |have |further )?(?:submit|contend|argue|urge|point|reli)"
    r"|\bit\s+(?:is|was)\s+(?:further\s+)?(?:submitted|contended|argued)\b",
    re.IGNORECASE)


def _is_party_argument(text: str) -> bool:
    """True for a paragraph that records what a party's lawyer argued rather
    than what the court held - it must never be offered as authority."""
    return bool(_ARGUMENT_TEXT_RE.search(text[:260]))


def _paragraphs(tid: int) -> list[dict]:
    """Paragraphs of the full judgment as [{role, text, num}], cached compactly
    (the raw /doc response can be several hundred KB)."""
    key = f"paras_{tid}"
    cached = _cache_get(key)
    if cached is not None:
        return cached
    raw = _request(f"/doc/{tid}/").get("doc", "")
    paras = []
    for _tag, attrs, body in _BLOCK_RE.findall(raw):
        text = _clean(body)
        if len(text) < 80:
            continue
        role = (_ROLE_RE.search(attrs) or [None, ""])[1]
        m = _NUM_RE.match(text)
        paras.append({"role": role, "text": text, "num": m.group(1) if m else None})
    _cache_put(key, paras)
    return paras


def _best_paragraphs(paras: list[dict], query: str) -> tuple[str, str | None]:
    """The paragraphs most relevant to the query, in document order, joined;
    plus the judgment's own number of the first one when it has one."""
    q_tokens = {t for t in tokenize(query) if len(t) > 2 and t not in _STOP}
    if not paras or not q_tokens:
        return "", None
    token_sets = [set(tokenize(p["text"])) for p in paras]
    n = len(paras)
    scored = []
    for i, (p, toks) in enumerate(zip(paras, token_sets)):
        hit = q_tokens & toks
        # party arguments, recited facts and issues are not the court's holding
        if not hit or p["role"] in _ARGUMENT_ROLES or _is_party_argument(p["text"]):
            continue
        score = sum(math.log(1 + n / sum(1 for ts in token_sets if t in ts)) for t in hit)
        if p["role"] in _REASONING_ROLES:
            score *= 1.5
        scored.append((score, i))
    top = sorted(i for _, i in sorted(scored, reverse=True)[:PARAS_PER_PASSAGE])
    if not top:
        return "", None
    text = " [...] ".join(paras[i]["text"][:MAX_PARA_CHARS] for i in top)
    return text, paras[top[0]]["num"]


def candidates(query: str, exclude_ids: set[str] | None = None) -> Iterator[dict]:
    """Judgments for `query`, best first (one search call; passages are fetched
    lazily as the caller pulls candidates). Skips chunk_ids in `exclude_ids`."""
    exclude_ids = exclude_ids or set()
    form_input = f"{query} doctypes: {DOCTYPES}" if DOCTYPES else query
    docs = _post("/search/", form_input, pagenum=0).get("docs") or []

    for rank, doc in enumerate(docs):
        tid = doc.get("tid")
        chunk_id = f"IK:{tid}"
        if tid is None or chunk_id in exclude_ids:
            continue
        title = _clean(doc.get("title", ""))
        text = _fragment_passage(tid, query, doc.get("headline", ""))
        para_no = None
        if _is_header_like(text, title) or _is_party_argument(text):
            try:
                full_text, para_no = _best_paragraphs(_paragraphs(tid), query)
            except KanoonUnavailableError:
                full_text = ""
            if full_text:
                text = full_text
            elif _is_header_like(text, title) or _is_party_argument(text):
                continue  # nothing citable was found in this judgment
        court = doc.get("docsource") or "Indian Kanoon"
        yield {
            "chunk_id": chunk_id,
            "doc_id": chunk_id,
            "doc_title": title,
            "rhetorical_role": "judgment",
            "section_or_para": f"{court}, para {para_no}" if para_no else court,
            "source_url": f"https://indiankanoon.org/doc/{tid}/",
            "text": text,
            "score": 1.0 / (rank + 1),
        }


def search(query: str, k: int = 1, exclude_ids: set[str] | None = None) -> list[dict]:
    return list(islice(candidates(query, exclude_ids), k))
