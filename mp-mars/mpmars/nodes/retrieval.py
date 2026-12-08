"""retrieval: generates targeted queries (prompts/retrieval_query_gen.md) and
runs them through the hybrid BM25+dense index over corpus/processed/.

Runs in a loop with drafting/citation_audit/defect_judge: each pass reads
state["judge_notes"] (gaps flagged by a previous citation_audit/defect_judge
pass) so later iterations chase down exactly what was missing, bounded by
max_retrieval_iterations.
"""
from __future__ import annotations

import json
import re
from itertools import islice

from mpmars import llm, promptlib
from mpmars.nodes import citation_audit
from mpmars.retrieval import hybrid, kanoon
from mpmars.retrieval.ingest import section_text
from mpmars.rules import checklist

MAX_QUERIES = 4
MAX_JUDGMENT_CANDIDATES = 3   # judgments tried per query, in Kanoon's order, until one passes audit
MAX_LOCAL_CANDIDATES = 2      # statute/rule hits tried per query
MAX_AUDITS_PER_PASS = 8       # bounds LLM calls: each audit is minutes on CPU

# term prefixed to every Kanoon query so results are about the right relief
RELIEF_TERM = {
    "regular_bail": "bail",
    "anticipatory_bail": "anticipatory bail",
    "default_bail": "default bail",
    "quashing_482": "quashing of FIR",
}

_NAME_FACT_KEYS = ("applicant_name", "complainant_name", "investigating_officer")
_OTHER_PRIVATE_FACT_KEYS = ("applicant_address", "fir_number")


def _fact_value(facts: dict, key: str) -> str | None:
    return (facts.get(key) or {}).get("value")


def _scrub(query: str, state: dict) -> str:
    """Removes party names and FIR particulars from a query before it is sent
    to an external service (Indian Kanoon). Judgment search only needs the
    legal proposition."""
    facts = state.get("facts") or {}
    names = [_fact_value(facts, k) for k in _NAME_FACT_KEYS]
    names += [c.get("name") for c in state.get("co_accused") or []]
    private = [_fact_value(facts, k) for k in _OTHER_PRIVATE_FACT_KEYS]
    for name in names:
        if name:
            private.append(name)
            private.extend(w for w in re.findall(r"\w+", name) if len(w) >= 3)
    for value in sorted({str(v) for v in private if v}, key=len, reverse=True):
        query = re.sub(r"(?<!\w)" + re.escape(value) + r"(?!\w)", " ", query, flags=re.IGNORECASE)
    return " ".join(query.split())


def _focused_text(chunk: dict) -> str:
    """What the auditor and drafter see for a hit. A statute page holds many
    sections, so cut out the one the hit was labelled with; judgments already
    arrive as focused passages from kanoon.py."""
    if chunk.get("rhetorical_role") == "statute":
        return section_text(chunk["text"], chunk["section_or_para"])
    return chunk["text"]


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
        queries = [q for q in (result.get("queries") or []) if isinstance(q, dict)]
    except (llm.LLMUnavailableError, llm.LLMOutputError):
        # deterministic fallback so the pipeline still produces citable slots
        queries = [{"q": provision, "target": "statute", "proposition": "governing provision"}]
        if judge_notes:
            queries.append({"q": judge_notes[-1], "target": "statute", "proposition": judge_notes[-1]})

    slots = list(state.get("slots") or [])
    citation_verdicts = dict(state.get("citation_verdicts") or {})
    rejected = list(state.get("rejected_chunks") or [])
    seen_chunk_ids = {s["chunk_id_ref"] for s in slots if "chunk_id_ref" in s} | set(rejected)
    next_idx = len(slots) + len(rejected) + 1  # rejected candidates burn a slot id too
    audits_left = MAX_AUDITS_PER_PASS
    relief = RELIEF_TERM.get(petition_type, "bail")

    def _candidates(q_text: str, target: str):
        if target == "judgment" and kanoon.is_configured():
            # the local corpus has no judgments; these come from Indian Kanoon
            query_text = f"{relief} {_scrub(q_text, state)}"
            try:
                yield from islice(kanoon.candidates(query_text, exclude_ids=seen_chunk_ids),
                                  MAX_JUDGMENT_CANDIDATES)
            except kanoon.KanoonUnavailableError:
                return
        else:
            effective = "statute" if target == "judgment" else target  # no Kanoon: fall back to statutes
            yield from hybrid.search(q_text, k=MAX_LOCAL_CANDIDATES, target=effective)

    if not queries:  # model replied but with no usable queries
        queries = [{"q": provision, "target": "statute", "proposition": "governing provision"}]

    for query in queries[:MAX_QUERIES]:
        q_text = str(query.get("q") or "")
        target = query.get("target", "statute")
        proposition = query.get("proposition", q_text)
        if not q_text:
            continue
        for chunk in _candidates(q_text, target):
            if chunk["chunk_id"] in seen_chunk_ids:
                continue
            seen_chunk_ids.add(chunk["chunk_id"])
            slot_id = f"CIT-{next_idx:03d}"
            next_idx += 1
            slot = {
                "slot_id": slot_id,
                "chunk_id_ref": chunk["chunk_id"],
                "doc_id": chunk["doc_id"],
                "doc_title": chunk["doc_title"],
                "section_or_para": chunk["section_or_para"],
                "rhetorical_role": chunk["rhetorical_role"],
                "chunk_text": _focused_text(chunk),
                "proposition": proposition,
                "target": target,
                "score": chunk["score"],
                "source_url": chunk.get("source_url"),
                "verdict": None,
            }
            if audits_left > 0:
                audits_left -= 1
                verdict = citation_audit.verify_slot(slot)
                slot["verdict"] = verdict["verdict"]
                citation_verdicts[slot_id] = verdict
                if slot["verdict"] != "pass":
                    rejected.append(chunk["chunk_id"])
                    continue  # try the next candidate for this query
            slots.append(slot)  # verified, or audit budget spent (audited later if used)
            break

    return {
        "retrieval_queries": queries,
        "retrieval_iteration": iteration,
        "slots": slots,
        "citation_verdicts": citation_verdicts,
        "rejected_chunks": rejected,
        "status": "retrieved",
    }
