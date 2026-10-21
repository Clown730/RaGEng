"""Misspelled words are corrected, and a named member keeps its own chapter."""

import pytest

from engmem.codes.search import correct_terms, find_entries
from tests.engmem.conftest import DOC, add

pytestmark = pytest.mark.offline


def _library(store):
    add(store, "9", "chapter", "9 Beams", title="Beams")
    add(
        store,
        "9.6",
        "section",
        "9.6 Minimum flexural reinforcement",
        "9",
        "Minimum flexural reinforcement",
    )
    add(
        store,
        "9.6.1",
        "clause",
        "9.6.1 Minimum flexural reinforcement in beams.",
        "9.6",
    )
    add(store, "10", "chapter", "10 Columns", title="Columns")
    add(
        store,
        "10.6",
        "section",
        "10.6 Minimum longitudinal reinforcement",
        "10",
        "Minimum longitudinal reinforcement",
    )
    add(
        store,
        "10.6.1",
        "clause",
        "10.6.1 Minimum longitudinal reinforcement in columns.",
        "10.6",
    )


def test_misspelling_is_corrected_from_headings(store):
    _library(store)
    question, changes = correct_terms(store, DOC, "minimum reinforcement for colaumn")
    assert changes == {"colaumn": "column"} and "column" in question
    assert correct_terms(store, DOC, "minimum reinforcement for columns")[1] == {}


def test_named_member_starts_in_its_chapter(store):
    _library(store)
    found = find_entries(store, DOC, "minimum flexural reinforcement for column")
    assert found[0].clause_id.split(".")[0] == "10"
    beams = find_entries(store, DOC, "minimum flexural reinforcement for beam")
    assert beams[0].clause_id.startswith("9.")


def test_split_word_is_rejoined(store):
    _library(store)
    question, changes = correct_terms(store, DOC, "minimum rein forcement for column")
    assert changes == {"rein forcement": "reinforcement"}
    assert "reinforcement" in question


def test_selftest_finds_exact_headings(store):
    from engmem.codes import selftest

    _library(store)
    add(
        store,
        "10.7",
        "section",
        "10.7 Lateral support of bars",
        "10",
        "Lateral support of bars",
    )
    result = selftest.run(store, DOC)
    assert result["cases"] >= 2
    hit, total = result["totals"]["heading"]
    assert hit == total
