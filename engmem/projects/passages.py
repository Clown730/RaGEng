"""Cut project documents into short located passages and search them. No AI.

This is the open-question path: nothing here knows about piles, wind or
concrete. Any document that was read gets indexed, and any question is a
text search over it (BM25, then a re-rank by how many of the question's
words a passage holds). Wording differences are handled by a synonyms file
and by correcting misspellings against the words the documents really use.
"""

from __future__ import annotations

import difflib
import re
import sqlite3
from dataclasses import dataclass

from engmem.codes.search import STOPWORDS, synonyms
from engmem.projects.reader import Unit, sentences

MAX_CHARS = 480
CHATTY = {"used", "use", "using", "provided", "adopted", "much", "many", "give", "tell"}


@dataclass(frozen=True)
class Hit:
    passage_id: int
    project_id: str
    path: str
    loc: str
    text: str
    score: float
    covered: int  # how many of the question's words the passage holds
    asked: int


def split_digits(text: str) -> str:
    """'1200mm' -> '1200 mm' so a number is found with or without its unit."""
    return re.sub(r"(?<=\d)(?=[A-Za-z])|(?<=[A-Za-z])(?=\d)", " ", text)


def passages_of(unit: Unit) -> list[str]:
    """Whole sentences grouped up to MAX_CHARS. A table row stays one passage
    and carries its table header, so a bare row is still readable."""
    if unit.kind == "table_row":
        head = f"{unit.context} :: " if unit.context else ""
        return [(head + " ".join(unit.text.split()))[: MAX_CHARS * 2]]
    out: list[str] = []
    current = ""
    for s in sentences(unit):
        if current and len(current) + len(s) + 1 > MAX_CHARS:
            out.append(current)
            current = ""
        current = f"{current} {s}".strip()
    if current:
        out.append(current)
    return [p for p in out if len(p) >= 25 and re.search(r"[A-Za-z]{3}", p)]


def add_passages(
    conn: sqlite3.Connection, project_id: str, path: str, units: list[Unit]
) -> int:
    seen: set[str] = set()
    n = 0
    for unit in units:
        for text in passages_of(unit):
            if text in seen:  # repeated headers and footers
                continue
            seen.add(text)
            cur = conn.execute(
                "INSERT INTO project_passage (project_id, path, loc, text) VALUES (?, ?, ?, ?)",
                (project_id, path, unit.loc, text),
            )
            conn.execute(
                "INSERT INTO passage_fts (rowid, project_id, text) VALUES (?, ?, ?)",
                (cur.lastrowid, project_id, split_digits(text)),
            )
            n += 1
    return n


def question_terms(question: str, drop: set[str] = frozenset()) -> list[str]:
    words = re.findall(r"[a-z][a-z0-9']+|\d+(?:\.\d+)?", split_digits(question).lower())
    mapping = synonyms()
    out: list[str] = []
    for w in words:
        w = mapping.get(w, w)
        if w in STOPWORDS or w in CHATTY or w in drop or len(w) < 2:
            continue
        if w not in out:
            out.append(w)
    return out


def _vocab(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT term FROM passage_vocab")}


def fix_misspellings(conn: sqlite3.Connection, terms: list[str]) -> list[str]:
    vocab = _vocab(conn)
    fixed = []
    for t in terms:
        if t in vocab or len(t) < 5 or t.isdigit():
            fixed.append(t)
            continue
        near = difflib.get_close_matches(t, vocab, n=1, cutoff=0.8)
        fixed.append(near[0] if near else t)
    return fixed


def search(
    conn: sqlite3.Connection,
    question: str,
    project_id: str | None = None,
    limit: int = 5,
    drop: set[str] = frozenset(),
) -> list[Hit]:
    terms = fix_misspellings(conn, question_terms(question, drop))
    if not terms:
        return []
    match = " OR ".join(f'"{t}"' for t in terms)
    sql = (
        "SELECT p.passage_id, p.project_id, p.path, p.loc, p.text, bm25(passage_fts) AS score "
        "FROM passage_fts f JOIN project_passage p ON p.passage_id = f.rowid "
        "WHERE passage_fts MATCH ?"
    )
    args: list = [match]
    if project_id:
        sql += " AND p.project_id = ?"
        args.append(project_id)
    rows = conn.execute(sql + " ORDER BY score LIMIT 200", args).fetchall()
    stems = [t.rstrip("s") for t in terms]
    hits = []
    for r in rows:
        body = split_digits(r["text"]).lower()
        covered = sum(1 for s in stems if re.search(rf"\b{re.escape(s)}", body))
        hits.append(Hit(r[0], r[1], r[2], r[3], r[4], r["score"], covered, len(terms)))
    # Most question words first; BM25 breaks ties (score is lower = better).
    hits.sort(key=lambda h: (-h.covered, h.score))
    return hits[:limit]
