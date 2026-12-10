"""export: assembles the final petition from the LLM-drafted narrative
sections (facts/grounds/custody_computation) plus deterministic boilerplate
built straight from the checklist and verified facts - cause title, memo of
parties, first paragraph, prior-application/co-accused statements, prayer,
affidavit and verification. Writes a .txt and a .docx to output/<case_id>/.

`assemble_document` is also imported by defect_judge.py, which needs the full
draft text to run its scrutiny checks before this node ever runs.
"""
from __future__ import annotations

import os
import re
from datetime import date
from pathlib import Path

from docx import Document

from mpmars.rules import checklist

OUTPUT_DIR = Path(os.environ.get("MPMARS_DATA_DIR") or Path(__file__).resolve().parents[2]) / "output"

BENCH_LINE = {
    "Jabalpur": "PRINCIPAL SEAT AT JABALPUR",
    "Indore": "BENCH AT INDORE",
    "Gwalior": "BENCH AT GWALIOR",
}

SLOT_TAG_RE = re.compile(r"\[\[(CIT-\d+)\]\]")


def _fv(facts: dict, key: str) -> str:
    entry = facts.get(key) or {}
    value = entry.get("value")
    return value if value else f"[TO PROVIDE: {key.replace('_', ' ')}]"


def _resolve_slots(text: str, slots_by_id: dict) -> str:
    def _sub(match: re.Match) -> str:
        slot_id = match.group(1)
        slot = slots_by_id.get(slot_id)
        if not slot or slot.get("verdict") != "pass":
            return "[CITATION REMOVED - failed or unaudited verification, advocate to supply]"
        return f"(see {slot['doc_title']}, {slot['section_or_para']})"
    return SLOT_TAG_RE.sub(_sub, text)


def _first_application_paragraph(advocate_answers: dict) -> str:
    text = (advocate_answers.get("prior_applications") or "").strip()
    if not text:
        return "[TO PROVIDE: whether this is the applicant's first or a subsequent application, and particulars of any earlier application]"
    lowered = text.lower()
    if lowered in ("none", "no", "no prior applications") or "first application" in lowered:
        return "That, this is the applicant's first application before this Hon'ble Court in the present crime."
    return ("That, this is a subsequent application before this Hon'ble Court in the present crime. "
            f"Particulars of the earlier application(s): {text}")


def _co_accused_paragraph(state: dict) -> str:
    advocate_answers = state.get("advocate_answers") or {}
    text = (advocate_answers.get("co_accused_bail_status") or "").strip()
    co_accused = state.get("co_accused") or []
    if not text and not co_accused:
        return "[TO PROVIDE: co-accused bail status]"
    if not text:
        names = ", ".join(c.get("name", "") for c in co_accused if c.get("name"))
        return f"[TO PROVIDE: bail status of co-accused ({names})]"
    return f"To the best of the knowledge of the applicant, regarding co-accused: {text}"


def _prayer(petition_type: str, facts: dict) -> str:
    pt = checklist.petition_type(petition_type)
    template = pt.get("prayer_template", "")
    fact_map = {
        "fir_number": _fv(facts, "fir_number"),
        "police_station": _fv(facts, "police_station"),
        "district": _fv(facts, "district"),
    }
    try:
        return template.format(**fact_map)
    except (KeyError, IndexError):
        return template


def assemble_document(state: dict, resolve_slots: bool = True) -> dict:
    """`resolve_slots=False` leaves the [[CIT-xxx]] tags in place, for checks
    that must not see the case names a resolved slot expands to."""
    facts = state.get("facts") or {}
    petition_type = state.get("petition_type") or "regular_bail"
    bench = state.get("bench", "Jabalpur")
    registration = state.get("registration", "M.Cr.C.")
    regime = state.get("regime")
    advocate_answers = state.get("advocate_answers") or {}
    slots_by_id = {s["slot_id"]: s for s in (state.get("slots") or [])}
    draft_sections = state.get("draft_sections") or {}
    pt = checklist.petition_type(petition_type)
    provision = checklist.provision_for(petition_type, regime)
    regime_labels = checklist.load()["regimes"].get(regime or "pre_bnss", {})

    heading = f"IN THE HIGH COURT OF MADHYA PRADESH\n{BENCH_LINE.get(bench, BENCH_LINE['Jabalpur'])}"
    registration_line = f"{registration} NO. _______ OF {date.today().year}"
    # provision is e.g. "483 BNSS" / "167(2) CrPC": the suffix is the Act
    provision_no = provision.split()[0] if provision else provision
    provision_line = f"(Application under Section {provision_no} of the {regime_labels.get('crpc_or_bnss', 'CrPC/BNSS')})"

    applicant_line = (f"{_fv(facts, 'applicant_name')}, resident of {_fv(facts, 'applicant_address')}, "
                      f"Police Station {_fv(facts, 'police_station')}, District {_fv(facts, 'district')}")
    respondent_line = f"State of Madhya Pradesh through Police Station {_fv(facts, 'police_station')}"
    if petition_type == "quashing_482":
        complainant = _fv(facts, "complainant_name")
        if not complainant.startswith("[TO PROVIDE"):
            respondent_line += f" and {complainant}"

    memo_of_parties = f"APPLICANT:\n{applicant_line}\n\nVERSUS\n\nRESPONDENT:\n{respondent_line}"

    sections: dict[str, str] = {
        "heading": heading,
        "registration": registration_line,
        "provision": provision_line,
        "memo_of_parties": memo_of_parties,
        "first_paragraph": _first_application_paragraph(advocate_answers),
        "co_accused_statement": _co_accused_paragraph(state),
    }

    for name in ("facts", "custody_computation", "grounds"):
        if name in draft_sections:
            text = draft_sections[name]["text"]
            sections[name] = _resolve_slots(text, slots_by_id) if resolve_slots else text

    if petition_type == "anticipatory_bail":
        sections["residence_declaration"] = (
            f"That the applicant is permanent resident of {_fv(facts, 'applicant_address')}.")

    undertakings = [u.strip(" -\t.") for u in re.split(r"[\n;]+", advocate_answers.get("undertakings") or "")
                    if u.strip(" -\t.")]
    sections["surety_undertaking"] = (
        "That the applicant is ready to furnish adequate surety and shall abide by all the directions "
        "and conditions which may be imposed by the Court, and undertakes that he "
        + "; ".join(undertakings) + "."
        if undertakings else
        "That the applicant is ready to furnish adequate surety and shall abide by all the "
        "directions and conditions which may be imposed by the Court."
    )
    sections["prayer"] = _prayer(petition_type, facts)
    sections["affidavit"] = (
        f"AFFIDAVIT\n\nI, {_fv(facts, 'applicant_name')}, aged about {_fv(facts, 'applicant_age')} years, "
        f"resident of {_fv(facts, 'applicant_address')}, do hereby solemnly affirm and state that the "
        "contents of the accompanying petition are true and correct to the best of my knowledge and "
        "belief and that nothing material has been concealed therefrom."
    )
    sections["verification"] = (
        "VERIFICATION\n\nI, the applicant above named, do hereby verify that the contents of the above "
        "petition are true to my knowledge and belief and that nothing material has been concealed "
        f"therefrom. Verified at {_fv(facts, 'district')} on this ____ day of ____, {date.today().year}."
    )

    order = ["heading", "registration", "memo_of_parties", "provision", "first_paragraph",
             "co_accused_statement", "facts", "custody_computation", "grounds",
             "residence_declaration", "surety_undertaking", "prayer", "affidavit", "verification"]
    full_text = "\n\n".join(sections[k] for k in order if k in sections)

    return {"full_text": full_text, "sections": sections, "petition_type": petition_type,
            "pt_meta": pt}


def _write_docx(full_text: str, path: Path) -> None:
    doc = Document()
    for block in full_text.split("\n\n"):
        for line in block.split("\n"):
            doc.add_paragraph(line)
        doc.add_paragraph("")
    doc.save(str(path))


def run(state: dict) -> dict:
    assembled = assemble_document(state)
    case_id = state.get("case_id", "case")
    case_dir = OUTPUT_DIR / case_id
    case_dir.mkdir(parents=True, exist_ok=True)

    txt_path = case_dir / "petition.txt"
    txt_path.write_text(assembled["full_text"], encoding="utf-8")

    docx_path = case_dir / "petition.docx"
    _write_docx(assembled["full_text"], docx_path)

    return {
        "final_document_path": str(txt_path),
        "final_docx_path": str(docx_path),
        "status": "exported",
    }
