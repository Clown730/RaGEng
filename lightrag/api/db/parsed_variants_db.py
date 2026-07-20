from __future__ import annotations

import os
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass(frozen=True)
class ParsedVariantRecord:
    doc_id: str
    parser_engine: str
    status: str
    storage_ref: str
    parsed_at: str | None
    updated_at: str


class ParsedVariantsRepo:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._memory_conn: sqlite3.Connection | None = None
        if db_path == ":memory:":
            self._memory_conn = sqlite3.connect(db_path)
            self._memory_conn.row_factory = sqlite3.Row
        else:
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @classmethod
    def from_runtime(cls, working_dir: str | None = None) -> "ParsedVariantsRepo":
        db_path = os.getenv("LIGHTRAG_VARIANTS_DB_PATH") or os.getenv(
            "LIGHTRAG_AUTH_DB_PATH"
        )
        if not db_path:
            if working_dir:
                db_path = str(Path(working_dir) / "lightrag_auth.sqlite")
            else:
                db_path = ":memory:"
        return cls(db_path)

    def _connect(self) -> sqlite3.Connection:
        if self._memory_conn is not None:
            return self._memory_conn
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS document_parses (
                    doc_id TEXT NOT NULL,
                    parser_engine TEXT NOT NULL,
                    parsed_at TEXT NULL,
                    status TEXT NOT NULL,
                    storage_ref TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    PRIMARY KEY (doc_id, parser_engine)
                )
                """
            )

    def upsert_variant(
        self,
        *,
        doc_id: str,
        parser_engine: str,
        status: str,
        storage_ref: str = "",
        parsed_at: str | None = None,
    ) -> None:
        now = utc_now_iso()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO document_parses (
                    doc_id, parser_engine, parsed_at, status, storage_ref, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(doc_id, parser_engine) DO UPDATE SET
                    parsed_at = excluded.parsed_at,
                    status = excluded.status,
                    storage_ref = excluded.storage_ref,
                    updated_at = excluded.updated_at
                """,
                (doc_id, parser_engine, parsed_at, status, storage_ref, now),
            )

    def list_variants(self, doc_id: str) -> list[ParsedVariantRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM document_parses
                WHERE doc_id = ?
                ORDER BY parser_engine
                """,
                (doc_id,),
            ).fetchall()
        return [self._row_to_record(row) for row in rows]

    def delete_doc_variants(self, doc_id: str) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                "DELETE FROM document_parses WHERE doc_id = ?", (doc_id,)
            )
            return int(cursor.rowcount)

    def delete_all(self) -> int:
        with self._connect() as conn:
            cursor = conn.execute("DELETE FROM document_parses")
            return int(cursor.rowcount)

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> ParsedVariantRecord:
        return ParsedVariantRecord(
            doc_id=str(row["doc_id"]),
            parser_engine=str(row["parser_engine"]),
            status=str(row["status"]),
            storage_ref=str(row["storage_ref"]),
            parsed_at=row["parsed_at"],
            updated_at=str(row["updated_at"]),
        )
