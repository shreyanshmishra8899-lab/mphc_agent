"""retrieval: generates targeted queries (prompts/retrieval_query_gen.md) and
runs them through the hybrid BM25+dense index over corpus/processed/.

Runs in a loop with drafting/citation_audit/defect_judge: each pass reads
state["judge_notes"] (gaps flagged by a previous citation_audit/defect_judge
pass) so later iterations chase down exactly what was missing, bounded by
max_retrieval_iterations.
"""
from __future__ import annotations

import json

from mpmars import llm, promptlib
from mpmars.retrieval import hybrid
from mpmars.rules import checklist


def _fact_value(facts: dict, key: str) -> str | None:
    return (facts.get(key) or {}).get("value")


def _key_facts_text(state: dict) -> str:
    facts = state.get("facts") or {}
    keys = ["applicant_name", "fir_number", "police_station", "district", "incident_date",
            "incident_place", "date_of_arrest", "custody_status"]
    lines = [f"{k}: {_fact_value(facts, k)}" for k in keys if _fact_value(facts, k)]
    sections = state.get("sections_charged") or []
    if sections:
        lines.append("sections_charged: " + ", ".join(sections))
    return "\n".join(lines) or "(no verified facts yet)"


def run(state: dict) -> dict:
    petition_type = state.get("petition_type")
    regime = state.get("regime")
    provision = checklist.provision_for(petition_type, regime) if petition_type else "unknown"
    iteration = state.get("retrieval_iteration", 0) + 1
    max_iterations = state.get("max_retrieval_iterations", 3)
    judge_notes = state.get("judge_notes") or []
    grounds_emphasis = state.get("grounds_emphasis") or []

    prompt = promptlib.render(
        "retrieval_query_gen",
        petition_type=petition_type or "bail",
        provision=provision,
        sections_charged=json.dumps(state.get("sections_charged") or []),
        key_facts=_key_facts_text(state),
        grounds_emphasis=json.dumps(grounds_emphasis),
        judge_notes=json.dumps(judge_notes),
        iteration=iteration,
        max_iterations=max_iterations,
    )
    try:
        result = llm.complete_json(prompt)
        queries = result.get("queries", [])
    except (llm.LLMUnavailableError, llm.LLMOutputError):
        # deterministic fallback so the pipeline still produces citable slots
        queries = [{"q": provision, "target": "statute", "proposition": "governing provision"}]
        if judge_notes:
            queries.append({"q": judge_notes[-1], "target": "statute", "proposition": judge_notes[-1]})

    slots = list(state.get("slots") or [])
    existing_chunk_ids = {s["chunk_id_ref"] for s in slots if "chunk_id_ref" in s} if slots else set()
    next_idx = len(slots) + 1

    for query in queries:
        q_text = query.get("q", "")
        target = query.get("target", "statute")
        proposition = query.get("proposition", q_text)
        if not q_text:
            continue
        chunks = hybrid.search(q_text, k=1, target=target)
        for chunk in chunks:
            if chunk["chunk_id"] in existing_chunk_ids:
                continue
            existing_chunk_ids.add(chunk["chunk_id"])
            slot_id = f"CIT-{next_idx:03d}"
            next_idx += 1
            slots.append({
                "slot_id": slot_id,
                "chunk_id_ref": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "doc_title": chunk["doc_title"],
                "section_or_para": chunk["section_or_para"],
                "rhetorical_role": chunk["rhetorical_role"],
                "chunk_text": chunk["text"],
                "proposition": proposition,
                "target": target,
                "score": chunk["score"],
                "verdict": None,
            })

    return {
        "retrieval_queries": queries,
        "retrieval_iteration": iteration,
        "slots": slots,
        "status": "retrieved",
    }
