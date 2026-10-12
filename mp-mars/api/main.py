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
  GET  /health                          Ollama reachability

Run: uvicorn api.main:app --reload
"""
from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from mpmars import llm
from mpmars.graph import get_graph

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = ROOT / "cases"
CASES_DIR.mkdir(exist_ok=True)
FRONTEND_DIR = ROOT / "frontend"

app = FastAPI(title="MP-MARS", description="MP High Court Multi-Agent Petition Drafting Pipeline")

# The bundled frontend is served from this same app (see mount at the bottom
# of this file), but CORS is still enabled for local=* so the API can be
# driven from a separately-hosted frontend or curl/Postman during dev.
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


def _case_path(case_id: str) -> Path:
    return CASES_DIR / f"{case_id}.json"


def _load_case(case_id: str) -> dict:
    path = _case_path(case_id)
    if not path.exists():
        raise HTTPException(404, f"No such case: {case_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def _save_case(state: dict) -> None:
    _case_path(state["case_id"]).write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _run_graph(state: dict) -> dict:
    graph = get_graph()
    result = dict(graph.invoke(state, config={"recursion_limit": 60}))
    _save_case(result)
    return result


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
    return {"ollama_available": llm.is_available(), "model": llm.OLLAMA_MODEL,
            "dense_backend": hybrid.dense_backend}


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
def upload_chargesheet(case_id: str, files: Optional[list[UploadFile]] = File(default=None)):
    state = _load_case(case_id)
    if not files:
        raise HTTPException(400, "Attach one or more chargesheet PDF files as 'files'.")
    source_dir = CASES_DIR / case_id / "source"
    source_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for f in files:
        dest = source_dir / f.filename
        with open(dest, "wb") as out:
            shutil.copyfileobj(f.file, out)
        paths.append(str(dest))
    state["source_files"] = paths
    result = _run_graph(state)
    return _summary(result)


@app.post("/cases/{case_id}/chargesheet_text")
def upload_chargesheet_text(case_id: str, req: PageTextsRequest):
    """Testing/manual-OCR path: submit already-extracted page text directly,
    e.g. {"page_texts": {"1": "...", "2": "..."}} instead of a PDF upload."""
    state = _load_case(case_id)
    state["page_texts"] = req.page_texts
    result = _run_graph(state)
    return _summary(result)


@app.post("/cases/{case_id}/answers")
def submit_answers(case_id: str, req: AnswersRequest):
    state = _load_case(case_id)
    advocate_answers = dict(state.get("advocate_answers") or {})
    advocate_answers.update(req.answers)
    state["advocate_answers"] = advocate_answers
    state["awaiting_advocate"] = False
    result = _run_graph(state)
    return _summary(result)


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
# above (including "/"), so it serves frontend/index.html and its assets.
if FRONTEND_DIR.exists():
    app.mount("/", StaticFiles(directory=str(FRONTEND_DIR), html=True), name="frontend")
