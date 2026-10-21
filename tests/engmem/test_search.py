"""Entry-clause search folds nested matches into the highest section."""

import pytest

from engmem.codes.search import find_entries, query_terms
from tests.engmem.conftest import DOC

from engmem.store.db import ClauseRow

pytestmark = pytest.mark.offline


def _add(store, cid, kind, title, text, parent, context, seq):
    store.add_clause(
        ClauseRow(DOC, cid, kind, title, text, parent, seq), context=context
    )


def test_heading_match_returns_section_not_each_subclause(store):
    _add(
        store,
        "9.6.3",
        "section",
        "Minimum shear reinforcement",
        "9.6.3 Minimum shear reinforcement",
        None,
        "Beams > Reinforcement limits",
        1,
    )
    _add(
        store,
        "9.6.3.1",
        "clause",
        None,
        "9.6.3.1 Av,min shall be provided ...",
        "9.6.3",
        "Beams > Reinforcement limits > Minimum shear reinforcement",
        2,
    )
    _add(
        store,
        "7.6.3",
        "section",
        "Minimum shear reinforcement",
        "7.6.3 Minimum shear reinforcement",
        None,
        "One-way Slabs > Reinforcement limits",
        3,
    )
    found = find_entries(
        store, DOC, "What is the minimum shear reinforcement for beams?"
    )
    assert [c.clause_id for c in found] == ["9.6.3"]
    assert found[0].match == "heading"


def test_falls_back_to_body_text(store):
    _add(
        store,
        "25.4.2.1",
        "clause",
        None,
        "25.4.2.1 Development length ld for deformed bars ...",
        None,
        "Development",
        1,
    )
    found = find_entries(store, DOC, "ld deformed bars")
    assert found and found[0].clause_id == "25.4.2.1" and found[0].match == "all_words"


def test_query_terms_drop_filler_words():
    assert query_terms("What is the minimum shear reinforcement as per ACI code?") == [
        "minimum",
        "shear",
        "reinforcement",
    ]


def test_table_hit_starts_from_the_clause_that_applies_it(store):
    _add(
        store,
        "25.4.2.3",
        "clause",
        None,
        "25.4.2.3 ld shall be calculated in accordance with Table 25.4.2.3.",
        None,
        "Development",
        1,
    )
    _add(
        store,
        "Table 25.4.2.3",
        "table",
        "Development length for deformed bars in tension",
        "Table 25.4.2.3 Development length ...",
        "25.4.2.3",
        "Development",
        2,
    )
    found = find_entries(store, DOC, "development length deformed bars tension")
    assert [c.clause_id for c in found] == ["25.4.2.3"]


def test_plain_member_option_ranks_before_prestressed_sibling(store):
    _add(
        store,
        "20.5.1.3",
        "section",
        "Specified concrete cover requirements",
        "20.5.1.3 Specified concrete cover requirements",
        None,
        "Cover",
        1,
    )
    _add(
        store,
        "20.5.1.3.2",
        "clause",
        "Specified concrete cover for cast-in-place prestressed concrete members",
        "20.5.1.3.2 cover beams prestressed",
        "20.5.1.3",
        "Cover",
        2,
    )
    _add(
        store,
        "20.5.1.3.1",
        "clause",
        "Specified concrete cover for cast-in-place nonprestressed concrete members",
        "20.5.1.3.1 cover beams",
        "20.5.1.3",
        "Cover",
        3,
    )
    _add(
        store,
        "20.5.1.3.4",
        "clause",
        None,
        "20.5.1.3.4 bundled bars",
        "20.5.1.3",
        "Cover",
        4,
    )
    found = find_entries(store, DOC, "concrete cover for beams")
    assert found[0].clause_id == "20.5.1.3.1"
    assert (
        find_entries(store, DOC, "concrete cover for prestressed beams")[0].clause_id
        == "20.5.1.3.2"
    )
