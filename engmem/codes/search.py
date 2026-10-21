"""Find entry clauses for a question with full-text search. No AI.

Three passes, stopping at the first that finds anything:
1. every word appears in the clause's heading path (title + ancestor titles),
2. every word appears anywhere in the clause,
3. any word appears.
Matches nested under another match are folded into the highest one, so
"minimum shear reinforcement beam" returns 9.6.3 rather than each 9.6.3.x.
"""

from __future__ import annotations

import difflib
import json
import os
import re
from pathlib import Path
from dataclasses import dataclass

from engmem.store.db import CodeStore

STOPWORDS = {
    "anything",
    "can",
    "could",
    "detail",
    "details",
    "explain",
    "help",
    "info",
    "information",
    "know",
    "rule",
    "rules",
    "something",
    "want",
    "would",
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


# Everyday words the code states differently: resources/engmem_synonyms.json
# (override with ENGMEM_SYNONYMS), edited by hand, no code change needed.
SYNONYMS_FILE = (
    Path(__file__).resolve().parents[2] / "resources" / "engmem_synonyms.json"
)


def synonyms() -> dict[str, str]:
    path = Path(os.getenv("ENGMEM_SYNONYMS", str(SYNONYMS_FILE)))
    try:
        words = json.loads(path.read_text(encoding="utf-8")).get("words", {})
        return {str(k).lower(): str(v).lower() for k, v in words.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def correct_terms(
    store: CodeStore, doc_id: str, question: str
) -> tuple[str, dict[str, str]]:
    """Fix misspelled words against the code's own heading words. A word is
    only changed when it is not itself a heading word and one close match
    exists (so "colaumn" -> "column"). Returns the question and the changes."""
    vocab: set[str] = set()
    for (title,) in store.conn.execute(
        "SELECT DISTINCT title FROM clause WHERE doc_id = ? AND title IS NOT NULL",
        (doc_id,),
    ):
        vocab.update(w.rstrip("s") for w in re.findall(r"[a-z]{4,}", title.lower()))
    changes: dict[str, str] = {}
    mapping = synonyms()
    for term in query_terms(question):
        if term in mapping:
            changes[term] = mapping[term]
    # A word split in two ("rein forcement") is rejoined when the whole is a heading word.
    words = re.findall(r"[a-z]+", question.lower())
    consumed: set[str] = set()
    for a, b in zip(words, words[1:]):
        joined = a + b
        if (
            len(joined) >= 7
            and joined.rstrip("s") in vocab
            and not (a in vocab and b in vocab)
        ):
            changes[f"{a} {b}"] = joined
            consumed.update((a, b))
    for term in query_terms(question):
        if term in consumed or term in mapping:
            continue
        if len(term) < 5 or term in vocab or term.rstrip("s") in vocab:
            continue
        near = difflib.get_close_matches(term, vocab, n=2, cutoff=0.8)
        if len(near) == 1:
            changes[term] = near[0]
    for wrong, right in changes.items():
        question = re.sub(
            rf"\b{re.escape(wrong).replace(chr(92) + ' ', chr(92) + 's+')}\b",
            right,
            question,
            flags=re.I,
        )
    return question, changes


def find_entries(
    store: CodeStore, doc_id: str, question: str, limit: int = 5
) -> list[Candidate]:
    terms = query_terms(question)
    if not terms:
        return []
    found = _by_title_fit(
        _drop_definitions(_search_passes(store, doc_id, terms, limit)), terms
    )
    chapter = _member_chapter(store, doc_id, terms)
    exact = bool(found) and found[0].match == "heading"
    if chapter and not exact and not _in_chapter(found, chapter):
        # The question names a member (columns, beams, walls): start from that
        # member's chapter instead of a better-worded clause in another one.
        rest = [t for t in terms if _member_chapter(store, doc_id, [t]) != chapter]
        inside = _search_passes(store, doc_id, rest, limit, within=chapter)
        if inside:
            inside = [
                Candidate(c.clause_id, c.kind, c.title, c.score, "member")
                for c in inside
            ]
            return (inside[:3] + [c for c in found if c not in inside])[:limit]
    return found


def _by_title_fit(found: list[Candidate], terms: list[str]) -> list[Candidate]:
    """Someone who types a heading ("design loads") wants that heading. Rank
    first the candidates whose title says exactly the question's words, then
    those whose title is fully covered by them; the text score breaks ties."""
    asked = {_singular(t) for t in terms}

    def fit(c: Candidate) -> tuple[int, float]:
        words = {_singular(w) for w in query_terms(c.title or "")}
        if not words:
            return (2, 0.0)
        exact = words == asked
        covered = len(words & asked) / len(words)
        return (0 if exact else 1, -covered)

    return sorted(found, key=lambda c: (*fit(c), c.score))


def _drop_definitions(found: list[Candidate]) -> list[Candidate]:
    """Notation (2) and terminology/definitions (2.3) match every topic word;
    they are never the requirement, so they are kept only when nothing else is."""
    kept = [c for c in found if c.clause_id.split(".")[0] not in ("2", "3")]
    return kept or found


def _singular(word: str) -> str:
    return word[:-1] if word.endswith("s") and not word.endswith("ss") else word


def _member_chapter(store: CodeStore, doc_id: str, terms: list[str]) -> str | None:
    """Which chapter a question's topic word belongs to, learned from the
    code's own headings. A word that names a chapter (columns -> Columns) wins;
    otherwise a word whose section headings sit mostly in one chapter
    (pile -> Foundations) points there. Ambiguous words point nowhere."""
    chapters = {
        r["clause_id"]: {
            _singular(w) for w in re.findall(r"[a-z]+", (r["title"] or "").lower())
        }
        for r in store.conn.execute(
            "SELECT clause_id, title FROM clause WHERE doc_id = ? AND kind = 'chapter'",
            (doc_id,),
        )
    }
    named = {
        cid for t in terms for cid, words in chapters.items() if _singular(t) in words
    }
    if len(named) == 1:
        return named.pop()
    if named:
        return None
    votes: dict[str, int] = {}
    for t in terms:
        rows = store.conn.execute(
            "SELECT clause_id FROM clause WHERE doc_id = ? AND kind = 'section'"
            " AND lower(title) LIKE ?",
            (doc_id, f"%{_singular(t)}%"),
        ).fetchall()
        counts: dict[str, int] = {}
        for r in rows:
            top = r["clause_id"].split(".")[0]
            if top not in ("1", "2", "3"):
                counts[top] = counts.get(top, 0) + 1
        total = sum(counts.values())
        if total >= 2:
            best = max(counts, key=counts.get)
            if counts[best] / total >= 0.6:
                votes[best] = votes.get(best, 0) + 1
    if votes:
        ranked = sorted(votes.items(), key=lambda kv: -kv[1])
        if len(ranked) == 1 or ranked[0][1] > ranked[1][1]:
            return ranked[0][0]
    return None


def _in_chapter(found: list[Candidate], chapter: str) -> bool:
    return bool(found) and found[0].clause_id.split(".")[0] == chapter


def _search_passes(
    store: CodeStore,
    doc_id: str,
    terms: list[str],
    limit: int,
    within: str | None = None,
) -> list[Candidate]:
    if not terms:
        return []
    quoted = [f'"{t}"' for t in terms]
    passes = [
        ("heading", "{title context} : (" + " AND ".join(quoted) + ")"),
        ("all_words", " AND ".join(quoted)),
        ("any_word", " OR ".join(quoted)),
    ]
    for label, fts_query in passes:
        rows = store.search(doc_id, fts_query, limit=500 if within else 50)
        if within:
            rows = [r for r in rows if r["clause_id"].split(".")[0] == within]
        if rows:
            ranked = _prefer_default_member(
                store, doc_id, _fold(store, doc_id, rows, label), terms
            )
            return _merge_siblings(
                store, doc_id, ranked, {r["clause_id"] for r in rows}, label
            )[:limit]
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


# Plain reinforced concrete is ACI's default member type. When the question
# does not say otherwise and the top two matches are sibling options, rank
# the plain one first; the other stays listed as an alternative.
SPECIAL_MEMBER_WORDS = ("prestressed", "precast", "lightweight", "seismic")


def _prefer_default_member(
    store: CodeStore, doc_id: str, ranked: list[Candidate], terms: list[str]
) -> list[Candidate]:
    if len(ranked) < 2:
        return ranked
    first, second = ranked[0], ranked[1]
    a, b = store.clause(doc_id, first.clause_id), store.clause(doc_id, second.clause_id)
    if not (a and b and a.parent_id and a.parent_id == b.parent_id):
        return ranked

    def special(c: Candidate) -> bool:
        words = re.findall(r"[a-z]+", (c.title or "").lower())
        return any(w in SPECIAL_MEMBER_WORDS and w not in terms for w in words)

    if special(first) and not special(second):
        return [second, first, *ranked[2:]]
    return ranked


def _merge_siblings(
    store: CodeStore,
    doc_id: str,
    ranked: list[Candidate],
    hit_ids: set[str],
    label: str,
) -> list[Candidate]:
    """If two of the top three matches are options under one parent and every
    option under that parent matched (cover for cast-in-place / prestressed /
    precast), start from the parent so all options are shown instead of
    silently picking one. 9.6.1 and 9.6.2 are not merged into 9.6, because
    9.6.3 (shear) and 9.6.4 (torsion) did not match."""
    top = ranked[:3]
    parents: dict[str, list[Candidate]] = {}
    for c in top:
        row = store.clause(doc_id, c.clause_id)
        if row and row.parent_id:
            parents.setdefault(row.parent_id, []).append(c)
    for parent_id, group in parents.items():
        if len(group) < 2:
            continue
        parent = store.clause(doc_id, parent_id)
        options = [
            ch.clause_id
            for ch in store.children(doc_id, parent_id)
            if ch.kind in ("clause", "section")
        ]
        if parent is None or not all(o in hit_ids for o in options):
            continue
        merged = Candidate(parent_id, parent.kind, parent.title, group[0].score, label)
        rest = [c for c in ranked if c not in group]
        return [merged, *rest]
    return ranked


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


def unknown_words(store: CodeStore, doc_id: str, question: str) -> list[str]:
    """Question words that appear nowhere in this code ("strap")."""
    out = []
    for t in query_terms(question):
        if len(t) >= 5 and not store.search(doc_id, f'"{t}"', limit=1):
            out.append(t)
    return out[:3]
