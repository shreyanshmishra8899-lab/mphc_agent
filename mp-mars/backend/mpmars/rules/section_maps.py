"""Loads corpus/mappings/*.csv (old-regime <-> new-regime section tables) and
gives statute_route.py a rules-first lookup before it ever asks the LLM to
guess a section mapping.
"""
from __future__ import annotations

import csv
import re
from functools import lru_cache
from pathlib import Path

CORPUS_MAPPINGS_DIR = Path(__file__).resolve().parents[2] / "corpus" / "mappings"

_MAP_FILES = {
    "ipc_bns": ("ipc_bns.csv", "ipc_section", "bns_section"),
    "crpc_bnss": ("crpc_bnss.csv", "crpc_section", "bnss_section"),
    "iea_bsa": ("iea_bsa.csv", "iea_section", "bsa_section"),
}


def _load_csv(filename: str) -> list[dict]:
    path = CORPUS_MAPPINGS_DIR / filename
    if not path.exists():
        return []
    rows = []
    with open(path, encoding="utf-8") as f:
        lines = [ln for ln in f if not ln.lstrip().startswith("#")]
    reader = csv.DictReader(lines)
    for row in reader:
        rows.append(row)
    return rows


@lru_cache(maxsize=None)
def _forward_backward(map_name: str) -> tuple[dict, dict]:
    filename, old_col, new_col = _MAP_FILES[map_name]
    forward, backward = {}, {}
    for row in _load_csv(filename):
        old_val = (row.get(old_col) or "").strip()
        new_val = (row.get(new_col) or "").strip()
        if old_val:
            forward[old_val] = new_val or None
        if new_val:
            backward[new_val] = old_val or None
    return forward, backward


def _normalise_section(raw: str) -> str:
    """'302 IPC' -> '302', '103(1) BNS' -> '103(1)'."""
    token = raw.strip()
    token = re.sub(r"\b(IPC|BNS|CrPC|BNSS|IEA|BSA)\b", "", token, flags=re.IGNORECASE)
    return token.strip().strip(",").strip()


def map_section(section_text: str, map_name: str, direction: str = "forward") -> str | None:
    """direction='forward' maps old regime -> new regime, 'backward' the reverse.
    Returns None if the exact section number is not in the CSV (caller should
    then fall back to the LLM tiebreak prompt, which is required to answer
    UNCERTAIN rather than invent a number)."""
    forward, backward = _forward_backward(map_name)
    table = forward if direction == "forward" else backward
    key = _normalise_section(section_text)
    if key in table:
        return table[key]
    return None


def classify_regime(section_text: str) -> str | None:
    """Best-effort guess of which regime a raw section string belongs to,
    from its suffix (IPC/CrPC/IEA = pre_bnss, BNS/BNSS/BSA = post_bnss)."""
    text = section_text.upper()
    if re.search(r"\bBNS\b|\bBNSS\b|\bBSA\b", text):
        return "post_bnss"
    if re.search(r"\bIPC\b|\bCRPC\b|\bIEA\b", text):
        return "pre_bnss"
    return None


def map_all_sections(sections: list[str]) -> dict:
    """Given raw section strings as extracted from a chargesheet (e.g.
    ['302 IPC', '34 IPC']), returns {mapped: [...], unmapped: [...]}.
    Each mapped entry is {'from': ..., 'to': ..., 'map': 'ipc_bns'|...}."""
    mapped, unmapped = [], []
    for raw in sections:
        regime = classify_regime(raw)
        candidates = []
        if regime in (None, "pre_bnss"):
            candidates = [("ipc_bns", "forward"), ("crpc_bnss", "forward"), ("iea_bsa", "forward")]
        if regime in (None, "post_bnss"):
            candidates += [("ipc_bns", "backward"), ("crpc_bnss", "backward"), ("iea_bsa", "backward")]
        found = None
        for map_name, direction in candidates:
            result = map_section(raw, map_name, direction)
            if result:
                found = (map_name, result)
                break
        if found:
            mapped.append({"from": raw, "to": found[1], "map": found[0]})
        else:
            unmapped.append(raw)
    return {"mapped": mapped, "unmapped": unmapped}
