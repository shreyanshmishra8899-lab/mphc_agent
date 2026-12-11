"""citation_audit: verifies every [[CIT-xxx]] slot actually used in the draft
against its source text before the draft ever reaches defect_judge.

`verify_slot()` is the single-slot check. nodes/retrieval.py calls it as
candidates are found, so the drafter is only ever offered authorities that
already passed; this node then audits whatever used slot is still unverified
(e.g. when the per-pass audit budget in retrieval ran out).

Judgments use prompts/citation_audit_verify.md (is it the court's holding, on
the same relief?). Statutes and court rules use
prompts/citation_audit_verify_statute.md (is this the operative provision?) -
the judgment prompt cannot be satisfied by statute text.
"""
from __future__ import annotations

from mpmars import llm, promptlib

_NON_JUDGMENT_ROLES = ("statute", "rule")


def _used_slot_ids(draft_sections: dict) -> set[str]:
    used = set()
    for section in draft_sections.values():
        used.update(section.get("slot_ids_used", []))
    return used


def _court_label(rhetorical_role: str) -> str:
    return {"statute": "Statute", "rule": "MP High Court Rules"}.get(rhetorical_role, "Court")


def _derive_verdict(result: dict, role: str) -> str:
    """Recompute pass/fail from the model's own field answers rather than
    trusting its `verdict` string, which a 7B model gets inconsistent."""
    if role in _NON_JUDGMENT_ROLES:
        if "entails" in result and "is_operative" in result:
            return "pass" if (str(result["entails"]).lower() in ("yes", "partly")
                              and result["is_operative"] is True
                              and result.get("same_relief") is not False) else "fail"
    elif "entails" in result and "is_holding" in result:
        return "pass" if (str(result["entails"]).lower() == "yes"
                          and result["is_holding"] is True
                          and result.get("same_relief") is not False) else "fail"
    return "pass" if str(result.get("verdict", "")).lower() == "pass" else "fail"


def verify_slot(slot: dict) -> dict:
    role = slot["rhetorical_role"]
    if role in _NON_JUDGMENT_ROLES:
        prompt = promptlib.render(
            "citation_audit_verify_statute",
            proposition=slot["proposition"],
            section=slot["section_or_para"],
            instrument=slot["doc_title"],
            court=_court_label(role),
            paragraph=slot["chunk_text"],
        )
    else:
        prompt = promptlib.render(
            "citation_audit_verify",
            proposition=slot["proposition"],
            case_name=slot["doc_title"],
            citation=slot["section_or_para"],
            court=_court_label(role),
            para_no=slot["section_or_para"],
            rhetorical_role=role,
            paragraph=slot["chunk_text"],
        )
    try:
        result = llm.complete_json(prompt)
    except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
        return {"verdict": "fail", "reason": f"audit unavailable: {exc}"}
    if not isinstance(result, dict):
        return {"verdict": "fail", "reason": "audit returned a non-object reply"}
    result["verdict"] = _derive_verdict(result, role)
    return result


def run(state: dict) -> dict:
    slots = list(state.get("slots") or [])
    draft_sections = state.get("draft_sections") or {}
    citation_verdicts = dict(state.get("citation_verdicts") or {})
    judge_notes = list(state.get("judge_notes") or [])

    used_ids = _used_slot_ids(draft_sections)
    slots_by_id = {s["slot_id"]: s for s in slots}

    new_failures = []
    for slot_id in sorted(used_ids):
        slot = slots_by_id.get(slot_id)
        if not slot or slot_id in citation_verdicts:
            continue
        result = verify_slot(slot)
        citation_verdicts[slot_id] = result
        slot["verdict"] = result["verdict"]
        if slot["verdict"] != "pass":
            new_failures.append((slot_id, slot["proposition"], result.get("reason", "unspecified")))

    for slot_id, proposition, reason in new_failures:
        note = (f"Citation {slot_id} for the proposition \"{proposition}\" failed verification "
                f"({reason}). Find a better authority for this point or drop it.")
        if note not in judge_notes:
            judge_notes.append(note)

    return {
        "slots": list(slots_by_id.values()),
        "citation_verdicts": citation_verdicts,
        "judge_notes": judge_notes,
        "status": "citation_audited",
    }
