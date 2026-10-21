"""Short-answer pieces pulled from clause wording by pattern. No AI.

Only plain limit phrases are read ("at least 0.01Ag", "shall not exceed
0.08Ag", "not less than 0.005Ag"). A clause that does not match gives no row,
so nothing is guessed. Symbol meanings come from the notation dictionary and
are marked when the entry was machine-read and not yet reviewed.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DICTIONARY = (
    Path(__file__).resolve().parents[2]
    / "resources"
    / "aci318m25_symbol_dictionary.json"
)
VALUE = r"(\d[\d.,]*\s?(?:mm2|mm|MPa|kN|psi|%|[A-Zϕλ][A-Za-z,′']*)?)"
LIMITS = (
    (
        "≥",
        re.compile(
            rf"\b(?:at least|not be less than|not less than|minimum of)\s+{VALUE}"
        ),
    ),
    (
        "≤",
        re.compile(
            rf"\b(?:not exceed|not be greater than|not more than|maximum of)\s+{VALUE}"
        ),
    ),
)


@dataclass(frozen=True)
class LimitRow:
    clause_id: str
    when: str
    limits: tuple[str, ...]  # e.g. ("≥ 0.01Ag", "≤ 0.08Ag")
    page: str


# A limit inside a clause with alternatives or exceptions is not the requirement
# on its own ("larger of (a) and (b)... maximum of 80,000 psi"): read nothing.
COMPLEX = re.compile(
    r"\b(?:larger of|greater of|lesser of|smaller of|except|unless|Table \d|in accordance with)\b",
    re.I,
)


def limits_in(text: str) -> list[str]:
    flat = re.sub(r"\s+", " ", text)
    if COMPLEX.search(flat):
        return []
    found: list[str] = []
    for sign, pattern in LIMITS:
        for m in pattern.finditer(flat):
            value = m.group(1).strip().rstrip(".,;")
            item = f"{sign} {value}"
            if item not in found:
                found.append(item)
    return found


def condition_of(text: str, clause_id: str) -> str:
    """The opening of the clause up to the requirement ("For oversized columns, ...")."""
    flat = re.sub(r"\s+", " ", text).strip()
    if flat.startswith(clause_id):
        flat = flat[len(clause_id) :].strip()
    cut = re.search(
        r",? (?:the |a |an )?(?:minimum |maximum )?(?:area|quantity|amount|value)\b|\bshall\b",
        flat,
    )
    head = flat[: cut.start()].strip(" ,") if cut else flat
    if len(head) > 90:
        head = head[:90].rsplit(" ", 1)[0] + "…"
    return head or "General"


@lru_cache(maxsize=1)
def _dictionary() -> list[dict]:
    try:
        return json.loads(DICTIONARY.read_text(encoding="utf-8"))["symbols"]
    except (OSError, ValueError, KeyError):
        return []


def _norm(symbol: str) -> str:
    return re.sub(r"[_{}\s]", "", symbol)


def symbol_notes(texts: list[str], limit: int = 8) -> list[str]:
    """'Ag = gross area of concrete section (mm2)' for symbols seen in the texts."""
    flat = " ".join(texts)
    notes: list[str] = []
    seen: set[str] = set()
    for entry in sorted(_dictionary(), key=lambda e: -len(_norm(e["display"]))):
        sym = _norm(entry["display"])
        if sym in seen or not sym.isascii() and len(sym) == 1 and sym not in "ϕλ":
            continue
        if re.search(rf"(?<![A-Za-z]){re.escape(sym)}(?![A-Za-z])", flat):
            seen.add(sym)
            unit = f" ({entry['unit']})" if entry.get("unit") else ""
            flag = "" if entry["confidence"] == "manual" else " †"
            notes.append(f"`{sym}` = {entry['meaning']}{unit}{flag}")
        if len(notes) >= limit:
            break
    return notes
