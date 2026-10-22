"""Engineering memory as a service for the API server.

`answer()` returns an answer when the rules can place the question and the
needed data is built; otherwise None, and the caller falls back to LightRAG.
No AI is called here.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass
from pathlib import Path

from engmem.projects.store import ProjectStore
from engmem.query.log import log_question
from engmem.query.chat import Chat
from engmem.query.markdown import to_markdown
from engmem.query.state import ConversationState
from engmem.store.db import DEFAULT_DB_PATH, CodeStore

# These answers are already Markdown (clause text must not be re-escaped).
MARKDOWN_KINDS = {"code", "code_more", "open"}
PROJECT_KINDS = {
    "list_all",
    "filter",
    "fact",
    "card",
    "across",
    "practice",
    "drawing",
    "open",
}


@dataclass
class EngmemAnswer:
    text: str
    markdown: str
    intent: str
    conversation_id: str
    seconds: float

    def metadata(self) -> dict:
        return {
            "answered_by": "engmem",
            "intent": self.intent,
            "conversation_id": self.conversation_id,
            "seconds": round(self.seconds, 4),
            "ai_calls": 0,
        }


def reader_settings() -> dict:
    """ENGMEM_READER=on turns the small local model on for open questions."""
    on = os.getenv("ENGMEM_READER", "off").lower() in ("1", "true", "yes", "on")
    return {
        "reader": on,
        "reader_model": os.getenv("ENGMEM_READER_MODEL", "qwen3:8b"),
        "reader_prompt": os.getenv("ENGMEM_READER_PROMPT", "v2"),
    }


class EngmemService:
    def __init__(self, db_path: str | Path | None = None, enabled: bool | None = None):
        self.db_path = _absolute(
            db_path or os.getenv("ENGMEM_DB", str(DEFAULT_DB_PATH))
        )
        # ENGMEM_FALLBACK=false: unplaced questions get a clear message and no
        # model is ever called (nothing reaches LightRAG or Ollama).
        self.fallback_allowed = os.getenv("ENGMEM_FALLBACK", "true").lower() in (
            "1",
            "true",
            "yes",
        )
        self.last_miss = ""
        if enabled is None:
            enabled = os.getenv("ENGMEM_ENABLED", "true").lower() in (
                "1",
                "true",
                "yes",
            )
        self.enabled = enabled

    def status(self) -> dict:
        info = {
            "enabled": self.enabled,
            "db": str(self.db_path),
            "exists": self.db_path.exists(),
            "fallback_allowed": self.fallback_allowed,
        }
        if not (self.enabled and self.db_path.exists()):
            return info
        projects, codes = self._open()
        try:
            info["projects"] = [p.name for p in projects.projects()]
            info["codes"] = [f"{d['code']} ({d['edition']})" for d in codes.docs()]
        finally:
            projects.close()
            codes.close()
        return info

    def answer(self, question: str, conversation_id: str) -> EngmemAnswer | None:
        self.last_miss = ""
        if not self.enabled:
            self.last_miss = "ENGMEM_ENABLED is off"
            return None
        if not self.db_path.exists():
            self.last_miss = f"database not found: {self.db_path}"
            return None
        t0 = time.perf_counter()
        projects, codes = self._open()
        try:
            state = ConversationState.from_dict(projects.load_state(conversation_id))
            chat = Chat(projects, codes, images=True, **reader_settings())
            text, intent = chat.ask(question, state)
            self._note_weak(question, intent.kind, chat.meta)
            if intent.kind == "unknown":
                self.last_miss = "no rule matched the question"
                return None
            if intent.kind in PROJECT_KINDS and not projects.projects():
                self.last_miss = "project register not built"
                return None  # register not built: let LightRAG answer
            if intent.kind == "code" and not codes.docs():
                self.last_miss = "code library not built"
                return None  # code library not built
            projects.save_state(conversation_id, state.to_dict())
            return EngmemAnswer(
                text,
                text if intent.kind in MARKDOWN_KINDS else to_markdown(text),
                intent.kind,
                conversation_id,
                time.perf_counter() - t0,
            )
        finally:
            projects.close()
            codes.close()

    def _note_weak(self, question: str, kind: str, meta: dict) -> None:
        problem = None
        if kind == "unknown":
            problem = "unplaced"
        elif kind == "open":
            if meta.get("problem"):
                problem = meta["problem"]
        elif kind == "code":
            if meta.get("unknown_words"):
                problem = "word_not_in_code"
            elif meta.get("match") == "any_word":
                problem = "loose_match"
        if problem:
            log_question(
                self.db_path.parent / "weak_questions.jsonl",
                {"question": question, "problem": problem, **meta},
            )

    def no_answer(self, conversation_id: str) -> EngmemAnswer:
        text = (
            "I could not place that question with the rules, and the AI fallback is "
            f"switched off ({self.last_miss or 'no reason recorded'}). Name a project "
            "(e.g. 'foundation of DMC'), ask for 'list of projects', or ask a code "
            "topic ('minimum shear reinforcement per ACI')."
        )
        return EngmemAnswer(text, text, "no_answer", conversation_id, 0.0)

    @staticmethod
    def key(conversation_id: str | None, token_info: dict | None) -> str:
        return conversation_key(conversation_id, token_info)

    def reset(self, conversation_id: str) -> None:
        if self.db_path.exists():
            projects = ProjectStore(self.db_path)
            try:
                projects.clear_state(conversation_id)
            finally:
                projects.close()

    def _open(self) -> tuple[ProjectStore, CodeStore]:
        return ProjectStore(self.db_path), CodeStore(self.db_path)


def _absolute(path: str | Path) -> Path:
    """A relative path is taken from the repo root, not the process folder."""
    p = Path(path)
    return p if p.is_absolute() else Path(__file__).resolve().parent.parent / p


def conversation_key(conversation_id: str | None, token_info: dict | None) -> str:
    """The client's conversation id, or one per user when none is sent."""
    if conversation_id:
        return conversation_id[:128]
    user = (token_info or {}).get("username") or "anonymous"
    return f"user:{user}"
