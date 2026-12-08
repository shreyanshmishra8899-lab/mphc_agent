"""StateGraph wiring + conditional edges.

Runtime order (differs slightly from the nodes/ directory listing, which is
alphabetical-ish rather than an execution order - see the note in
lawyer_gate.py for why statute_route runs first):

    intake -> statute_route -> lawyer_gate --[gap]--> END (resume later)
                                          --[clear]--> evidence_judge
    evidence_judge -> retrieval -> drafting -> citation_audit
    citation_audit --[bad citation & budget left]--> retrieval (loop)
                    --[else]--> defect_judge
    defect_judge --[fixable blocking defect & budget left]--> drafting (loop)
                 --[else]--> export -> END

The human-in-the-loop step (lawyer_gate) does not use LangGraph's interrupt()
primitive: it just returns `awaiting_advocate=True` and the graph ends. The
API layer (api/main.py) persists that state, later merges the advocate's
answers into `advocate_answers`, and re-invokes the graph from the same
state - lawyer_gate is idempotent, so this is equivalent to a resume without
depending on a checkpointer.
"""
from __future__ import annotations

from typing import Any, TypedDict

from langgraph.graph import StateGraph, END

from mpmars.nodes import (
    intake, statute_route, lawyer_gate, evidence_judge, retrieval,
    drafting, citation_audit, defect_judge, export,
)

FIXABLE_BY_REDRAFT = {"D2", "D6", "D7", "D9"}


class GraphState(TypedDict, total=False):
    case_id: str
    bench: str
    registration: str
    source_files: list
    page_texts: dict
    intake_ok: bool
    facts: dict
    evidence_items: list
    co_accused: list
    fir_date: Any
    regime: Any
    gap_list: list
    advocate_questions: list
    advocate_answers: dict
    criminal_antecedents: Any
    grounds_emphasis: list
    undertakings: list
    personal_hardship: Any
    lawyer_gate_rounds: int
    awaiting_advocate: bool
    sections_charged: list
    candidates: list
    unmapped_sections: list
    section_map: list
    petition_type: Any
    routing_reason: Any
    custody_days: Any
    default_bail_due: Any
    grounds: list
    retrieval_queries: list
    retrieval_iteration: int
    max_retrieval_iterations: int
    judge_notes: list
    slots: list
    rejected_chunks: list
    draft_sections: dict
    draft_retry_count: int
    max_draft_retries: int
    citation_verdicts: dict
    defect_checks: list
    final_document_path: Any
    final_docx_path: Any
    status: str
    error: Any


def _after_lawyer_gate(state: GraphState) -> str:
    return "end" if state.get("awaiting_advocate") else "continue"


def _after_citation_audit(state: GraphState) -> str:
    slots = state.get("slots") or []
    draft_sections = state.get("draft_sections") or {}
    used_ids = {sid for s in draft_sections.values() for sid in s.get("slot_ids_used", [])}
    has_failed_used_slot = any(s["slot_id"] in used_ids and s.get("verdict") == "fail" for s in slots)
    iteration = state.get("retrieval_iteration", 0)
    max_iterations = state.get("max_retrieval_iterations", 3)
    if has_failed_used_slot and iteration < max_iterations:
        return "retry_retrieval"
    return "defect_judge"


def _after_defect_judge(state: GraphState) -> str:
    checks = state.get("defect_checks") or []
    # D6 counts [TO PROVIDE] placeholders in the whole document, but most come
    # from missing facts in the boilerplate (cause title, affidavit) that a
    # redraft cannot fill - only retry for D6 if the LLM-drafted sections
    # themselves contain placeholders, otherwise it burns redraft passes.
    drafted_placeholders = sum((s or {}).get("to_provide_count", 0)
                               for s in (state.get("draft_sections") or {}).values())
    fixable = [c for c in checks if c.get("status") == "defect" and c.get("severity") == "blocking"
               and c.get("check_id") in FIXABLE_BY_REDRAFT
               and (c.get("check_id") != "D6" or drafted_placeholders > 0)]
    # draft_retry_count is incremented on every drafting pass, including the
    # first, so it counts drafts; retries used so far is one less.
    retries_used = max(state.get("draft_retry_count", 0) - 1, 0)
    max_retries = state.get("max_draft_retries", 2)
    if fixable and retries_used < max_retries:
        return "retry_drafting"
    return "export"


def build_graph():
    g = StateGraph(GraphState)

    g.add_node("intake", intake.run)
    g.add_node("statute_route", statute_route.run)
    g.add_node("lawyer_gate", lawyer_gate.run)
    g.add_node("evidence_judge", evidence_judge.run)
    g.add_node("retrieval", retrieval.run)
    g.add_node("drafting", drafting.run)
    g.add_node("citation_audit", citation_audit.run)
    g.add_node("defect_judge", defect_judge.run)
    g.add_node("export", export.run)

    g.set_entry_point("intake")
    g.add_edge("intake", "statute_route")
    g.add_edge("statute_route", "lawyer_gate")
    g.add_conditional_edges("lawyer_gate", _after_lawyer_gate, {"end": END, "continue": "evidence_judge"})
    g.add_edge("evidence_judge", "retrieval")
    g.add_edge("retrieval", "drafting")
    g.add_edge("drafting", "citation_audit")
    g.add_conditional_edges("citation_audit", _after_citation_audit,
                             {"retry_retrieval": "retrieval", "defect_judge": "defect_judge"})
    g.add_conditional_edges("defect_judge", _after_defect_judge,
                             {"retry_drafting": "drafting", "export": "export"})
    g.add_edge("export", END)

    return g.compile()


_compiled = None


def get_graph():
    global _compiled
    if _compiled is None:
        _compiled = build_graph()
    return _compiled
