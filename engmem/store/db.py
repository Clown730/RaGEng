"""SQLite access for the code library (clauses, spans, edges, search index)."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

SCHEMA_PATH = Path(__file__).with_name("schema.sql")
DEFAULT_DB_PATH = Path("data") / "engmem" / "engmem.sqlite"


@dataclass(frozen=True)
class ClauseRow:
    doc_id: str
    clause_id: str
    kind: str
    title: str | None
    text: str
    parent_id: str | None
    seq: int


@dataclass(frozen=True)
class SpanRow:
    file_path: str
    page_index: int
    printed_page: int | None
    bbox: tuple[float, float, float, float]


@dataclass(frozen=True)
class EdgeRow:
    src_id: str
    dst_ref: str
    dst_id: str | None
    edge_type: str
    method: str
    reason: str | None
    evidence: str | None


class CodeStore:
    """Thin wrapper over one SQLite file. Not thread-safe; one per process."""

    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        self.path = Path(path)
        if str(path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    def close(self) -> None:
        self.conn.close()

    # ---- writing -----------------------------------------------------

    def reset_doc(
        self,
        doc_id: str,
        code: str,
        edition: str,
        *,
        amendment: str | None = None,
        national_annex: str | None = None,
        title: str | None = None,
    ) -> None:
        """Drop everything stored for ``doc_id`` and register it again."""
        c = self.conn
        for table in (
            "clause",
            "clause_span",
            "clause_edge",
            "loaded_page",
            "toc_entry",
        ):
            c.execute(f"DELETE FROM {table} WHERE doc_id = ?", (doc_id,))
        c.execute("DELETE FROM clause_fts WHERE doc_id = ?", (doc_id,))
        c.execute("DELETE FROM source_file WHERE doc_id = ?", (doc_id,))
        c.execute("DELETE FROM code_doc WHERE doc_id = ?", (doc_id,))
        c.execute(
            "INSERT INTO code_doc (doc_id, code, edition, amendment, national_annex, title, built_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                doc_id,
                code,
                edition,
                amendment,
                national_annex,
                title,
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )

    def add_file(self, doc_id: str, path: str, sha256: str, pages: int) -> int:
        cur = self.conn.execute(
            "INSERT INTO source_file (doc_id, path, sha256, pages) VALUES (?, ?, ?, ?)",
            (doc_id, path, sha256, pages),
        )
        return int(cur.lastrowid)

    def add_loaded_page(
        self, doc_id: str, printed_page: int, file_id: int, page_index: int
    ) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO loaded_page VALUES (?, ?, ?, ?)",
            (doc_id, printed_page, file_id, page_index),
        )

    def add_toc_entry(
        self, doc_id: str, section_id: str, title: str, printed_page: int
    ) -> None:
        self.conn.execute(
            "INSERT OR IGNORE INTO toc_entry VALUES (?, ?, ?, ?)",
            (doc_id, section_id, title, printed_page),
        )

    def add_clause(self, row: ClauseRow, context: str = "") -> None:
        self.conn.execute(
            "INSERT INTO clause VALUES (?, ?, ?, ?, ?, ?, ?)",
            (
                row.doc_id,
                row.clause_id,
                row.kind,
                row.title,
                row.text,
                row.parent_id,
                row.seq,
            ),
        )
        self.conn.execute(
            "INSERT INTO clause_fts (doc_id, clause_id, title, context, text) VALUES (?, ?, ?, ?, ?)",
            (row.doc_id, row.clause_id, row.title or "", context, row.text),
        )

    def add_span(
        self,
        doc_id: str,
        clause_id: str,
        file_id: int,
        page_index: int,
        printed_page: int | None,
        bbox: tuple[float, float, float, float],
    ) -> None:
        self.conn.execute(
            "INSERT INTO clause_span VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (doc_id, clause_id, file_id, page_index, printed_page, *bbox),
        )

    def add_edges(self, doc_id: str, edges: Iterable[EdgeRow]) -> None:
        self.conn.executemany(
            "INSERT OR IGNORE INTO clause_edge VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    doc_id,
                    e.src_id,
                    e.dst_ref,
                    e.dst_id,
                    e.edge_type,
                    e.method,
                    e.reason,
                    e.evidence,
                )
                for e in edges
            ],
        )

    def commit(self) -> None:
        self.conn.commit()

    # ---- reading -----------------------------------------------------

    def doc(self, doc_id: str) -> sqlite3.Row | None:
        return self.conn.execute(
            "SELECT * FROM code_doc WHERE doc_id = ?", (doc_id,)
        ).fetchone()

    def docs(self) -> list[sqlite3.Row]:
        return self.conn.execute("SELECT * FROM code_doc ORDER BY doc_id").fetchall()

    def clause(self, doc_id: str, clause_id: str) -> ClauseRow | None:
        r = self.conn.execute(
            "SELECT * FROM clause WHERE doc_id = ? AND clause_id = ?",
            (doc_id, clause_id),
        ).fetchone()
        return ClauseRow(**dict(r)) if r else None

    def children(self, doc_id: str, clause_id: str) -> list[ClauseRow]:
        rows = self.conn.execute(
            "SELECT * FROM clause WHERE doc_id = ? AND parent_id = ? ORDER BY seq",
            (doc_id, clause_id),
        ).fetchall()
        return [ClauseRow(**dict(r)) for r in rows]

    def outgoing(self, doc_id: str, clause_id: str) -> list[EdgeRow]:
        rows = self.conn.execute(
            "SELECT src_id, dst_ref, dst_id, edge_type, method, reason, evidence"
            " FROM clause_edge WHERE doc_id = ? AND src_id = ?",
            (doc_id, clause_id),
        ).fetchall()
        return [EdgeRow(**dict(r)) for r in rows]

    def incoming(self, doc_id: str, clause_id: str, edge_type: str) -> list[EdgeRow]:
        rows = self.conn.execute(
            "SELECT src_id, dst_ref, dst_id, edge_type, method, reason, evidence"
            " FROM clause_edge WHERE doc_id = ? AND dst_id = ? AND edge_type = ?",
            (doc_id, clause_id, edge_type),
        ).fetchall()
        return [EdgeRow(**dict(r)) for r in rows]

    def spans(self, doc_id: str, clause_id: str) -> list[SpanRow]:
        rows = self.conn.execute(
            "SELECT f.path, s.page_index, s.printed_page, s.x0, s.y0, s.x1, s.y1"
            " FROM clause_span s JOIN source_file f ON f.file_id = s.file_id"
            " WHERE s.doc_id = ? AND s.clause_id = ? ORDER BY s.rowid",
            (doc_id, clause_id),
        ).fetchall()
        return [
            SpanRow(
                r["path"],
                r["page_index"],
                r["printed_page"],
                (r["x0"], r["y0"], r["x1"], r["y1"]),
            )
            for r in rows
        ]

    def search(self, doc_id: str, fts_query: str, limit: int = 10) -> list[sqlite3.Row]:
        """BM25 search; title and context weigh more than body text."""
        return self.conn.execute(
            "SELECT f.clause_id, c.kind, c.title, bm25(clause_fts, 0, 0, 8.0, 3.0, 1.0) AS score"
            " FROM clause_fts f JOIN clause c ON c.doc_id = f.doc_id AND c.clause_id = f.clause_id"
            " WHERE clause_fts MATCH ? AND f.doc_id = ? AND c.kind != 'commentary'"
            " ORDER BY score LIMIT ?",
            (fts_query, doc_id, limit),
        ).fetchall()

    def counts(self, doc_id: str) -> dict[str, int]:
        q = self.conn.execute
        kinds = dict(
            q(
                "SELECT kind, COUNT(*) FROM clause WHERE doc_id = ? GROUP BY kind",
                (doc_id,),
            ).fetchall()
        )
        edges = q(
            "SELECT COUNT(*) FROM clause_edge WHERE doc_id = ?", (doc_id,)
        ).fetchone()[0]
        unresolved = q(
            "SELECT COUNT(*) FROM clause_edge WHERE doc_id = ? AND dst_id IS NULL",
            (doc_id,),
        ).fetchone()[0]
        pages = q(
            "SELECT COUNT(*) FROM loaded_page WHERE doc_id = ?", (doc_id,)
        ).fetchone()[0]
        return {**kinds, "edges": edges, "unresolved_edges": unresolved, "pages": pages}

    def unresolved_by_reason(self, doc_id: str) -> dict[str, int]:
        return dict(
            self.conn.execute(
                "SELECT COALESCE(reason, '?'), COUNT(*) FROM clause_edge"
                " WHERE doc_id = ? AND dst_id IS NULL GROUP BY reason",
                (doc_id,),
            ).fetchall()
        )
