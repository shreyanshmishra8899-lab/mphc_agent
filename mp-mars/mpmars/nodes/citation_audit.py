"""citation_audit: verifies every [[CIT-xxx]] slot actually used in the draft
against its source chunk text (prompts/citation_audit_verify.md), before the
draft ever reaches defect_judge. The corpus currently holds only statutes and
the MP HC Rules (no judgments), so "is_holding" is read as "is this the live,
operative text of the provision" (not a repealed/omitted marker or a bare
table-of-contents line) and "court" is the source document's type.
"""
from __future__ import annotations

from mpmars import llm, promptlib


def _used_slot_ids(draft_sections: dict) -> set[str]:
    used = set()
    for section in draft_sections.values():
        used.update(section.get("slot_ids_used", []))
    return used


def _court_label(rhetorical_role: str) -> str:
    return {"statute": "Statute", "rule": "MP High Court Rules"}.get(rhetorical_role, "Court")


def run(state: dict) -> dict:
    slots = list(state.get("slots") or [])
    draft_sections = state.get("draft_sections") or {}
    citation_verdicts = dict(state.get("citation_verdicts") or {})
    judge_notes = list(state.get("judge_notes") or [])

    used_ids = _used_slot_ids(draft_sections)
    slots_by_id = {s["slot_id"]: s for s in slots}

    new_failures = []
    for slot_id in used_ids:
        slot = slots_by_id.get(slot_id)
        if not slot or slot_id in citation_verdicts:
            continue
        prompt = promptlib.render(
            "citation_audit_verify",
            proposition=slot["proposition"],
            case_name=slot["doc_title"],
            citation=slot["section_or_para"],
            court=_court_label(slot["rhetorical_role"]),
            para_no=slot["section_or_para"],
            rhetorical_role=slot["rhetorical_role"],
            paragraph=slot["chunk_text"],
        )
        try:
            result = llm.complete_json(prompt)
        except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
            result = {"verdict": "fail", "reason": f"audit unavailable: {exc}"}

        citation_verdicts[slot_id] = result
        slot["verdict"] = result.get("verdict", "fail")
        if slot["verdict"] != "pass":
            new_failures.append((slot_id, slot["proposition"], result.get("reason", "unspecified")))

    for slot_id, proposition, reason in new_failures:
        note = (f"Citation {slot_id} for the proposition \"{proposition}\" failed verification "
                f"({reason}). Find a better authority for this point or drop it.")
        if note not in judge_notes:
            judge_notes.append(note)

    updated_slots = list(slots_by_id.values())

    return {
        "slots": updated_slots,
        "citation_verdicts": citation_verdicts,
        "judge_notes": judge_notes,
        "status": "citation_audited",
    }
