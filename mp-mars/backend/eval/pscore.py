"""pscore: a self-contained quality score for one drafted petition.

There is no gold-labelled data under eval/gold/ yet (the corpus only has
bare acts + MP HC Rules, no hand-labelled cases), so this does not compare
against a reference draft. It scores the draft's own internal consistency -
completeness of required facts, the citation-audit pass rate, and defect
counts - which is exactly the information a human reviewer would otherwise
have to re-derive by reading the whole case file. Once eval/gold/ has real
labelled cases, extend this module to also score against them rather than
replacing this self-consistency score.

Run: python -m eval.pscore <case_id>
(reads mp-mars/cases/<case_id>.json, written by api/main.py)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = Path(os.environ.get("MPMARS_DATA_DIR") or ROOT) / "cases"

sys.path.insert(0, str(ROOT))
from mpmars.rules import checklist  # noqa: E402


def score_state(state: dict) -> dict:
    petition_type = state.get("petition_type")
    facts = state.get("facts") or {}
    required_facts = checklist.petition_type(petition_type)["required_facts"] if petition_type else []

    filled = sum(1 for k in required_facts if (facts.get(k) or {}).get("value"))
    completeness = filled / len(required_facts) if required_facts else 0.0

    citation_verdicts = state.get("citation_verdicts") or {}
    passed = sum(1 for v in citation_verdicts.values() if v.get("verdict") == "pass")
    total_audited = len(citation_verdicts)
    citation_pass_rate = passed / total_audited if total_audited else 1.0

    checks = state.get("defect_checks") or []
    blocking = sum(1 for c in checks if c.get("status") == "defect" and c.get("severity") == "blocking")
    warnings = sum(1 for c in checks if c.get("status") == "defect" and c.get("severity") == "warning")

    to_provide_count = 0
    final_path = state.get("final_document_path")
    if final_path and Path(final_path).exists():
        to_provide_count = Path(final_path).read_text(encoding="utf-8").upper().count("[TO PROVIDE")

    defect_penalty = min(1.0, blocking / 5.0)
    overall = 0.4 * completeness + 0.3 * citation_pass_rate + 0.3 * (1.0 - defect_penalty)

    return {
        "case_id": state.get("case_id"),
        "petition_type": petition_type,
        "completeness": round(completeness, 3),
        "required_facts_filled": f"{filled}/{len(required_facts)}",
        "citation_pass_rate": round(citation_pass_rate, 3),
        "citations_audited": total_audited,
        "blocking_defects": blocking,
        "warning_defects": warnings,
        "to_provide_count": to_provide_count,
        "pscore": round(overall, 3),
    }


def score_case_file(case_id: str) -> dict:
    path = CASES_DIR / f"{case_id}.json"
    if not path.exists():
        raise FileNotFoundError(f"No case file at {path}")
    state = json.loads(path.read_text(encoding="utf-8"))
    return score_state(state)


def main() -> None:
    if len(sys.argv) != 2:
        print("Usage: python -m eval.pscore <case_id>")
        sys.exit(1)
    result = score_case_file(sys.argv[1])
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
