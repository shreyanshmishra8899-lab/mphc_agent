"""evidence_judge: pure rules. No prompt file - unlike defect_judge this node
has nothing genuinely ambiguous to ask an LLM about; presence/absence of a
report and presence/absence of a s.63 BSA / s.65B Evidence Act certificate
are booleans intake.py already committed to, and custody-day arithmetic must
be exact, not model-generated (see rules/custody_math.py).

Turns those booleans into (a) candidate grounds text for drafting, and
(b) a custody/default-bail computation for the routing/grounds record.
"""
from __future__ import annotations

import re
from datetime import date

from mpmars.rules.custody_math import is_default_bail_due, parse_date_or_none

# Bare section numbers (either regime, suffix stripped) conventionally
# punished with death, life imprisonment, or >=10 years - i.e. the 90-day
# default-bail bracket under CrPC s.167(2)(a)(i) / BNSS s.187(3)(i). This is
# a drafting heuristic, not a sentencing table; the advocate must confirm it
# against the actual charge.
SERIOUS_OFFENCE_SECTIONS = {
    "302", "103", "103(1)",  # murder
    "304", "105",  # culpable homicide
    "304B", "304-B", "80",  # dowry death
    "376", "64",  # rape
    "395", "310",  # dacoity
    "397", "311",
}
_SECTION_SUFFIX_RE = re.compile(r"\b(IPC|BNS|CrPC|BNSS|IEA|BSA)\b", re.IGNORECASE)
_SECTION_NO_RE = re.compile(r"\d{1,3}(?:\(\d+\))?(?:-?[A-Z])?")


def _bare_sections(raw: str) -> list[str]:
    """'302/34 IPC' -> ['302', '34']; 's.304-B IPC' -> ['304-B']; '103(1) BNS' -> ['103(1)']."""
    text = _SECTION_SUFFIX_RE.sub(" ", str(raw or ""))
    return _SECTION_NO_RE.findall(text)


def _fact_value(facts: dict, key: str) -> str | None:
    return (facts.get(key) or {}).get("value")


def _is_serious(sections_charged: list[str]) -> bool:
    return any(num in SERIOUS_OFFENCE_SECTIONS for s in sections_charged for num in _bare_sections(s))


def _evidence_grounds(evidence_items: list[dict], checklist_items: dict) -> list[str]:
    grounds = []
    for item in evidence_items:
        item_id = item.get("item_id")
        label = item.get("label") or checklist_items.get(item_id, {}).get("label", item_id)
        page_ref = item.get("page_ref")
        ref_tag = f" [{page_ref}]" if page_ref else ""
        # only forensic/medical *reports* can be "missing"; documents the
        # chargesheet lists (bank statements, agreements) are not reports
        is_report = "report" in label.lower() or (
            item_id in checklist_items and not checklist_items[item_id].get("electronic"))
        if is_report and not item.get("report_present"):
            grounds.append(f"The {label} does not form part of the material filed with the chargesheet{ref_tag}.")
        is_electronic = item.get("electronic") or checklist_items.get(item_id, {}).get("electronic")
        if is_electronic and item.get("s63_bsa_certificate") is not True:
            grounds.append(
                f"The prosecution relies on {label} without a certificate under section 63 of the "
                f"Bharatiya Sakshya Adhiniyam / section 65B of the Indian Evidence Act on record{ref_tag}."
            )
    return grounds


def run(state: dict) -> dict:
    from mpmars.rules import checklist as checklist_mod

    facts = state.get("facts") or {}
    sections_charged = state.get("sections_charged") or []
    evidence_items = state.get("evidence_items") or []
    grounds = list(state.get("grounds") or [])

    evidence_checklist_items = checklist_mod.evidence_checklist()
    grounds.extend(g for g in _evidence_grounds(evidence_items, evidence_checklist_items) if g not in grounds)

    custody_days = None
    default_bail_due = None
    date_of_arrest = _fact_value(facts, "date_of_arrest")
    chargesheet_filed_status = (_fact_value(facts, "chargesheet_filed_status") or "").strip().lower()
    if parse_date_or_none(date_of_arrest):
        # free text lifted from the chargesheet, not an enum - match on
        # keywords, same as statute_route.rule_candidates
        cs_not_filed = any(kw in chargesheet_filed_status for kw in
                           ("not_filed", "not filed", "not yet", "false", "pending", "awaited"))
        chargesheet_filed = (not cs_not_filed) and (
            "filed" in chargesheet_filed_status or chargesheet_filed_status in ("yes", "true"))
        result = is_default_bail_due(
            date_of_arrest,
            is_serious_offence=_is_serious(sections_charged),
            chargesheet_filed=chargesheet_filed,
        )
        custody_days = result["custody_days"]
        default_bail_due = result["default_bail_due"]
        note = (f"The applicant has been in custody for {custody_days} days as on "
                f"{date.today().isoformat()} (computed from date of arrest {date_of_arrest}).")
        if note not in grounds:
            grounds.append(note)
        if default_bail_due:
            due_note = (f"The statutory period under the default-bail provision "
                        f"({result['threshold_days']} days) has expired without the chargesheet "
                        f"being filed; the applicant is entitled to default bail as of right.")
            if due_note not in grounds:
                grounds.append(due_note)

    return {
        "grounds": grounds,
        "custody_days": custody_days,
        "default_bail_due": default_bail_due,
        "status": "evidence_checked",
    }
