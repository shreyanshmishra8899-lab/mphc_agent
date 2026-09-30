"""Loads mphc_checklist.yaml once and exposes typed accessors."""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import yaml

CHECKLIST_PATH = Path(__file__).parent / "mphc_checklist.yaml"


@lru_cache(maxsize=1)
def load() -> dict:
    with open(CHECKLIST_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f)


def petition_type(key: str) -> dict:
    return load()["petition_types"][key]


def all_petition_types() -> dict:
    return load()["petition_types"]


def evidence_checklist() -> dict:
    return load()["evidence_checklist"]


def strategy_inputs_always_required() -> list[dict]:
    return load()["strategy_inputs_always_required"]


def heading() -> str:
    return load()["heading"]


def provision_for(petition_key: str, regime: str | None) -> str:
    pt = petition_type(petition_key)
    regime = regime or "pre_bnss"
    return pt["provision"].get(regime, pt["provision"].get("pre_bnss"))
