# MP-MARS

A multi-agent pipeline that turns an Indian police chargesheet into a draft
bail / quashing petition for the High Court of Madhya Pradesh: extracts
facts, asks the advocate for what's missing, routes to a petition type,
retrieves supporting statute/rule text, drafts, audits every citation, runs
a defect check, and exports a `.docx`/`.txt`.

The LLM runs on the [Groq API](https://console.groq.com) (default model
`openai/gpt-oss-120b`). Retrieval (BM25 + Chroma) still runs locally.

> Chargesheet text, extracted facts and party names are sent to Groq. Use
> synthetic or anonymised chargesheets unless you are cleared to send real
> case data to a third-party API.

## One-time setup

```bash
pip install -r requirements.txt
copy .env.example .env                  # Windows (macOS/Linux: cp .env.example .env)
# then open .env and set GROQ_API_KEY=gsk_...   (key from https://console.groq.com/keys)
python -m mpmars.retrieval.ingest      # builds corpus/processed/*.jsonl from corpus/raw/*.pdf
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

## Run with Docker (easiest)

Needs only [Docker](https://docs.docker.com/get-docker/) and a Groq API key.

```bash
cd mp-mars
cp .env.example .env          # Windows: copy .env.example .env   - then put your GROQ_API_KEY in it
docker compose up --build     # first build takes a few minutes
```

Open http://localhost:8000. Cases and generated petitions are kept in
`cases/` and `output/` on your machine. Stop with Ctrl+C (or
`docker compose down`).

Without compose:

```bash
docker build -t mpmars .
docker run -p 8000:8000 --env-file .env -v ./cases:/app/cases -v ./output:/app/output mpmars
```

The image contains the backend, the React frontend, Tesseract OCR (English +
Hindi) and the search index. Your API key is never baked into it - it's read
from `.env` at run time.

## Deployment

See [DEPLOY.md](DEPLOY.md): the whole app (backend + frontend) on Railway from the same
Dockerfile, with Vercel optional for the frontend.

## Web frontend (React)

The UI lives in `web/` (React + Vite + Tailwind): a case register, live
pipeline progress, the advocate's questions form and an in-page draft viewer.

```bash
cd web
npm install          # first time only
npm run build        # writes web/dist/, which uvicorn then serves at http://127.0.0.1:8000/
```

For frontend development, run `npm run dev` in `web/` (with uvicorn still
running on port 8000) and open http://localhost:5173 - it reloads on every
save and proxies API calls to the backend. If `web/dist/` does not exist,
run `npm run build` first - otherwise http://127.0.0.1:8000/ shows only the API.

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

`GET /health` reports whether the Groq API is reachable with your key.

## Performance and rate limits

On Groq a full case run takes about 1-3 minutes instead of 30-60 minutes on
local CPU Ollama. One run makes roughly 10-20 LLM calls (intake, routing,
advocate questions, retrieval query generation, citation audits, drafting,
defect check).

Groq's free tier has per-minute and per-day token limits. The client retries
automatically on HTTP 429 (honouring `retry-after`), so a run may pause
briefly instead of failing. If you hit the daily limit, switch models in
`.env`, e.g. `GROQ_MODEL=llama-3.1-8b-instant` (faster, lower quality) or
`GROQ_MODEL=openai/gpt-oss-20b`.

Knobs: `GROQ_MODEL`, `MPMARS_LLM_TIMEOUT` (seconds, default 120),
`MPMARS_LLM_MAX_RETRIES` (default 5), `MPMARS_LLM_MAX_TOKENS` (default 4096).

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
