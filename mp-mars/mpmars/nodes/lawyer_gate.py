"""lawyer_gate: find what the chargesheet couldn't tell us, and ask the advocate.

This node does not pause the graph itself (see graph.py: a conditional edge
routes to END whenever `awaiting_advocate=True`, and the API layer resumes
the run later by re-invoking the graph with `advocate_answers` merged into
the persisted state). That keeps the human-in-the-loop step simple to reason
about and test without depending on a framework-level interrupt mechanism.

Runs *after* statute_route, so petition_type is already known and the
questions prompt can name it.
"""
from __future__ import annotations

import re

from mpmars import llm, promptlib
from mpmars.rules import checklist

MAX_ROUNDS = 4


def _humanize(key: str) -> str:
    return key.replace("_", " ").strip().capitalize()


def _split_list(text: str) -> list[str]:
    if not text:
        return []
    parts = re.split(r"[\n;]+", text)
    return [p.strip(" -\t") for p in parts if p.strip(" -\t")]


def _fact_gaps(facts: dict, required_facts: list[str]) -> list[dict]:
    gaps = []
    for key in required_facts:
        entry = facts.get(key) or {}
        if entry.get("source") in (None, "TO_PROVIDE") or not entry.get("value"):
            gaps.append({"field": key, "label": _humanize(key), "group": "Case facts"})
    return gaps


def merge_advocate_answers(facts: dict, advocate_answers: dict) -> dict:
    """Fills every unfilled fact for which the advocate gave an answer.
    Shared with statute_route so routing sees the answers too."""
    for g in _fact_gaps(facts, list(dict.fromkeys(list(facts) + list(advocate_answers)))):
        answer = advocate_answers.get(g["field"])
        if isinstance(answer, str):
            answer = answer.strip()
        if answer and g["field"] in facts:
            facts[g["field"]] = {"value": answer, "source": "advocate", "confidence": 1.0, "page_ref": None}
    return facts


def run(state: dict) -> dict:
    facts = dict(state.get("facts") or {})
    petition_type = state.get("petition_type")
    bench = state.get("bench", "Jabalpur")
    advocate_answers = dict(state.get("advocate_answers") or {})
    lawyer_gate_rounds = state.get("lawyer_gate_rounds", 0)

    pt = checklist.petition_type(petition_type) if petition_type else None
    required_facts = pt["required_facts"] if pt else []

    # Merge answers for every unfilled fact, not just the required ones:
    # export.py also uses optional facts (e.g. applicant_age in the affidavit).
    for key in required_facts:
        facts.setdefault(key, {"value": None, "source": "TO_PROVIDE", "confidence": None, "page_ref": None})
    # sections_charged is extracted as a list into state["sections_charged"],
    # never into facts - without this the advocate was asked for the
    # sections on every round even when the chargesheet already had them
    sections_charged = state.get("sections_charged") or []
    if sections_charged and not (facts.get("sections_charged") or {}).get("value"):
        facts["sections_charged"] = {"value": ", ".join(sections_charged), "source": "extracted",
                                     "confidence": None, "page_ref": None}
    facts = merge_advocate_answers(facts, advocate_answers)
    fact_gaps = _fact_gaps(facts, required_facts)  # recompute after merge

    strategy_items = checklist.strategy_inputs_always_required()
    answered_strategy_fields = [it["field"] for it in strategy_items if advocate_answers.get(it["field"])]
    strategy_gaps = [
        {"field": it["field"], "label": it["label"], "group": it["group"]}
        for it in strategy_items if it["field"] not in answered_strategy_fields
    ]

    gap_list = fact_gaps + strategy_gaps

    if not gap_list:
        return {
            "facts": facts,
            "awaiting_advocate": False,
            "grounds_emphasis": _split_list(advocate_answers.get("grounds_emphasis", "")),
            "undertakings": _split_list(advocate_answers.get("undertakings", "")),
            "criminal_antecedents": advocate_answers.get("criminal_antecedents"),
            "personal_hardship": advocate_answers.get("personal_hardship"),
            "gap_list": [],
            "status": "lawyer_gate_clear",
        }

    if lawyer_gate_rounds >= MAX_ROUNDS:
        # Advocate has been asked repeatedly and gaps remain; stop looping and
        # surface them as-is rather than asking forever. drafting/defect_judge
        # will render the unanswered ones as [TO PROVIDE: ...].
        return {
            "facts": facts,
            "gap_list": gap_list,
            "awaiting_advocate": False,
            "grounds_emphasis": _split_list(advocate_answers.get("grounds_emphasis", "")),
            "undertakings": _split_list(advocate_answers.get("undertakings", "")),
            "criminal_antecedents": advocate_answers.get("criminal_antecedents"),
            "personal_hardship": advocate_answers.get("personal_hardship"),
            "status": "lawyer_gate_exhausted",
        }

    gap_text = "\n".join(f"- {g['label']}" for g in fact_gaps) or "(none - all case-fact fields were extracted)"
    if answered_strategy_fields:
        gap_text += ("\n\n(Already answered by the advocate in a previous round - do not ask again: "
                     + ", ".join(answered_strategy_fields) + ")")

    prompt = promptlib.render(
        "lawyer_gate_questions",
        petition_type=pt["label"] if pt else (petition_type or "bail/quashing"),
        bench=bench,
        gap_list=gap_text,
    )
    try:
        questions_text = llm.complete(prompt, temperature=0.0)
    except (llm.LLMUnavailableError, llm.LLMOutputError) as exc:
        questions_text = f"[LLM unavailable, showing raw gap list instead: {exc}]\n{gap_text}"

    return {
        "facts": facts,
        "gap_list": gap_list,
        "advocate_questions": [questions_text],
        "awaiting_advocate": True,
        "lawyer_gate_rounds": lawyer_gate_rounds + 1,
        "status": "awaiting_advocate",
    }
