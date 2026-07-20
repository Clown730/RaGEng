from __future__ import annotations

import hashlib
import os
import secrets
import sqlite3
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from lightrag.api.passwords import hash_password


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def to_db_time(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat()


def from_db_time(value: str | None) -> datetime | None:
    if not value:
        return None
    return datetime.fromisoformat(value)


def hash_refresh_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class UserRecord:
    id: int
    username: str
    password_hash: str
    role: str
    is_active: bool
    created_by_admin_id: int | None


@dataclass(frozen=True)
class RefreshTokenRecord:
    id: int
    user_id: int
    token_hash: str
    family_id: str
    device_label: str
    issued_at: datetime
    expires_at: datetime
    used_at: datetime | None
    revoked_at: datetime | None


class UsersRepo:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._memory_conn: sqlite3.Connection | None = None
        if db_path != ":memory:":
            Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        else:
            self._memory_conn = sqlite3.connect(db_path)
            self._memory_conn.row_factory = sqlite3.Row
            self._memory_conn.execute("PRAGMA foreign_keys = ON")
        self._init_schema()

    @classmethod
    def from_runtime(cls, working_dir: str | None = None) -> "UsersRepo":
        db_path = os.getenv("LIGHTRAG_AUTH_DB_PATH")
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
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'user',
                    created_at TEXT NOT NULL,
                    is_active INTEGER NOT NULL DEFAULT 1,
                    created_by_admin_id INTEGER NULL,
                    FOREIGN KEY(created_by_admin_id) REFERENCES users(id)
                );

                CREATE TABLE IF NOT EXISTS refresh_tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    user_id INTEGER NOT NULL,
                    token_hash TEXT NOT NULL UNIQUE,
                    family_id TEXT NOT NULL,
                    device_label TEXT NOT NULL DEFAULT '',
                    issued_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    used_at TEXT NULL,
                    revoked_at TEXT NULL,
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_refresh_tokens_user_id
                    ON refresh_tokens(user_id);
                CREATE INDEX IF NOT EXISTS idx_refresh_tokens_family_id
                    ON refresh_tokens(family_id);
                """
            )

    def count_users(self) -> int:
        with self._connect() as conn:
            row = conn.execute("SELECT COUNT(*) AS count FROM users").fetchone()
            return int(row["count"])

    def has_active_users(self) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM users WHERE is_active = 1 LIMIT 1"
            ).fetchone()
            return row is not None

    def list_usernames(self) -> set[str]:
        with self._connect() as conn:
            return {
                str(row["username"])
                for row in conn.execute("SELECT username FROM users")
            }

    def create_user(
        self,
        username: str,
        password_hash: str,
        role: str = "user",
        created_by_admin_id: int | None = None,
        *,
        is_active: bool = True,
    ) -> UserRecord:
        username = username.strip()
        role = (role or "user").strip() or "user"
        if not username:
            raise ValueError("username is required")
        if not password_hash:
            raise ValueError("password_hash is required")
        now = to_db_time(utc_now())
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (
                    username, password_hash, role, created_at, is_active,
                    created_by_admin_id
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    username,
                    password_hash,
                    role,
                    now,
                    1 if is_active else 0,
                    created_by_admin_id,
                ),
            )
            user_id = int(cursor.lastrowid)
        user = self.get_user_by_id(user_id)
        if user is None:
            raise RuntimeError("created user could not be loaded")
        return user

    def get_user_by_id(self, user_id: int) -> UserRecord | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return self._row_to_user(row)

    def get_user_by_username(self, username: str) -> UserRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE username = ?", (username,)
            ).fetchone()
        return self._row_to_user(row)

    def bootstrap_admin(self, username: str, password: str) -> UserRecord | None:
        if self.count_users() > 0:
            return None
        return self.create_user(username, hash_password(password), role="admin")

    def migrate_legacy_accounts(self, accounts: dict[str, str]) -> int:
        existing = self.list_usernames()
        migrated = 0
        for username, password_spec in accounts.items():
            if username in existing:
                continue
            self.create_user(username, password_spec, role="user")
            migrated += 1
        return migrated

    def create_refresh_token(
        self,
        user_id: int,
        device_label: str = "",
        *,
        expires_in_days: int = 30,
        family_id: str | None = None,
    ) -> tuple[str, RefreshTokenRecord]:
        raw_token = secrets.token_urlsafe(48)
        now = utc_now()
        expires_at = now + timedelta(days=expires_in_days)
        family_id = family_id or str(uuid.uuid4())
        with self._connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO refresh_tokens (
                    user_id, token_hash, family_id, device_label, issued_at,
                    expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    user_id,
                    hash_refresh_token(raw_token),
                    family_id,
                    device_label or "",
                    to_db_time(now),
                    to_db_time(expires_at),
                ),
            )
            token_id = int(cursor.lastrowid)
        record = self.get_refresh_token_by_id(token_id)
        if record is None:
            raise RuntimeError("created refresh token could not be loaded")
        return raw_token, record

    def get_refresh_token(self, raw_token: str) -> RefreshTokenRecord | None:
        token_hash = hash_refresh_token(raw_token)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM refresh_tokens WHERE token_hash = ?", (token_hash,)
            ).fetchone()
        return self._row_to_refresh_token(row)

    def get_refresh_token_by_id(self, token_id: int) -> RefreshTokenRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM refresh_tokens WHERE id = ?", (token_id,)
            ).fetchone()
        return self._row_to_refresh_token(row)

    def rotate_refresh_token(
        self, raw_token: str, device_label: str = ""
    ) -> tuple[str, RefreshTokenRecord, UserRecord]:
        token = self.get_refresh_token(raw_token)
        if token is None:
            raise ValueError("invalid_refresh_token")

        now = utc_now()
        if token.used_at is not None:
            self.revoke_refresh_family(token.family_id)
            raise ValueError("refresh_token_reuse_detected")
        if token.revoked_at is not None or token.expires_at <= now:
            raise ValueError("invalid_refresh_token")

        user = self.get_user_by_id(token.user_id)
        if user is None or not user.is_active:
            raise ValueError("invalid_refresh_token")

        with self._connect() as conn:
            conn.execute(
                "UPDATE refresh_tokens SET used_at = ? WHERE id = ?",
                (to_db_time(now), token.id),
            )
        new_raw, new_record = self.create_refresh_token(
            user.id,
            device_label or token.device_label,
            family_id=token.family_id,
        )
        return new_raw, new_record, user

    def revoke_refresh_token(self, raw_token: str) -> bool:
        token = self.get_refresh_token(raw_token)
        if token is None:
            return False
        with self._connect() as conn:
            conn.execute(
                "UPDATE refresh_tokens SET revoked_at = ? WHERE id = ?",
                (to_db_time(utc_now()), token.id),
            )
        return True

    def revoke_refresh_token_by_id(self, token_id: int, user_id: int) -> bool:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = ?
                WHERE id = ? AND user_id = ? AND revoked_at IS NULL
                """,
                (to_db_time(utc_now()), token_id, user_id),
            )
            return cursor.rowcount > 0

    def revoke_refresh_family(self, family_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = COALESCE(revoked_at, ?)
                WHERE family_id = ?
                """,
                (to_db_time(utc_now()), family_id),
            )

    def revoke_user_tokens(self, user_id: int) -> int:
        with self._connect() as conn:
            cursor = conn.execute(
                """
                UPDATE refresh_tokens
                SET revoked_at = COALESCE(revoked_at, ?)
                WHERE user_id = ?
                """,
                (to_db_time(utc_now()), user_id),
            )
            return int(cursor.rowcount)

    def list_sessions(self, user_id: int) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, device_label, issued_at, expires_at, used_at, revoked_at
                FROM refresh_tokens
                WHERE user_id = ?
                ORDER BY issued_at DESC
                """,
                (user_id,),
            ).fetchall()
        return [
            {
                "id": int(row["id"]),
                "device_label": row["device_label"],
                "issued_at": row["issued_at"],
                "expires_at": row["expires_at"],
                "used_at": row["used_at"],
                "revoked_at": row["revoked_at"],
                "active": row["used_at"] is None and row["revoked_at"] is None,
            }
            for row in rows
        ]

    @staticmethod
    def _row_to_user(row: sqlite3.Row | None) -> UserRecord | None:
        if row is None:
            return None
        return UserRecord(
            id=int(row["id"]),
            username=str(row["username"]),
            password_hash=str(row["password_hash"]),
            role=str(row["role"]),
            is_active=bool(row["is_active"]),
            created_by_admin_id=(
                int(row["created_by_admin_id"])
                if row["created_by_admin_id"] is not None
                else None
            ),
        )

    @staticmethod
    def _row_to_refresh_token(row: sqlite3.Row | None) -> RefreshTokenRecord | None:
        if row is None:
            return None
        return RefreshTokenRecord(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            token_hash=str(row["token_hash"]),
            family_id=str(row["family_id"]),
            device_label=str(row["device_label"]),
            issued_at=from_db_time(row["issued_at"]) or utc_now(),
            expires_at=from_db_time(row["expires_at"]) or utc_now(),
            used_at=from_db_time(row["used_at"]),
            revoked_at=from_db_time(row["revoked_at"]),
        )
