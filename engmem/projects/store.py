"""SQLite access for the project register and conversation state."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable

from engmem.projects.rules import Fact
from engmem.store.db import DEFAULT_DB_PATH

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


@dataclass(frozen=True)
class ProjectRow:
    project_id: str
    name: str
    aliases: list[str]


class ProjectStore:
    def __init__(self, path: str | Path = DEFAULT_DB_PATH):
        if str(path) != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(path))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        self.conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))

    def close(self) -> None:
        self.conn.close()

    # ---- writing -----------------------------------------------------

    def reset_project(self, project_id: str, name: str, aliases: list[str]) -> None:
        self.conn.execute("DELETE FROM project WHERE project_id = ?", (project_id,))
        self.conn.execute(
            "INSERT INTO project VALUES (?, ?, ?, ?)",
            (
                project_id,
                name,
                json.dumps(aliases),
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )

    def add_doc(self, project_id: str, path: str, sha256: str, units: int) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO project_doc VALUES (?, ?, ?, ?)",
            (project_id, path, sha256, units),
        )

    def add_facts(self, project_id: str, facts: Iterable[Fact]) -> None:
        self.conn.executemany(
            "INSERT INTO project_fact VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            [
                (
                    project_id,
                    f.field,
                    f.value,
                    f.strength,
                    f.path,
                    f.loc,
                    f.quote,
                    f.rule,
                )
                for f in facts
            ],
        )

    def commit(self) -> None:
        self.conn.commit()

    # ---- reading -----------------------------------------------------

    def projects(self) -> list[ProjectRow]:
        rows = self.conn.execute("SELECT * FROM project ORDER BY name").fetchall()
        return [
            ProjectRow(r["project_id"], r["name"], json.loads(r["aliases"]))
            for r in rows
        ]

    def project(self, project_id: str) -> ProjectRow | None:
        r = self.conn.execute(
            "SELECT * FROM project WHERE project_id = ?", (project_id,)
        ).fetchone()
        return (
            ProjectRow(r["project_id"], r["name"], json.loads(r["aliases"]))
            if r
            else None
        )

    def docs(self, project_id: str) -> list[sqlite3.Row]:
        return self.conn.execute(
            "SELECT * FROM project_doc WHERE project_id = ? ORDER BY path",
            (project_id,),
        ).fetchall()

    def facts(self, project_id: str, field: str | None = None) -> list[Fact]:
        sql = "SELECT * FROM project_fact WHERE project_id = ?"
        args: tuple = (project_id,)
        if field:
            sql += " AND field = ?"
            args += (field,)
        return [
            Fact(
                r["field"],
                r["value"],
                r["strength"],
                r["path"],
                r["loc"],
                r["quote"],
                r["rule"],
            )
            for r in self.conn.execute(sql + " ORDER BY rowid", args).fetchall()
        ]

    # ---- conversation state ------------------------------------------

    def load_state(self, conv_id: str) -> dict | None:
        r = self.conn.execute(
            "SELECT state FROM conversation WHERE conv_id = ?", (conv_id,)
        ).fetchone()
        return json.loads(r["state"]) if r else None

    def save_state(self, conv_id: str, state: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO conversation VALUES (?, ?, ?)",
            (
                conv_id,
                json.dumps(state),
                datetime.now(timezone.utc).isoformat(timespec="seconds"),
            ),
        )
        self.conn.commit()

    def clear_state(self, conv_id: str) -> None:
        self.conn.execute("DELETE FROM conversation WHERE conv_id = ?", (conv_id,))
        self.conn.commit()
