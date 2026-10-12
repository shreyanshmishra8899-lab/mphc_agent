"""drafting: writes the narrative sections of the petition (prompts/
drafting_section.md). Structural boilerplate (cause title, memo of parties,
affidavit, verification, prayer...) is assembled deterministically in
export.py from the checklist + facts, since it needs no creative drafting.
Only "facts" and "grounds" (and "custody_computation" for a default-bail
application) genuinely need an LLM pass with page-referenced facts and
candidate authorities.

The model is shown authorities by slot tag only - never a case name - and its
output is cleaned afterwards (_clean_section): a case name it types anyway is
turned back into that slot's tag so it gets audited and resolved like any
other citation, echoed prompt lines are dropped, and repeated paragraphs are
removed.
"""
from __future__ import annotations

import re
from datetime import date

from mpmars import llm, promptlib
from mpmars.rules import checklist

TO_PROVIDE_RE = re.compile(r"\[TO PROVIDE", re.IGNORECASE)
SLOT_TAG_RE = re.compile(r"\[\[(CIT-\d+)\]\]")
_NUMBERED_RE = re.compile(r"^(\s*)(\d{1,3})([.)])\s+(.*)$")
_ECHO_RE = re.compile(r"proposition it supports|\(supports:|^\s*\[\[CIT-\d+\]\]\s*[-:(]", re.IGNORECASE)
_DATE_SUFFIX = r"\s+on\s+\d{1,2}\s+[A-Za-z]+,?\s+\d{4}\s*$"
_COURT_SUFFIX = r"(?:\s*,?\s*(?:Supreme Court of India|High Court of Madhya Pradesh|Madhya Pradesh High Court))?"

LLM_SECTIONS_BY_TYPE = {
    "anticipatory_bail": ["facts", "grounds"],
    "regular_bail": ["facts", "grounds"],
    "default_bail": ["facts", "custody_computation", "grounds"],
    "quashing_482": ["facts", "grounds"],
}

SECTION_RULES = {
    "facts": "State the facts of the case in brief, in numbered paragraphs, based only on "
             "verified facts with page references (Ch.X R.45(b), MP HC Rules 2008). Facts only: "
             "no arguments, no grounds and no authorities in this section.",
    "grounds": "State the grounds, numbered serially, supporting the relief sought "
               "(Ch.X R.45(c), MP HC Rules 2008). Where a ground relies on an authority, cite its slot tag. "
               "Do not restate the facts at length.",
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


def _authority_kind(slot: dict) -> str:
    role = slot.get("rhetorical_role")
    if role in ("statute", "rule"):
        return f"provision {slot['section_or_para']}"  # a section number is not a case name
    return "a reported judgment"


def _slots_text(slots: list[dict]) -> str:
    lines = []
    for s in slots:
        if s.get("verdict") == "fail":
            continue  # already disproved by citation_audit; never re-offer it
        lines.append(f"[[{s['slot_id']}]] (supports: {s['proposition']}; kind: {_authority_kind(s)})")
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


def _find_date(text: str | None) -> date | None:
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})|(\d{1,2})[-/.](\d{1,2})[-/.](\d{4})", text or "")
    if not m:
        return None
    try:
        if m.group(1):
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return date(int(m.group(6)), int(m.group(5)), int(m.group(4)))
    except ValueError:
        return None


def _case_status_text(state: dict) -> str:
    """System-computed status the model must not contradict."""
    facts = state.get("facts") or {}
    arrest = (facts.get("date_of_arrest") or {}).get("value")
    cs_status = (facts.get("chargesheet_filed_status") or {}).get("value")
    lines = []
    if state.get("custody_days") is not None:
        lines.append(f"- days in custody as on {date.today().isoformat()}: {state['custody_days']} "
                     f"(arrest: {arrest})")
    arrest_d, cs_d = _find_date(arrest), _find_date(cs_status)
    if arrest_d and cs_d:
        lines.append(f"- chargesheet filed {(cs_d - arrest_d).days} days after arrest")
    elif cs_status:
        lines.append(f"- chargesheet status: {cs_status}")
    due = state.get("default_bail_due")
    lines.append(f"- default bail due on the statutory period: {'YES' if due else 'NO'}")
    return "\n".join(lines)


def _title_pattern(doc_title: str) -> re.Pattern | None:
    """Regex for a judgment's party names as a model might re-type them
    (spacing/punctuation varies), with optional court / date suffixes."""
    party = re.sub(_DATE_SUFFIX, "", doc_title).strip()
    tokens = party.split()
    if len(party) < 8 or len(tokens) < 2:
        return None
    body = r"\s*".join(re.escape(t) for t in tokens)
    date_opt = r"(?:\s*,?\s*\(?\s*on\s+\d{1,2}\s+[A-Za-z]+,?\s+\d{4}\)?)?"
    # a typed citation may put the date and the court in either order
    return re.compile(body + _COURT_SUFFIX + date_opt + _COURT_SUFFIX, re.IGNORECASE)


def _norm(line: str) -> str:
    line = re.sub(r"\[[^\]]*\]", " ", line)  # page refs and slot tags
    return " ".join(re.sub(r"[^a-z0-9 ]+", "", line.lower()).split())


def _clean_section(text: str, slots: list[dict]) -> str:
    # a case name the model typed itself becomes that slot's tag again
    for s in slots:
        if s.get("rhetorical_role") in ("statute", "rule"):
            continue
        pattern = _title_pattern(s.get("doc_title", ""))
        if pattern:
            text = pattern.sub(f"[[{s['slot_id']}]]", text)

    kept, seen = [], set()
    for line in text.splitlines():
        if _ECHO_RE.search(line):
            continue  # the model copied a line of the authorities list
        m = _NUMBERED_RE.match(line)
        key = _norm(m.group(4) if m else line)
        if len(key) > 30 and key in seen:
            continue  # same paragraph again
        seen.add(key)
        kept.append(line)

    # renumber numbered paragraphs 1..n after removals
    out, n = [], 0
    for line in kept:
        m = _NUMBERED_RE.match(line)
        if m:
            n += 1
            line = f"{m.group(1)}{n}{m.group(3)} {m.group(4)}"
        out.append(line)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip()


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
    case_status = _case_status_text(state)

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
            case_status=case_status,
        )
        try:
            text = _clean_section(llm.complete(prompt, temperature=0.1), slots)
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
