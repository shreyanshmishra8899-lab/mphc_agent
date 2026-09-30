"""PetitionState: the single object threaded through every node in the graph.

Every node function takes the current state (as a dict, per LangGraph convention)
and returns a dict of the fields it changed. `PetitionState` is the Pydantic model
used to validate the state at the graph's input/output boundary and inside nodes
that want typed access.
"""
from __future__ import annotations

from typing import Optional
from pydantic import BaseModel, Field


class FactValue(BaseModel):
    value: Optional[str] = None
    raw: Optional[str] = None  # e.g. Devanagari original for a transliterated name
    source: str = "TO_PROVIDE"  # "extracted" | "TO_PROVIDE" | "advocate"
    confidence: Optional[float] = None
    page_ref: Optional[str] = None  # e.g. "CS:p14"


class EvidenceItem(BaseModel):
    item_id: str
    label: str
    electronic: bool = False
    report_present: bool = False
    s63_bsa_certificate: Optional[bool] = None
    page_ref: Optional[str] = None
    note: Optional[str] = None


class CoAccused(BaseModel):
    name: str
    bail_status: Optional[str] = None  # "TO_PROVIDE" until the advocate fills it


class PriorApplication(BaseModel):
    court: str
    case_number: str
    date: str
    outcome: str


class GapItem(BaseModel):
    field: str
    label: str
    group: str  # "Case facts" | "Prior proceedings" | "Strategy"


class RetrievalQuery(BaseModel):
    q: str
    target: str  # "judgment" | "statute" | "rules"
    proposition: str


class CitationSlot(BaseModel):
    slot_id: str  # "CIT-001"
    chunk_id_ref: Optional[str] = None
    doc_id: str
    doc_title: str
    section_or_para: str
    rhetorical_role: str  # "statute" | "rule" | judgment role if corpus grows
    chunk_text: str
    proposition: str
    target: str
    score: float = 0.0
    verdict: Optional[str] = None  # filled in by citation_audit: "pass" | "fail"


class DraftSection(BaseModel):
    name: str
    text: str = ""
    slot_ids_used: list[str] = Field(default_factory=list)
    to_provide_count: int = 0


class DefectCheck(BaseModel):
    check_id: str
    status: str  # "ok" | "defect"
    severity: str  # "blocking" | "warning"
    detail: str
    fix_hint: str = ""


class PetitionState(BaseModel):
    case_id: str
    bench: str = "Jabalpur"  # "Jabalpur" | "Indore" | "Gwalior"
    registration: str = "M.Cr.C."

    # --- intake ---
    source_files: list[str] = Field(default_factory=list)
    page_texts: dict[str, str] = Field(default_factory=dict)  # "1" -> ocr text
    facts: dict[str, FactValue] = Field(default_factory=dict)
    evidence_items: list[EvidenceItem] = Field(default_factory=list)
    co_accused: list[CoAccused] = Field(default_factory=list)
    fir_date: Optional[str] = None
    regime: Optional[str] = None  # "pre_bnss" | "post_bnss"

    # --- lawyer gate ---
    gap_list: list[GapItem] = Field(default_factory=list)
    advocate_questions: list[str] = Field(default_factory=list)
    advocate_answers: dict[str, str] = Field(default_factory=dict)
    prior_applications: list[PriorApplication] = Field(default_factory=list)
    criminal_antecedents: Optional[str] = None
    grounds_emphasis: list[str] = Field(default_factory=list)
    undertakings: list[str] = Field(default_factory=list)
    personal_hardship: Optional[str] = None
    lawyer_gate_rounds: int = 0
    awaiting_advocate: bool = False

    # --- statute routing ---
    sections_charged: list[str] = Field(default_factory=list)
    candidates: list[str] = Field(default_factory=list)
    unmapped_sections: list[str] = Field(default_factory=list)
    section_map: list[dict] = Field(default_factory=list)
    petition_type: Optional[str] = None
    routing_reason: Optional[str] = None

    # --- evidence judge ---
    custody_days: Optional[int] = None
    default_bail_due: Optional[bool] = None

    # --- retrieval ---
    grounds: list[str] = Field(default_factory=list)
    retrieval_queries: list[RetrievalQuery] = Field(default_factory=list)
    retrieval_iteration: int = 0
    max_retrieval_iterations: int = 3
    judge_notes: list[str] = Field(default_factory=list)
    slots: list[CitationSlot] = Field(default_factory=list)

    # --- drafting ---
    draft_sections: dict[str, DraftSection] = Field(default_factory=dict)
    draft_retry_count: int = 0
    max_draft_retries: int = 2

    # --- citation audit ---
    citation_verdicts: dict[str, dict] = Field(default_factory=dict)  # slot_id -> verdict dict

    # --- defect judge ---
    defect_checks: list[DefectCheck] = Field(default_factory=list)

    # --- export ---
    final_document_path: Optional[str] = None
    final_docx_path: Optional[str] = None

    # --- control ---
    status: str = "intake"
    error: Optional[str] = None
