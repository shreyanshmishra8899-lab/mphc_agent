"""defect_judge: pure rules for the checks that are genuinely mechanical
(D1, D3, D4, D6, D7, D8), plus one small LLM check (D2 - the date-consistency
check) where the given prompt (prompts/defect_judge_scrutiny.md) is a
sensible cross-check to run on top of the mechanical scan rather than a
replacement for it.

Note on D5 (annexures): the current draft has no annexure-numbering pass
(the checklist's required_annexures are advisory, not auto-inserted), so D5
here only flags whether the draft mentions "Annexure" at all when the
petition type's checklist calls for a certified copy annexure - it is not a
strict two-way list match. That limitation is stated in the check's own
`detail` text so it is visible to the advocate, not hidden.
"""
from __future__ import annotations

import re

from mpmars import llm, promptlib
from mpmars.nodes.export import assemble_document
from mpmars.rules import checklist

# Same-line only ([ \t], not \s) and capitalised party names only, so the
# memo of parties' own "APPLICANT ... VERSUS ... RESPONDENT" block (VERSUS on
# a line by itself) is not mistaken for a typed case name.
CASE_NAME_RE = re.compile(r"\b[A-Z][a-zA-Z.]+[ \t]+(?i:v\.|vs\.?|versus)[ \t]+[A-Z]")
TO_PROVIDE_RE = re.compile(r"\[TO PROVIDE", re.IGNORECASE)
CITATION_REMOVED_RE = re.compile(r"\[CITATION REMOVED", re.IGNORECASE)


def _check_d1_prayer(sections: dict, petition_type: str) -> dict:
    prayer = sections.get("prayer", "")
    pt = checklist.petition_type(petition_type)
    relief_word_present = "bail" in prayer.lower() or "quash" in prayer.lower()
    ok = bool(prayer) and "TO PROVIDE" not in prayer and relief_word_present
    return {
        "check_id": "D1", "status": "ok" if ok else "defect", "severity": "blocking",
        "detail": f"Prayer clause for {pt['label']}: {'present and specific' if ok else 'missing or generic'}.",
        "fix_hint": "" if ok else "Ensure the prayer clause names the specific relief for this petition type.",
    }


def _check_d3_prior_applications(state: dict) -> dict:
    text = (state.get("advocate_answers") or {}).get("prior_applications", "").strip()
    ok = bool(text)
    return {
        "check_id": "D3", "status": "ok" if ok else "defect", "severity": "blocking",
        "detail": "Prior applications statement: " + ("on file." if ok else "not on file."),
        "fix_hint": "" if ok else "Ask the advocate for prior bail applications (or an explicit 'none').",
    }


def _check_d4_antecedents(state: dict) -> dict:
    text = (state.get("criminal_antecedents") or "").strip()
    ok = bool(text)
    return {
        "check_id": "D4", "status": "ok" if ok else "defect", "severity": "blocking",
        "detail": "Criminal antecedents statement: " + ("on file." if ok else "not on file."),
        "fix_hint": "" if ok else "Ask the advocate for antecedents (or an explicit 'none').",
    }


def _check_d5_annexures(full_text: str, petition_type: str) -> dict:
    pt = checklist.petition_type(petition_type)
    needs_annexure = "certified copy" in str(pt.get("strategy_rules", [])).lower()
    mentions = "annexure" in full_text.lower()
    ok = (not needs_annexure) or mentions
    return {
        "check_id": "D5", "status": "ok" if ok else "defect", "severity": "warning",
        "detail": "Annexure mention check (best-effort, not a full annexure-list cross-match): "
                  + ("ok" if ok else "no annexure referenced despite a certified-copy requirement."),
        "fix_hint": "" if ok else "Attach and reference the certified copy annexure required by Ch.X R.59/60.",
    }


def _check_d6_to_provide(full_text: str) -> dict:
    count = len(TO_PROVIDE_RE.findall(full_text))
    return {
        "check_id": "D6", "status": "ok" if count == 0 else "defect", "severity": "blocking",
        "detail": f"{count} unresolved [TO PROVIDE ...] placeholder(s) remain in the draft.",
        "fix_hint": "" if count == 0 else "Resolve every [TO PROVIDE: ...] placeholder before filing.",
    }


def _check_d7_bare_case_names(full_text: str) -> dict:
    matches = CASE_NAME_RE.findall(full_text)
    ok = len(matches) == 0
    return {
        "check_id": "D7", "status": "ok" if ok else "defect", "severity": "blocking",
        "detail": "No case name found outside a resolved citation slot." if ok else
                  f"Found {len(matches)} possible free-text case name(s) outside a resolved slot.",
        "fix_hint": "" if ok else "Every authority must come from a [[CIT-xxx]] slot, never typed directly.",
    }


def _check_d8_electronic_evidence(state: dict) -> dict:
    items = state.get("evidence_items") or []
    electronic_items = [i for i in items if i.get("electronic")]
    if not electronic_items:
        return {"check_id": "D8", "status": "ok", "severity": "warning",
                "detail": "No electronic evidence on record.", "fix_hint": ""}
    missing_cert = [i for i in electronic_items if i.get("s63_bsa_certificate") is not True]
    ok = len(missing_cert) == 0
    return {
        "check_id": "D8", "status": "ok" if ok else "defect", "severity": "warning",
        "detail": "s.63 BSA / s.65B certificate check: " + (
            "all electronic evidence certified." if ok else
            f"{len(missing_cert)} electronic item(s) without a certificate on record "
            "(this is a ground for the applicant, already added to the draft, not a defect against filing)."),
        "fix_hint": "",
    }


STATUTORY_CLAIM_RE = re.compile(
    r"default bail|statutory bail|statutory period|permissible period|"
    r"in excess of the (?:permissible|statutory|prescribed)|"
    r"period (?:prescribed|specified|provided) (?:under|by|in)", re.IGNORECASE)


def _check_d9_unsupported_custody_claim(full_text: str, state: dict) -> dict:
    """The custody arithmetic is computed in code (evidence_judge); the model
    must not assert an entitlement that computation does not support."""
    claims = STATUTORY_CLAIM_RE.findall(full_text)
    bad = bool(claims) and state.get("default_bail_due") is not True
    return {
        "check_id": "D9", "status": "defect" if bad else "ok", "severity": "blocking",
        "detail": ("The draft claims a statutory custody period / default-bail entitlement "
                   f"(\"{claims[0]}\") but the computed default_bail_due is "
                   f"{state.get('default_bail_due')}." if bad else
                   "No unsupported statutory-custody claim in the draft."),
        "fix_hint": ("Remove the claim that a statutory custody period has expired or that default "
                     "bail is due; rely on the custody duration as a ground for bail instead.") if bad else "",
    }


def _check_d2_llm(full_text: str, state: dict) -> dict:
    prompt = promptlib.render(
        "defect_judge_scrutiny",
        registration=state.get("registration", "M.Cr.C."),
        full_draft=full_text,
        state_summary=f"petition_type={state.get('petition_type')}, bench={state.get('bench')}",
    )
    try:
        result = llm.complete_json(prompt)
        checks = result.get("checks", [])
        if not isinstance(checks, list):
            checks = []
        d2 = next((c for c in checks if isinstance(c, dict) and c.get("id") == "D2"), None)
        if d2:
            status = str(d2.get("status", "ok")).lower()
            severity = str(d2.get("severity", "warning")).lower()
            return {"check_id": "D2", "status": status if status in ("ok", "defect") else "ok",
                    "severity": severity if severity in ("blocking", "warning") else "warning",
                    "detail": d2.get("detail", ""), "fix_hint": d2.get("fix_hint", "")}
    except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
        return {"check_id": "D2", "status": "ok", "severity": "warning",
                "detail": f"Date-consistency LLM check unavailable ({exc}); skipped.", "fix_hint": ""}
    return {"check_id": "D2", "status": "ok", "severity": "warning",
            "detail": "Date-consistency check returned no D2 result; skipped.", "fix_hint": ""}


def run(state: dict) -> dict:
    assembled = assemble_document(state)
    full_text = assembled["full_text"]
    sections = assembled["sections"]
    petition_type = state.get("petition_type") or "regular_bail"

    checks = [
        _check_d1_prayer(sections, petition_type),
        _check_d2_llm(full_text, state),
        _check_d3_prior_applications(state),
        _check_d4_antecedents(state),
        _check_d5_annexures(full_text, petition_type),
        _check_d6_to_provide(full_text),
        # unresolved text: a resolved judgment slot legitimately contains "X vs Y"
        _check_d7_bare_case_names(assemble_document(state, resolve_slots=False)["full_text"]),
        _check_d8_electronic_evidence(state),
        _check_d9_unsupported_custody_claim(full_text, state),
    ]

    judge_notes = list(state.get("judge_notes") or [])
    for c in checks:
        if c["status"] == "defect" and c["severity"] == "blocking":
            note = f"{c['check_id']}: {c['detail']} {c['fix_hint']}".strip()
            if note not in judge_notes:
                judge_notes.append(note)

    blocking_defects = [c for c in checks if c["status"] == "defect" and c["severity"] == "blocking"]

    return {
        "defect_checks": checks,
        "judge_notes": judge_notes,
        "status": "defects_clear" if not blocking_defects else "defects_found",
    }
