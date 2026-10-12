"""Builds corpus/processed/*.jsonl from corpus/raw/*.pdf.

Chunking granularity is one chunk per PDF page (bare acts and the MP HC Rules
run a few hundred pages each; page-level chunks are small enough for BM25/
TF-IDF and large enough to contain a full section most of the time). Each
chunk also records the first section/rule number found on that page, so
citations can point at "IPC s.302" rather than just a page number.

rhetorical_role is "statute" for bare acts, "rule" for the MP HC Rules. If
judgment PDFs are later dropped into corpus/raw, extend DOC_META below with
role="judgment" and a real rhetorical-role classifier (facts/issue/reasoning/
holding/disposition) - the current corpus has no judgments to classify.

Run: python -m mpmars.retrieval.ingest
"""
from __future__ import annotations

import json
import re
from pathlib import Path

from mpmars.pdf_utils import extract_pages

CORPUS_DIR = Path(__file__).resolve().parents[2] / "corpus"
RAW_DIR = CORPUS_DIR / "raw"
PROCESSED_DIR = CORPUS_DIR / "processed"

# filename stem -> (doc_id, human title, rhetorical_role)
DOC_META = {
    "ipc-bare-act": ("IPC", "The Indian Penal Code, 1860", "statute"),
    "bharatiya-nagarik-suraksha-sanhita-2023": ("BNSS", "Bharatiya Nagarik Suraksha Sanhita, 2023", "statute"),
    "evidence-act": ("IEA", "The Indian Evidence Act, 1872", "statute"),
    "contract-act": ("CONTRACT_ACT", "The Indian Contract Act, 1872", "statute"),
    "cpc-bare-act": ("CPC", "The Code of Civil Procedure, 1908", "statute"),
    "constitution-of-india": ("COI", "The Constitution of India", "statute"),
    "dissolution-of-muslim-marriage-act": ("DMMA", "The Dissolution of Muslim Marriages Act, 1939", "statute"),
    "mp high court rules amended 07.06.2024": ("MPHC_RULES", "The High Court of Madhya Pradesh Rules, 2008 (as amended)", "rule"),
}

SECTION_RE = re.compile(r"(?m)^\s*(\d{1,4}[A-Z]{0,2})\.\s+\S")
CH_RULE_RE = re.compile(r"Ch\.?\s*(\d+)\.?\s*R\.?\s*(\d+)", re.IGNORECASE)


def _doc_meta_for(path: Path) -> tuple[str, str, str]:
    stem = path.stem.lower()
    if stem in DOC_META:
        return DOC_META[stem]
    return (re.sub(r"[^A-Z0-9]+", "_", path.stem.upper()), path.stem, "statute")


def _leading_int(number: str) -> int:
    return int(re.match(r"\d+", number).group())


def section_headers(page_text: str) -> list[tuple[str, int]]:
    """(section number, char offset) for each section heading on a statute
    page, in order. Headings whose number runs backwards (list items such as
    "1. ..." inside a section) are dropped."""
    headers, last = [], -1
    for m in SECTION_RE.finditer(page_text):
        n = _leading_int(m.group(1))
        if n >= last:
            headers.append((m.group(1), m.start(1)))
            last = n
    return headers


def section_spans(page_text: str) -> list[tuple[str, int, int]]:
    """(section number, start, end) for each section whose heading is on the
    page; each section runs to the next heading or the end of the page."""
    headers = section_headers(page_text)
    return [(number, off, headers[i + 1][1] if i + 1 < len(headers) else len(page_text))
            for i, (number, off) in enumerate(headers)]


def section_text(page_text: str, label: str, max_chars: int = 2500) -> str:
    """Text of the single section named by a label like "s.528 BNSS", cut out
    of its page; the whole page (trimmed) if the label is a range or unknown."""
    m = re.match(r"s\.(\S+)\s", label or "")
    if m:
        for number, start, end in section_spans(page_text):
            if number == m.group(1):
                return page_text[start:end].strip()[:max_chars]
    return page_text.strip()[:max_chars + 500]


def span_label(doc_id: str, page_text: str, start: int, end: int) -> str | None:
    """Label of the section that contributes most of page_text[start:end],
    or None if the page has no usable headings. Lets a retrieved passage be
    cited as s.528 rather than as whichever section happens to open its page."""
    headers = section_headers(page_text)
    if not headers:
        return None
    best, best_overlap = None, -1
    for i, (number, off) in enumerate(headers):
        nxt = headers[i + 1][1] if i + 1 < len(headers) else len(page_text)
        # text before the first heading belongs to the previous page's section
        lo = 0 if i == 0 else off
        overlap = min(end, nxt) - max(start, lo)
        if overlap > best_overlap:
            best, best_overlap = number, overlap
    return f"s.{best} {doc_id}"


def _section_label(doc_id: str, role: str, page_text: str, page_no: int) -> str:
    if role == "rule":
        m = CH_RULE_RE.search(page_text)
        if m:
            return f"Ch.{m.group(1)} R.{m.group(2)}"
        return f"p{page_no}"
    headers = section_headers(page_text)
    if not headers:
        return f"p{page_no}"
    first, last = headers[0][0], headers[-1][0]
    if first == last:
        return f"s.{first} {doc_id}"
    return f"ss.{first}-{last} {doc_id}"


def ingest_pdf(path: Path) -> int:
    doc_id, title, role = _doc_meta_for(path)
    pages = extract_pages(str(path))
    out_path = PROCESSED_DIR / f"{doc_id}.jsonl"
    count = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for i, text in enumerate(pages, start=1):
            text = text.strip()
            if not text:
                continue
            chunk = {
                "chunk_id": f"{doc_id}:p{i}",
                "doc_id": doc_id,
                "doc_title": title,
                "rhetorical_role": role,
                "section_or_para": _section_label(doc_id, role, text, i),
                "page_ref": f"{doc_id}:p{i}",
                "page_no": i,
                "text": text,
            }
            f.write(json.dumps(chunk, ensure_ascii=False) + "\n")
            count += 1
    return count


def load_chunks() -> list[dict]:
    """Loads every chunk written by ingest_pdf() from corpus/processed/*.jsonl."""
    chunks = []
    if not PROCESSED_DIR.exists():
        return chunks
    for jsonl_path in sorted(PROCESSED_DIR.glob("*.jsonl")):
        with open(jsonl_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    chunks.append(json.loads(line))
    return chunks


def relabel_processed() -> int:
    """Recomputes section_or_para for every chunk already in corpus/processed
    without re-extracting the PDFs (text and chunk ids are untouched, so the
    vector index does not need rebuilding). Returns the number of changed labels."""
    changed = 0
    for jsonl_path in sorted(PROCESSED_DIR.glob("*.jsonl")):
        rows = [json.loads(line) for line in open(jsonl_path, encoding="utf-8") if line.strip()]
        for row in rows:
            label = _section_label(row["doc_id"], row["rhetorical_role"], row["text"], row["page_no"])
            if label != row["section_or_para"]:
                row["section_or_para"] = label
                changed += 1
        with open(jsonl_path, "w", encoding="utf-8") as f:
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
    return changed


def main() -> None:
    import sys
    if "--relabel" in sys.argv:
        print(f"relabelled {relabel_processed()} chunks")
        return
    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    total = 0
    for pdf_path in sorted(RAW_DIR.glob("*.pdf")):
        n = ingest_pdf(pdf_path)
        print(f"{pdf_path.name}: {n} chunks")
        total += n
    print(f"TOTAL: {total} chunks across {len(list(RAW_DIR.glob('*.pdf')))} documents")


if __name__ == "__main__":
    main()
