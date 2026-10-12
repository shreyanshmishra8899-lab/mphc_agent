# MP-MARS

A multi-agent pipeline that turns an Indian police chargesheet into a draft
bail / quashing petition for the High Court of Madhya Pradesh: extracts
facts, asks the advocate for what's missing, routes to a petition type,
retrieves supporting statute/rule text, drafts, audits every citation, runs
a defect check, and exports a `.docx`/`.txt`.

**Everything runs locally.** No API keys. The only external dependency is a
locally running [Ollama](https://ollama.com) server serving
`qwen2.5:7b-instruct` (already pulled on this machine).

## One-time setup

```bash
pip install -r requirements.txt
python -m mpmars.retrieval.ingest      # builds corpus/processed/*.jsonl from corpus/raw/*.pdf
ollama serve                            # if not already running
```

Check `corpus/raw/`: it currently has bare acts (IPC, CrPC/BNSS, Evidence
Act, Contract Act, CPC, Constitution, Dissolution of Muslim Marriages Act)
and the MP HC Rules 2008 - **no judgment PDFs**. Retrieval will only surface
statute/rule provisions until you drop judgment PDFs in there and re-run
`ingest.py`; the pipeline is written to pick those up automatically
(`rhetorical_role="judgment"` for anything not in `ingest.py`'s `DOC_META`
table, though right now nothing hits that path).

### Vector search (Chroma)

Statute/rule search is BM25 + a local [Chroma](https://www.trychroma.com)
vector index (`corpus/chroma/`, git-ignored). Pages are split into ~900-char
passages and embedded with Chroma's bundled `all-MiniLM-L6-v2` (ONNX, CPU,
no server; ~80 MB downloaded once to `~/.cache/chroma`). The index is built
on first use and rebuilt whenever `corpus/processed/` changes; pre-build it
with:

```bash
python -m mpmars.retrieval.chroma_index
```

Knobs (environment variables): `MPMARS_EMBED_BACKEND=ollama` with
`MPMARS_EMBED_MODEL=nomic-embed-text` (after `ollama pull`) to embed via
Ollama; `MPMARS_BM25_WEIGHT` (default 0.6) for the lexical/semantic blend;
`MPMARS_DENSE_BACKEND=tfidf` to force the old TF-IDF stand-in. `GET /health`
reports which backend is live as `dense_backend`.

### Optional: judgments from Indian Kanoon

Set `INDIANKANOON_API_TOKEN` before starting `uvicorn` and retrieval queries
with `target="judgment"` are answered by the Indian Kanoon API
(`mpmars/retrieval/kanoon.py`) - Supreme Court + MP High Court by default,
change with `MPMARS_KANOON_DOCTYPES`. This is the only part of the pipeline
that leaves localhost: party names and FIR particulars are stripped from the
query first, requests are billed per call, and responses are cached under
`corpus/kanoon_cache/`. Without the token the pipeline behaves as before
(statute/rule text only).

## Running it

```bash
cd mp-mars
uvicorn api.main:app --reload --port 8000
```

Then, from another terminal (or curl/Postman):

```bash
# 1. create a case
curl -X POST localhost:8000/cases -H "Content-Type: application/json" \
  -d '{"bench":"Jabalpur","registration":"M.Cr.C."}'
# -> {"case_id": "abc123..."}

# 2a. upload a chargesheet PDF
curl -X POST localhost:8000/cases/<case_id>/chargesheet -F "files=@chargesheet.pdf"

# 2b. OR, if you already have OCR'd text per page, skip the PDF/OCR step:
curl -X POST localhost:8000/cases/<case_id>/chargesheet_text \
  -H "Content-Type: application/json" \
  -d '{"page_texts": {"1": "...", "2": "..."}}'

# 3. the response tells you if it is awaiting_advocate=true, with
#    advocate_questions - answer them:
curl -X POST localhost:8000/cases/<case_id>/answers \
  -H "Content-Type: application/json" \
  -d '{"answers": {"applicant_age": "29", "prior_applications": "none",
                    "co_accused_bail_status": "none filed",
                    "criminal_antecedents": "none",
                    "grounds_emphasis": "parity; delay in trial",
                    "undertakings": "will surrender passport",
                    "personal_hardship": "sole earning member"}}'

# repeat step 3 if it asks again (awaiting_advocate=true) - up to 4 rounds

# 4. once status is "exported", fetch the draft
curl localhost:8000/cases/<case_id>/draft            # plain text
curl localhost:8000/cases/<case_id>/draft.docx -o petition.docx
curl localhost:8000/cases/<case_id>                  # full state, incl. defect_checks

# score the draft
python -m eval.pscore <case_id>
```

`GET /health` reports whether Ollama is reachable.

## Performance - read this before testing

This machine's Ollama install runs `qwen2.5:7b-instruct` on **CPU only** (no
GPU detected - confirmed via `ollama ps`). A single structured-JSON call
(e.g. chargesheet extraction, citation verification) takes **roughly
2-4 minutes**. One full case run makes on the order of 10-15 such calls
(intake, statute routing, advocate questions, retrieval query generation,
drafting, one citation-audit call per authority cited, one defect check),
so **expect a full run to take 30-60 minutes**, not seconds.

If that is too slow for iterative testing:
- `ollama pull qwen2.5:3b-instruct` (or `1.5b`) and set
  `OLLAMA_MODEL=qwen2.5:3b-instruct` before starting `uvicorn` - much faster,
  lower quality.
- Or raise `MPMARS_LLM_TIMEOUT` (seconds, default 600) if you see read-timeout
  errors instead of waiting longer.

## Layout

- `mpmars/graph.py` - the LangGraph wiring; see its docstring for the actual
  run order and why it differs slightly from the `nodes/` file listing.
- `mpmars/nodes/*.py` - one module per pipeline stage.
- `mpmars/rules/mphc_checklist.yaml` - petition-type templates, grounded in
  `corpus/raw/MP HIGH COURT RULES AMENDED 07.06.2024.pdf` (Ch. X, Rules
  43-60 and Format Nos. 13/14) - cited rule numbers are literal, not
  invented.
- `mpmars/rules/custody_math.py` - default-bail day arithmetic (CrPC
  s.167(2) / BNSS s.187(3)), deliberately kept LLM-free.
- `mpmars/retrieval/` - `ingest.py` builds `corpus/processed/*.jsonl`
  (one chunk per PDF page); `bm25_index.py` (lexical) +
  `chroma_index.py` (local Chroma vector DB, real sentence embeddings) are
  blended in `hybrid.py`. `dense_index.py` (TF-IDF/LSA) is the automatic
  fallback if Chroma or its embedding model can't load.
- `eval/pscore.py` - self-consistency score for a drafted case (no
  gold-labelled cases exist yet under `eval/gold/`, so this scores
  completeness/citation-pass-rate/defects rather than comparing to a
  reference draft).

## What this is not

Every draft this pipeline produces is exactly that - a draft. `lawyer_gate`
and `defect_checks` exist specifically so an advocate reviews and fixes the
output before anything is filed; nothing here is legal advice.
