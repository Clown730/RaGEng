"""Find entry clauses for a question with full-text search. No AI.

Three passes, stopping at the first that finds anything:
1. every word appears in the clause's heading path (title + ancestor titles),
2. every word appears anywhere in the clause,
3. any word appears.
Matches nested under another match are folded into the highest one, so
"minimum shear reinforcement beam" returns 9.6.3 rather than each 9.6.3.x.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from engmem.store.db import CodeStore

STOPWORDS = {
    "a",
    "about",
    "according",
    "aci",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "code",
    "do",
    "does",
    "for",
    "from",
    "give",
    "how",
    "i",
    "in",
    "is",
    "it",
    "me",
    "much",
    "need",
    "of",
    "on",
    "or",
    "our",
    "per",
    "please",
    "required",
    "requirement",
    "requirements",
    "should",
    "show",
    "tell",
    "the",
    "to",
    "we",
    "what",
    "when",
    "where",
    "which",
    "with",
    "you",
}


@dataclass(frozen=True)
class Candidate:
    clause_id: str
    kind: str
    title: str | None
    score: float
    match: str  # 'heading' | 'all_words' | 'any_word'


def query_terms(question: str) -> list[str]:
    words = re.findall(r"[a-z][a-z0-9']+", question.lower())
    return [w for w in dict.fromkeys(words) if w not in STOPWORDS and not w.isdigit()]


def find_entries(
    store: CodeStore, doc_id: str, question: str, limit: int = 5
) -> list[Candidate]:
    terms = query_terms(question)
    if not terms:
        return []
    quoted = [f'"{t}"' for t in terms]
    passes = [
        ("heading", "{title context} : (" + " AND ".join(quoted) + ")"),
        ("all_words", " AND ".join(quoted)),
        ("any_word", " OR ".join(quoted)),
    ]
    for label, fts_query in passes:
        rows = store.search(doc_id, fts_query, limit=50)
        if rows:
            return _fold(store, doc_id, rows, label)[:limit]
    return []


def _fold(store: CodeStore, doc_id: str, rows, label: str) -> list[Candidate]:
    hits = {r["clause_id"]: r for r in rows}
    out: list[Candidate] = []
    seen: set[str] = set()
    for cid, r in hits.items():
        if _has_matching_ancestor(store, doc_id, cid, hits):
            continue
        candidate = Candidate(cid, r["kind"], r["title"], r["score"], label)
        if r["kind"] == "table":
            # A table is applied by its clause, which carries the conditions;
            # start from that clause (traversal still includes the table).
            parent = store.clause(doc_id, cid)
            parent = (
                store.clause(doc_id, parent.parent_id)
                if parent and parent.parent_id
                else None
            )
            if parent is not None:
                candidate = Candidate(
                    parent.clause_id,
                    parent.kind,
                    parent.title or r["title"],
                    r["score"],
                    label,
                )
        if candidate.clause_id not in seen:
            seen.add(candidate.clause_id)
            out.append(candidate)
    # bm25: lower is better; prefer broader provisions on ties.
    return sorted(out, key=lambda c: (c.score, c.clause_id.count(".")))


def _has_matching_ancestor(store: CodeStore, doc_id: str, cid: str, hits) -> bool:
    clause = store.clause(doc_id, cid)
    parent = clause.parent_id if clause else None
    seen: set[str] = set()
    while parent and parent not in seen:
        if parent in hits:
            return True
        seen.add(parent)
        row = store.clause(doc_id, parent)
        parent = row.parent_id if row else None
    return False
