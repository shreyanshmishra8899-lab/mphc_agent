"""intake: turn one or more chargesheet PDFs into structured, page-referenced
facts using mpmars/prompts/chargesheet_extraction.md.

Each node function takes the graph's state as a dict and returns a dict of
the keys it changed (LangGraph convention).
"""
from __future__ import annotations

import json
import re

from mpmars import llm, promptlib
from mpmars.pdf_utils import extract_pages
from mpmars.rules.custody_math import parse_date_or_none
from mpmars.rules.section_maps import classify_regime

BNSS_COMMENCEMENT = "2024-07-01"  # BNS/BNSS/BSA in force for FIRs registered on or after this date

PAGES_PER_BATCH = 5

FACT_SCHEMA = {
    "fir_number": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "police_station": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "district": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "date_of_fir": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "sections_charged": [{"value": "302 IPC", "source": "extracted", "confidence": 0.9, "page_ref": "CS:p1"}],
    "applicant_name": {"value": None, "raw": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "applicant_age": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "applicant_address": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "date_of_arrest": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "date_of_remand": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "custody_status": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "complainant_name": {"value": None, "raw": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "incident_date": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "incident_place": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "investigating_officer": {"value": None, "raw": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "chargesheet_filed_status": {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None},
    "co_accused": [{"name": "raw or transliterated name", "bail_status": "TO_PROVIDE",
                     "source": "extracted", "confidence": 0.8, "page_ref": "CS:p2"}],
    "evidence_items": [{"item_id": "fsl_report", "label": "FSL report", "electronic": False,
                         "report_present": False, "s63_bsa_certificate": None,
                         "source": "extracted", "confidence": 0.7, "page_ref": "CS:p3"}],
}


def _merge_scalar(existing: dict | None, new: dict) -> dict:
    if new.get("source") == "extracted" and (existing is None or existing.get("source") != "extracted"):
        return new
    return existing if existing is not None else new


def _merge_batch(accum: dict, batch_result: dict) -> dict:
    for key, schema_val in FACT_SCHEMA.items():
        if key not in batch_result:
            continue
        val = batch_result[key]
        if isinstance(schema_val, list):
            accum.setdefault(key, [])
            if isinstance(val, list):
                # models sometimes return bare strings instead of objects
                accum[key].extend(v if isinstance(v, dict) else {"value": str(v), "source": "extracted"}
                                  for v in val if v)
        else:
            if isinstance(val, dict):
                accum[key] = _merge_scalar(accum.get(key), val)
    return accum


def _dedup_list_by_value(items: list[dict], value_key: str = "value") -> list[dict]:
    seen = set()
    out = []
    for item in items:
        key = (item.get(value_key) or item.get("name") or item.get("item_id")
               or item.get("label") or "").strip().lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append(item)
    return out


def _extract_facts_from_pages(page_texts: dict[str, str]) -> dict:
    page_nos = sorted(int(p) for p in page_texts)
    accum: dict = {}
    for start in range(0, len(page_nos), PAGES_PER_BATCH):
        batch_nos = page_nos[start:start + PAGES_PER_BATCH]
        page_range = f"{batch_nos[0]}-{batch_nos[-1]}" if len(batch_nos) > 1 else str(batch_nos[0])
        ocr_text = "\n\n".join(f"[Page {n}]\n{page_texts[str(n)]}" for n in batch_nos)
        prompt = promptlib.render(
            "chargesheet_extraction",
            page_range=page_range,
            ocr_text=ocr_text,
            schema_json=json.dumps(FACT_SCHEMA, ensure_ascii=False, indent=2),
        )
        try:
            result = llm.complete_json(prompt)
        except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
            accum["_intake_error"] = str(exc)
            continue
        accum = _merge_batch(accum, result)
    for key in ("co_accused", "evidence_items"):
        if key in accum:
            accum[key] = _dedup_list_by_value(accum[key])
    return accum


def _sections_from_answer(text: str) -> list[str]:
    """'420, 406, 34 IPC' -> ['420 IPC', '406 IPC', '34 IPC'] (the Act suffix
    is usually written once at the end)."""
    parts = [p.strip() for p in re.split(r"[,;/]|\band\b", text or "") if p.strip()]
    act = next((m.group(0) for p in reversed(parts)
                for m in [re.search(r"\b(IPC|BNS|BNSS|CrPC|IEA|BSA)\b", p, re.I)] if m), "")
    return [p if re.search(r"[A-Za-z]{2,}", p) or not act else f"{p} {act}" for p in parts]


def _regime(fir_date: str | None, sections_charged: list[str]) -> str | None:
    d = parse_date_or_none(fir_date)
    if d:
        return "post_bnss" if d.isoformat() >= BNSS_COMMENCEMENT else "pre_bnss"
    for section in sections_charged:
        regime = classify_regime(section)
        if regime:
            return regime
    return None


def run(state: dict) -> dict:
    source_files = state.get("source_files") or []
    page_texts = dict(state.get("page_texts") or {})

    # Resumed run (advocate answers submitted): the graph restarts at intake,
    # but the chargesheet was already extracted - don't pay for the LLM
    # extraction again or overwrite facts with a fresh, possibly different,
    # extraction. Only refresh what the advocate's answers can change.
    if state.get("intake_ok") and state.get("facts"):
        sections_charged = list(state.get("sections_charged") or [])
        answer = (state.get("advocate_answers") or {}).get("sections_charged")
        if not sections_charged and answer:
            sections_charged = _sections_from_answer(answer)
        facts = state["facts"]
        fir_date = (facts.get("date_of_fir") or {}).get("value") or \
            (state.get("advocate_answers") or {}).get("date_of_fir")
        return {"sections_charged": sections_charged, "fir_date": fir_date,
                "regime": _regime(fir_date, sections_charged), "status": "intake_done"}

    if source_files and not page_texts:
        page_no = 1
        for path in source_files:
            for text in extract_pages(path):
                page_texts[str(page_no)] = text
                page_no += 1

    if not page_texts:
        return {"status": "intake", "error": "No chargesheet pages to process: "
                "provide source_files (PDF paths) or page_texts (pre-OCR'd text) in the initial state."}

    extracted = _extract_facts_from_pages(page_texts)

    facts = dict(state.get("facts") or {})
    for key, schema_val in FACT_SCHEMA.items():
        if isinstance(schema_val, list):
            continue
        if key in extracted and isinstance(extracted[key], dict):
            facts[key] = extracted[key]
        elif key not in facts:
            facts[key] = {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None}

    co_accused = [
        {"name": item.get("name") or item.get("value"), "bail_status": item.get("bail_status") or "TO_PROVIDE"}
        for item in extracted.get("co_accused", [])
        if item.get("name") or item.get("value")
    ]
    evidence_items = [
        {
            "item_id": item.get("item_id", f"item_{i}"),
            "label": item.get("label", item.get("item_id", "evidence item")),
            "electronic": bool(item.get("electronic", False)),
            "report_present": bool(item.get("report_present", False)),
            "s63_bsa_certificate": item.get("s63_bsa_certificate"),
            "page_ref": item.get("page_ref"),
            "note": item.get("note"),
        }
        for i, item in enumerate(extracted.get("evidence_items", []))
    ]

    sections_charged = [s.get("value") for s in extracted.get("sections_charged", []) if s.get("value")]

    fir_date = facts.get("date_of_fir", {}).get("value")
    # string comparison of "12-08-2024" >= "2024-07-01" was wrong for every
    # non-ISO date; compare real dates
    regime = _regime(fir_date, sections_charged)

    result = {
        "page_texts": page_texts,
        "facts": facts,
        "co_accused": co_accused,
        "evidence_items": evidence_items,
        "sections_charged": sections_charged,
        "fir_date": fir_date,
        "regime": regime,
        "status": "intake_done",
        "intake_ok": "_intake_error" not in extracted,  # a failed batch is re-extracted on resume
        "error": None,
    }
    if "_intake_error" in extracted:
        result["error"] = extracted["_intake_error"]
    return result
