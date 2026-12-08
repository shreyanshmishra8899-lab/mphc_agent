"""statute_route: rules first, LLM tiebreak.

Rules decide the candidate petition type(s) from facts already extracted
(custody_status, chargesheet_filed_status) and map old<->new regime section
numbers via the CSV tables in corpus/mappings/. The LLM (prompts/
statute_route_tiebreak.md) is only consulted when the rules leave more than
one live candidate, or when a section number could not be found in the CSV
tables - and even then it must answer "UNCERTAIN" rather than invent a
mapping.
"""
from __future__ import annotations

import json

from mpmars import llm, promptlib
from mpmars.rules.section_maps import map_all_sections
from mpmars.rules.custody_math import is_default_bail_due, parse_date_or_none
from mpmars.nodes.lawyer_gate import merge_advocate_answers


def _fact_value(facts: dict, key: str) -> str | None:
    entry = facts.get(key) or {}
    return entry.get("value")


def rule_candidates(facts: dict, regime: str | None) -> dict:
    """Pure rule pass: no LLM. Returns {candidates, petition_type_guess, reason}."""
    custody_status = (_fact_value(facts, "custody_status") or "").strip().lower()
    chargesheet_filed = (_fact_value(facts, "chargesheet_filed_status") or "").strip().lower()
    date_of_arrest = _fact_value(facts, "date_of_arrest")

    candidates: list[str] = []

    # custody_status/chargesheet_filed_status are free text lifted from the
    # chargesheet by the LLM, not an enum - match on keywords, not equality.
    # check the negative phrasings first: "not arrested" / "not in custody"
    # contain the positive keywords "arrest" / "custody"
    not_arrested = (not custody_status) or any(kw in custody_status for kw in
                     ("not_arrested", "not arrested", "not in custody", "not yet arrested",
                      "absconding", "at large", "anticipat", "apprehend", "released"))
    in_custody = (not not_arrested) and any(kw in custody_status for kw in
                     ("custody", "arrest", "jail", "incarcerat", "detention", "remand"))
    cs_not_filed = any(kw in chargesheet_filed for kw in
                       ("not_filed", "not filed", "not yet", "false", "pending", "awaited"))
    cs_filed = ("filed" in chargesheet_filed) and not cs_not_filed

    if in_custody:
        candidates.append("regular_bail")
        if parse_date_or_none(date_of_arrest) and cs_not_filed:
            due = is_default_bail_due(date_of_arrest, is_serious_offence=True, chargesheet_filed=False)
            if due["default_bail_due"]:
                candidates.append("default_bail")
    if not_arrested and not in_custody:
        candidates.append("anticipatory_bail")
    candidates.append("quashing_482")  # always a live candidate; advocate/LLM narrows it down

    if not candidates:
        candidates = ["anticipatory_bail", "regular_bail", "quashing_482"]

    guess = candidates[0] if len(candidates) == 1 else None
    reason = (
        f"rule engine: custody_status='{custody_status or 'TO_PROVIDE'}', "
        f"chargesheet_filed_status='{chargesheet_filed or 'TO_PROVIDE'}'"
    )
    return {"candidates": candidates, "petition_type_guess": guess, "reason": reason}


def _llm_tiebreak(facts: dict, candidates: list[str], unmapped_sections: list[str], regime: str | None) -> dict:
    prompt = promptlib.render(
        "statute_route_tiebreak",
        facts_json=json.dumps(facts, ensure_ascii=False, indent=2),
        candidates=json.dumps(candidates),
        unmapped_sections=json.dumps(unmapped_sections),
        regime=regime or "unknown",
    )
    try:
        result = llm.complete_json(prompt)
    except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
        return {"section_map": [], "petition_type": candidates[0], "reason": f"LLM tiebreak unavailable ({exc}); defaulted to first rule candidate."}
    section_map = result.get("section_map", [])
    petition_type = result.get("petition_type") or (candidates[0] if candidates else None)
    reason = result.get("reason", "")
    return {"section_map": section_map, "petition_type": petition_type, "reason": reason}


def run(state: dict) -> dict:
    # Apply the advocate's answers before routing, not only in lawyer_gate:
    # on a resumed run an answered custody_status / chargesheet status must
    # be able to change the petition type.
    facts = merge_advocate_answers(dict(state.get("facts") or {}), state.get("advocate_answers") or {})
    sections_charged = state.get("sections_charged") or []
    regime = state.get("regime")

    mapping = map_all_sections(sections_charged)
    mapped, unmapped = mapping["mapped"], mapping["unmapped"]

    rc = rule_candidates(facts, regime)
    candidates = rc["candidates"]

    section_map = [{"from": m["from"], "to": m["to"]} for m in mapped]

    needs_llm = bool(unmapped) or rc["petition_type_guess"] is None
    if needs_llm:
        tie = _llm_tiebreak(facts, candidates, unmapped, regime)
        section_map += [m for m in tie["section_map"] if m.get("from") not in {s["from"] for s in section_map}]
        petition_type = tie["petition_type"]
        reason = tie["reason"] or rc["reason"]
    else:
        petition_type = rc["petition_type_guess"]
        reason = rc["reason"]

    if petition_type not in candidates and candidates:
        petition_type = candidates[0]

    return {
        "facts": facts,
        "candidates": candidates,
        "unmapped_sections": unmapped,
        "section_map": section_map,
        "petition_type": petition_type,
        "routing_reason": reason,
        "status": "routed",
    }
