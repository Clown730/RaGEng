"""Open questions: routed past the register, answered with sources, the reader
optional and never trusted without its checks."""

import pytest

from engmem.projects.passages import add_passages
from engmem.projects.reader import Unit
from engmem.projects.store import ProjectStore
from engmem.query import open_answer
from engmem.query.chat import Chat
from engmem.query.reader import ReaderResult
from engmem.query.router import route
from engmem.query.state import ConversationState

pytestmark = pytest.mark.offline


def _store():
    s = ProjectStore(":memory:")
    s.reset_project("dmc", "DMC", ["dmc"])
    s.add_doc("dmc", "report.docx", "x", 2)
    add_passages(
        s.conn,
        "dmc",
        "report.docx",
        [
            Unit(
                "report.docx",
                "para 276",
                "Core area consists of 2500mm thick raft supported by 1200mm diameter piles.",
                "para",
            ),
            Unit(
                "report.docx",
                "para 300",
                "The slab is 450mm thick and cast with grade C40 concrete throughout.",
                "para",
            ),
        ],
    )
    s.commit()
    return s


def test_question_beyond_the_register_is_open_but_plain_field_questions_are_not():
    s = _store()
    rows = s.projects()
    state = ConversationState()
    assert route("what dia for pile is used in DMC", rows, state).kind == "open"
    assert route("foundation of DMC", rows, state).kind == "fact"
    assert route("what type of foundation used in DMC", rows, state).kind == "fact"


def test_open_answer_shows_passage_source_without_the_model():
    s = _store()
    chat = Chat(s)
    text, intent = chat.ask("what dia for pile is used in DMC", ConversationState())
    assert intent.kind == "open"
    assert "1200mm diameter piles" in text and "report.docx · para 276" in text
    assert "Searched 2 passages in 1 document(s) of DMC" in text
    assert "Summary written by the local model" not in text


def test_verified_reader_answer_is_shown_with_its_quote_and_source(monkeypatch):
    s = _store()
    monkeypatch.setattr(
        open_answer.reader_mod,
        "read",
        lambda *a, **k: ReaderResult(
            "verified",
            "1200 mm piles.",
            [{"n": 1, "text": "supported by 1200mm diameter piles"}],
            1.0,
        ),
    )
    text, meta = open_answer.answer_open(s, "what dia for pile", "dmc", True, "m", "v2")
    assert "1200 mm piles." in text and "report.docx · para 276" in text
    assert "Check the source" in text and meta["problem"] is None


def test_rejected_reader_answer_shows_passages_and_says_why(monkeypatch):
    s = _store()
    monkeypatch.setattr(
        open_answer.reader_mod, "read", lambda *a, **k: ReaderResult("bad_number")
    )
    text, meta = open_answer.answer_open(s, "what dia for pile", "dmc", True, "m", "v2")
    assert "failed the source check" in text and "Closest passages" in text
    assert meta["problem"] == "reader_bad_number"


def test_no_matching_passage_says_not_found_is_not_absent():
    s = _store()
    text, meta = open_answer.answer_open(s, "zzzqqq", "dmc", False, "m", "v2")
    assert "No passage matches" in text and "does not mean it is absent" in text
    assert meta["problem"] == "no_passages"
