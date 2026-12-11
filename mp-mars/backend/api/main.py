"""FastAPI front door for the pipeline.

Endpoints:
  POST /cases                          create a case, returns case_id
  POST /cases/{case_id}/chargesheet     upload chargesheet PDF(s) (or raw page
                                         text for testing), runs the graph up
                                         to the first pause or to export
  POST /cases/{case_id}/answers         submit the advocate's answers, resumes
  GET  /cases/{case_id}                 full persisted state
  GET  /cases/{case_id}/draft           the assembled petition text
  GET  /cases/{case_id}/draft.docx      download the .docx
  GET  /cases                          list all cases (newest first)

The three POST endpoints that run the pipeline accept `?async_run=1`: the run
then happens in a background thread, the call returns at once, and
GET /cases/{case_id} shows `running` / `current_node` as each stage finishes
(the React frontend in web/ polls it for live progress). Without the flag
they block until the run pauses or finishes, as before.
  GET  /health                          Groq API reachability

Run: uvicorn api.main:app --reload
"""
from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import threading
import traceback
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from mpmars import llm
from mpmars.graph import get_graph

ROOT = Path(__file__).resolve().parents[1]
# MPMARS_DATA_DIR: where cases/ and output/ live (default: mp-mars/). On a
# host with a persistent volume (Railway, Render) point it at the volume
# mount so cases survive redeploys and restarts.
DATA_DIR = Path(os.environ.get("MPMARS_DATA_DIR") or ROOT)
CASES_DIR = DATA_DIR / "cases"
CASES_DIR.mkdir(parents=True, exist_ok=True)
FRONTEND_DIR = ROOT / "web" / "dist"      # React build (npm run build in web/)

app = FastAPI(title="MP-MARS", description="MP High Court Multi-Agent Petition Drafting Pipeline")

# The bundled frontend is served from this same app (see mount at the bottom
# of this file), but CORS is still enabled for local=* so the API can be
# driven from a separately-hosted frontend or curl/Postman during dev.
# Optional shared access key for a public deployment (e.g. Hugging Face
# Spaces): when MPMARS_ACCESS_KEY is set, every /cases request must send it
# as the X-Access-Key header (or ?key= for plain download links), so random
# visitors can't spend your Groq / Indian Kanoon credit.
ACCESS_KEY = os.environ.get("MPMARS_ACCESS_KEY", "").strip()


@app.middleware("http")
async def require_access_key(request: Request, call_next):
    if ACCESS_KEY and request.url.path.startswith("/cases") and request.method != "OPTIONS":
        given = request.headers.get("x-access-key") or request.query_params.get("key") or ""
        if not secrets.compare_digest(given, ACCESS_KEY):
            return JSONResponse({"detail": "Access key required."}, status_code=401)
    return await call_next(request)


app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _case_path(case_id: str) -> Path:
    if not _CASE_ID_RE.match(case_id or ""):
        raise HTTPException(400, f"Invalid case id: {case_id!r}")
    return CASES_DIR / f"{case_id}.json"


def _load_case(case_id: str) -> dict:
    path = _case_path(case_id)
    if not path.exists():
        raise HTTPException(404, f"No such case: {case_id}")
    return _clear_stale_run(json.loads(path.read_text(encoding="utf-8")))


def _clear_stale_run(state: dict) -> dict:
    """A case saved as running whose run is not in this process was cut off
    (server stopped or reloaded mid-run) - report it instead of spinning forever."""
    if state.get("running") and state.get("case_id") not in _running:
        state = {**state, "running": False, "status": "interrupted",
                 "error": "The server stopped while this case was running. Submit it again to resume."}
    return state


_save_lock = threading.Lock()
_running: set[str] = set()   # case ids with a pipeline run in progress
_running_lock = threading.Lock()


def _save_case(state: dict) -> None:
    state = {**state, "updated_at": datetime.now(timezone.utc).isoformat()}
    state.setdefault("created_at", state["updated_at"])
    path = _case_path(state["case_id"])
    tmp = path.with_suffix(".json.tmp")
    with _save_lock:  # atomic replace: a poll never reads a half-written file
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)


def _run_graph(state: dict) -> dict:
    """Runs the graph to its next pause/end, saving the state after every
    node so GET /cases/{id} can show live progress."""
    graph = get_graph()
    current = dict(state)
    current.update({"running": True, "current_node": None, "error": None,
                    "run_started_at": state.get("run_started_at")})
    _save_case(current)
    try:
        for step in graph.stream(state, config={"recursion_limit": 60}, stream_mode="updates"):
            for node_name, update in step.items():
                current.update(update or {})
                current["current_node"] = node_name
            _save_case(current)
    except Exception as exc:  # keep the case file consistent instead of a bare 500
        traceback.print_exc()
        current.update({"status": "failed", "error": f"{type(exc).__name__}: {exc}"})
    current["running"] = False
    _save_case(current)
    return _load_case(state["case_id"])


def _start_run(state: dict, async_run: bool) -> dict:
    case_id = state["case_id"]
    with _running_lock:
        if case_id in _running:
            raise HTTPException(409, "A pipeline run is already in progress for this case.")
        _running.add(case_id)
    state = {**state, "run_started_at": datetime.now(timezone.utc).isoformat()}

    def _work():
        try:
            return _run_graph(state)
        finally:
            with _running_lock:
                _running.discard(case_id)

    if not async_run:
        return _summary(_work())
    queued = {**state, "running": True, "current_node": None, "error": None}
    _save_case(queued)
    threading.Thread(target=_work, daemon=True, name=f"mpmars-{case_id}").start()
    return _summary(queued)


def _reset_for_new_chargesheet(state: dict) -> dict:
    """A new chargesheet means a new extraction: drop everything derived from
    the previous one (otherwise intake sees page_texts/facts and skips it)."""
    keep = {"case_id", "bench", "registration", "max_retrieval_iterations", "max_draft_retries",
            "advocate_answers", "created_at"}
    return {k: v for k, v in state.items() if k in keep}


_CASE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def _summary(state: dict) -> dict:
    return {
        "case_id": state.get("case_id"),
        "status": state.get("status"),
        "petition_type": state.get("petition_type"),
        "awaiting_advocate": state.get("awaiting_advocate", False),
        "advocate_questions": state.get("advocate_questions", []),
        "gap_list": state.get("gap_list", []),
        "defect_checks": state.get("defect_checks", []),
        "final_document_path": state.get("final_document_path"),
        "final_docx_path": state.get("final_docx_path"),
        "error": state.get("error"),
        "running": state.get("running", False),
        "current_node": state.get("current_node"),
        "run_started_at": state.get("run_started_at"),
    }


def _list_entry(state: dict) -> dict:
    facts = state.get("facts") or {}
    fv = lambda k: (facts.get(k) or {}).get("value")  # noqa: E731
    return {
        "case_id": state.get("case_id"),
        "status": state.get("status"),
        "running": state.get("running", False),
        "petition_type": state.get("petition_type"),
        "bench": state.get("bench"),
        "registration": state.get("registration"),
        "applicant_name": fv("applicant_name"),
        "fir_number": fv("fir_number"),
        "police_station": fv("police_station"),
        "awaiting_advocate": state.get("awaiting_advocate", False),
        "created_at": state.get("created_at"),
        "updated_at": state.get("updated_at"),
    }


class CreateCaseRequest(BaseModel):
    bench: str = "Jabalpur"
    registration: str = "M.Cr.C."


class AnswersRequest(BaseModel):
    answers: dict[str, str]


class PageTextsRequest(BaseModel):
    page_texts: dict[str, str]


@app.get("/health")
def health():
    from mpmars.retrieval import hybrid
    models = llm.list_models()
    return {"llm_available": bool(models) or llm.is_available(), "llm_provider": "groq",
            "model": llm.GROQ_MODEL, "model_ok": llm.GROQ_MODEL in models if models else None,
            "available_models": models, "dense_backend": hybrid.dense_backend,
            "auth_required": bool(ACCESS_KEY)}


@app.get("/cases")
def list_cases():
    entries = []
    for path in CASES_DIR.glob("*.json"):
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            continue
        entry = _list_entry(_clear_stale_run(state))
        if not entry["updated_at"]:  # cases saved before timestamps existed
            entry["updated_at"] = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).isoformat()
        entries.append(entry)
    entries.sort(key=lambda e: e["updated_at"] or "", reverse=True)
    return entries


@app.post("/cases")
def create_case(req: CreateCaseRequest):
    case_id = uuid.uuid4().hex[:12]
    state = {
        "case_id": case_id,
        "bench": req.bench,
        "registration": req.registration,
        "max_retrieval_iterations": 3,
        "max_draft_retries": 2,
        "status": "created",
    }
    _save_case(state)
    return {"case_id": case_id}


@app.post("/cases/{case_id}/chargesheet")
def upload_chargesheet(case_id: str, files: Optional[list[UploadFile]] = File(default=None),
                       async_run: bool = Query(False)):
    state = _reset_for_new_chargesheet(_load_case(case_id))
    if not files:
        raise HTTPException(400, "Attach one or more chargesheet PDF files as 'files'.")
    source_dir = CASES_DIR / case_id / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for i, f in enumerate(files, start=1):
        # never trust the client's filename: "../../x.pdf" would escape source_dir
        name = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(f.filename or "").name).lstrip(".") or f"upload_{i}.pdf"
        dest = source_dir / f"{i:02d}_{name}"
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        paths.append(str(dest))
    state["source_files"] = paths
    return _start_run(state, async_run)


@app.post("/cases/{case_id}/chargesheet_text")
def upload_chargesheet_text(case_id: str, req: PageTextsRequest, async_run: bool = Query(False)):
    """Testing/manual-OCR path: submit already-extracted page text directly,
    e.g. {"page_texts": {"1": "...", "2": "..."}} instead of a PDF upload."""
    state = _reset_for_new_chargesheet(_load_case(case_id))
    state["page_texts"] = req.page_texts
    return _start_run(state, async_run)


@app.post("/cases/{case_id}/answers")
def submit_answers(case_id: str, req: AnswersRequest, async_run: bool = Query(False)):
    state = _load_case(case_id)
    if not (state.get("page_texts") or state.get("source_files")):
        raise HTTPException(400, "Upload the chargesheet for this case before submitting answers.")
    advocate_answers = dict(state.get("advocate_answers") or {})
    advocate_answers.update(req.answers)
    state["advocate_answers"] = advocate_answers
    state["awaiting_advocate"] = False
    return _start_run(state, async_run)


@app.get("/cases/{case_id}")
def get_case(case_id: str):
    return _load_case(case_id)


@app.get("/cases/{case_id}/draft")
def get_draft(case_id: str):
    state = _load_case(case_id)
    path = state.get("final_document_path")
    if not path or not Path(path).exists():
        raise HTTPException(404, "No draft exported yet for this case.")
    return PlainTextResponse(Path(path).read_text(encoding="utf-8"))


@app.get("/cases/{case_id}/draft.docx")
def get_draft_docx(case_id: str):
    state = _load_case(case_id)
    path = state.get("final_docx_path")
    if not path or not Path(path).exists():
        raise HTTPException(404, "No .docx exported yet for this case.")
    return FileResponse(path, filename="petition.docx",
                         media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


# Must be mounted last: this catches every path not matched by a route
# above (including "/"), so it serves the React build in web/dist.
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
else:  # API-only deployment (e.g. Hugging Face Space; frontend on Vercel)
    @app.get("/")
    def root():
        return {"service": "MP-MARS API", "health": "/health",
                "note": "The web frontend is hosted separately (see DEPLOY.md)."}
