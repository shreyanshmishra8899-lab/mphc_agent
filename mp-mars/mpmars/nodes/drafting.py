"""drafting: writes the narrative sections of the petition (prompts/
drafting_section.md). Structural boilerplate (cause title, memo of parties,
affidavit, verification, prayer...) is assembled deterministically in
export.py from the checklist + facts, since it needs no creative drafting.
Only "facts" and "grounds" (and "custody_computation" for a default-bail
application) genuinely need an LLM pass with page-referenced facts and
candidate authorities.
"""
from __future__ import annotations

import re

from mpmars import llm, promptlib
from mpmars.rules import checklist

TO_PROVIDE_RE = re.compile(r"\[TO PROVIDE", re.IGNORECASE)
SLOT_TAG_RE = re.compile(r"\[\[CIT-\d+\]\]")

LLM_SECTIONS_BY_TYPE = {
    "anticipatory_bail": ["facts", "grounds"],
    "regular_bail": ["facts", "grounds"],
    "default_bail": ["facts", "custody_computation", "grounds"],
    "quashing_482": ["facts", "grounds"],
}

SECTION_RULES = {
    "facts": "State the facts of the case in brief, in numbered paragraphs, based only on "
             "verified facts with page references (Ch.X R.45(b), MP HC Rules 2008).",
    "grounds": "State the grounds, numbered serially, supporting the relief sought "
               "(Ch.X R.45(c), MP HC Rules 2008). Where a ground relies on an authority, cite its slot tag.",
    "custody_computation": "State the date of arrest, the statutory default-bail period applicable, "
                            "and the number of days elapsed in custody, in numbered paragraphs, establishing "
                            "entitlement to default bail.",
}


def _fact_lines(facts: dict) -> str:
    lines = []
    for key, entry in facts.items():
        if entry.get("source") == "extracted" and entry.get("value") and entry.get("page_ref"):
            lines.append(f"{key.replace('_', ' ')}: {entry['value']} [{entry['page_ref']}]")
    return "\n".join(lines) or "(no chargesheet-sourced facts with page references were extracted)"


def _slots_text(slots: list[dict]) -> str:
    lines = []
    for s in slots:
        if s.get("verdict") == "fail":
            continue  # already disproved by citation_audit; never re-offer it
        lines.append(
            f"[[{s['slot_id']}]] Proposition it supports: {s['proposition']} "
            f"(source: {s['doc_title']}, {s['section_or_para']})"
        )
    return "\n".join(lines) or "(no authorities retrieved yet)"


def _lawyer_inputs_text(state: dict) -> str:
    advocate_answers = state.get("advocate_answers") or {}
    parts = []
    for field, answer in advocate_answers.items():
        parts.append(f"{field.replace('_', ' ')}: {answer}")
    judge_notes = state.get("judge_notes") or []
    if judge_notes:
        parts.append("[System note - address before finalising]: " + "; ".join(judge_notes))
    return "\n".join(parts) or "(no advocate instructions on file yet)"


def run(state: dict) -> dict:
    petition_type = state.get("petition_type")
    bench = state.get("bench", "Jabalpur")
    registration = state.get("registration", "M.Cr.C.")
    facts = state.get("facts") or {}
    slots = state.get("slots") or []
    grounds = state.get("grounds") or []
    grounds_emphasis = state.get("grounds_emphasis") or []

    all_grounds = grounds + [g for g in grounds_emphasis if g not in grounds]

    section_names = LLM_SECTIONS_BY_TYPE.get(petition_type, ["facts", "grounds"])
    facts_text = _fact_lines(facts)
    slots_text = _slots_text(slots)
    lawyer_inputs_text = _lawyer_inputs_text(state)
    grounds_text = "\n".join(f"- {g}" for g in all_grounds) or "(no grounds identified yet)"

    draft_sections = dict(state.get("draft_sections") or {})

    for section_name in section_names:
        prompt = promptlib.render(
            "drafting_section",
            petition_type=checklist.petition_type(petition_type)["label"] if petition_type else "bail",
            bench=bench,
            registration=registration,
            section_name=section_name,
            section_rules=SECTION_RULES.get(section_name, ""),
            facts_with_refs=facts_text,
            slots=slots_text,
            grounds=grounds_text,
            lawyer_inputs=lawyer_inputs_text,
        )
        try:
            text = llm.complete(prompt, temperature=0.1)
        except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
            text = f"[TO PROVIDE: drafting failed for section '{section_name}' - {exc}]"

        draft_sections[section_name] = {
            "name": section_name,
            "text": text.strip(),
            "slot_ids_used": sorted(set(SLOT_TAG_RE.findall(text))),
            "to_provide_count": len(TO_PROVIDE_RE.findall(text)),
        }

    return {
        "draft_sections": draft_sections,
        "draft_retry_count": state.get("draft_retry_count", 0) + 1,
        "status": "drafted",
    }
