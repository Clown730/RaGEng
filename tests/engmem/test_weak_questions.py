"""Words the code lacks are named; a chapter-only match shows an outline; weak
questions are logged; synonyms come from a plain file."""

import json

import pytest

from engmem.codes.search import correct_terms, unknown_words
from engmem.projects.store import ProjectStore
from engmem.query.chat import Chat
from engmem.query.log import log_question, review
from engmem.query.state import ConversationState
from tests.engmem.conftest import DOC, add

pytestmark = pytest.mark.offline


def _foundations(store):
    add(store, "13", "chapter", "13 Foundations", title="Foundations")
    add(
        store,
        "13.3",
        "section",
        "13.3 Shallow foundations",
        "13",
        "Shallow foundations",
    )
    add(store, "13.3.1", "clause", "13.3.1 Depth shall be at least 150 mm.", "13.3")


def test_word_missing_from_the_code_is_named(store):
    _foundations(store)
    assert unknown_words(store, DOC, "strap foundation") == ["strap"]
    assert unknown_words(store, DOC, "shallow foundation") == []


def test_chapter_only_match_shows_an_outline_not_clauses(store):
    _foundations(store)
    chat = Chat(ProjectStore(":memory:"), store)
    text, intent = chat.ask(
        "do you know about strap foundation as per TEST",
        ConversationState(code_doc=DOC),
    )
    assert intent.kind == "code"
    assert "does not use the word 'strap'" in text
    assert "Shallow foundations" in text and "Short answer" not in text
    assert chat.meta["unknown_words"] == ["strap"]


def test_synonyms_are_read_from_a_plain_file(store, tmp_path, monkeypatch):
    _foundations(store)
    path = tmp_path / "syn.json"
    path.write_text(json.dumps({"words": {"deepish": "shallow"}}))
    monkeypatch.setenv("ENGMEM_SYNONYMS", str(path))
    question, changes = correct_terms(store, DOC, "deepish foundations")
    assert changes == {"deepish": "shallow"} and "shallow" in question


def test_weak_questions_are_logged_and_reviewed(tmp_path):
    path = tmp_path / "weak.jsonl"
    log_question(
        path,
        {
            "question": "strap foundation",
            "problem": "word_not_in_code",
            "unknown_words": ["strap"],
            "entry": "13",
        },
    )
    log_question(path, {"question": "weather", "problem": "unplaced"})
    text = review(path)
    assert "strap  x1" in text and "unplaced 1" in text
    assert "No weak questions" in review(tmp_path / "none.jsonl")
