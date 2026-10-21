"""Ask the code about its own headings, and count how often it finds them. No AI.

Every section heading of the built code is turned into questions (the bare
heading, a natural sentence, and a misspelled version). A question counts as
found when the entry clause is that section, something inside it, or its
parent. This measures retrieval in bulk, so failures show up as a list
instead of one question at a time. It does not check the clause text itself.
"""

from __future__ import annotations

import random
import re
from dataclasses import dataclass

from engmem.codes.search import correct_terms, find_entries, query_terms
from engmem.store.db import CodeStore


@dataclass
class Miss:
    variant: str
    question: str
    expected: str
    got: list[str]


def _typo(question: str, rng: random.Random) -> str:
    words = re.findall(r"[A-Za-z]{6,}", question)
    if not words:
        return question
    word = max(words, key=len)
    i = rng.randrange(1, len(word) - 2)
    return question.replace(word, word[:i] + word[i + 1] + word[i] + word[i + 2 :], 1)


def _related(expected: str, got: str) -> bool:
    return (
        got == expected
        or got.startswith(expected + ".")
        or expected.startswith(got + ".")
    )


def run(store: CodeStore, doc_id: str, limit: int = 0, seed: int = 1) -> dict:
    rng = random.Random(seed)
    rows = store.conn.execute(
        "SELECT clause_id, title FROM clause WHERE doc_id = ? AND kind = 'section'"
        " AND title IS NOT NULL ORDER BY seq",
        (doc_id,),
    ).fetchall()
    titles: dict[str, list[str]] = {}
    for r in rows:
        titles.setdefault(r["title"].strip().lower(), []).append(r["clause_id"])
    cases = [
        (cid[0], title)
        for title, cid in titles.items()
        if len(cid) == 1
        and len(query_terms(title)) >= 2
        and len(title.split()) <= 12
        and not title.endswith(".")
    ]
    if limit:
        rng.shuffle(cases)
        cases = cases[:limit]
    totals = {"heading": [0, 0], "sentence": [0, 0], "typo": [0, 0]}
    misses: list[Miss] = []
    for expected, title in cases:
        asked = {
            "heading": title,
            "sentence": f"what are the requirements for {title} as per ACI",
        }
        asked["typo"] = _typo(asked["sentence"], rng)
        for variant, question in asked.items():
            fixed, _ = correct_terms(store, doc_id, question)
            top = [c.clause_id for c in find_entries(store, doc_id, fixed, limit=3)]
            totals[variant][1] += 1
            if top and _related(expected, top[0]):
                totals[variant][0] += 1
            else:
                misses.append(Miss(variant, question, expected, top))
    return {"cases": len(cases), "totals": totals, "misses": misses}


def report(result: dict, show: int = 25) -> str:
    out = [f"Self-test over {result['cases']} unique section headings"]
    for variant, (hit, n) in result["totals"].items():
        pct = 100 * hit / n if n else 0
        out.append(f"  {variant:<9} {hit}/{n}  ({pct:.0f}% entry clause found)")
    misses = result["misses"]
    if misses:
        out.append(f"\nFirst {min(show, len(misses))} of {len(misses)} misses:")
        for m in misses[:show]:
            out.append(
                f"  [{m.variant}] expected {m.expected}, got {', '.join(m.got) or 'nothing'}"
                f"  <- {m.question}"
            )
    return "\n".join(out)
