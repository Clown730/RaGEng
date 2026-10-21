"""Clause traversal: completeness, exceptions, cycles, limits, narrowing."""

import pytest

from engmem.codes.traverse import symbols_in, traverse
from tests.engmem.conftest import DOC, add, edge

pytestmark = pytest.mark.offline


def _beam_store(store):
    add(
        store,
        "9.6",
        "section",
        "9.6—Reinforcement limits",
        title="Reinforcement limits",
    )
    add(
        store,
        "9.6.1",
        "section",
        "9.6.1 Minimum flexural reinforcement",
        parent="9.6",
        title="Minimum flexural reinforcement",
    )
    add(store, "9.6.1.1", "clause", "9.6.1.1 As,min shall be provided.", parent="9.6.1")
    add(
        store,
        "9.6.1.2",
        "clause",
        "9.6.1.2 As,min shall be the larger of (a) and (b), except as provided in 9.6.1.3.",
        parent="9.6.1",
    )
    add(
        store,
        "9.6.1.3",
        "clause",
        "9.6.1.3 9.6.1.1 and 9.6.1.2 need not be satisfied.",
        parent="9.6.1",
    )
    add(store, "R9.6.1.2", "commentary", "R9.6.1.2 Flange in tension needs more.")
    store.add_edges(
        DOC,
        [
            edge("9.6.1.2", "9.6.1.3", "9.6.1.3", "exception_in"),
            edge("9.6.1.3", "9.6.1.1", "9.6.1.1", "exception_to"),
            edge("9.6.1.3", "9.6.1.2", "9.6.1.2", "exception_to"),
        ],
    )


def test_section_entry_collects_subclauses_scope_and_commentary(store):
    _beam_store(store)
    chain = traverse(store, DOC, ["9.6.1"])
    assert [n.clause.clause_id for n in chain.nodes] == [
        "9.6.1",
        "9.6.1.1",
        "9.6.1.2",
        "9.6.1.3",
    ]
    assert [c.clause_id for c in chain.scope] == ["9.6"]
    assert chain.nodes[2].commentary.clause_id == "R9.6.1.2"
    assert chain.status == "complete"
    assert chain.cycles_skipped > 0  # exceptions point back at visited clauses


def test_incoming_exception_is_found_from_a_single_clause(store):
    _beam_store(store)
    chain = traverse(store, DOC, ["9.6.1.1"])
    ids = {n.clause.clause_id: n for n in chain.nodes}
    assert "9.6.1.3" in ids
    assert ids["9.6.1.3"].via == "exception_to" and ids["9.6.1.3"].via_from == "9.6.1.1"


def test_unresolved_reference_makes_chain_incomplete(store):
    add(
        store,
        "9.7.1.2",
        "clause",
        "9.7.1.2 Development lengths shall be in accordance with 25.4.",
    )
    store.add_edges(DOC, [edge("9.7.1.2", "25.4", None, reason="page_not_loaded")])
    chain = traverse(store, DOC, ["9.7.1.2"])
    assert chain.status == "incomplete"
    assert [(u.ref, u.reason) for u in chain.unresolved] == [
        ("25.4", "page_not_loaded")
    ]


def test_cycle_terminates(store):
    add(store, "1.1", "clause", "1.1 see 1.2")
    add(store, "1.2", "clause", "1.2 see 1.1")
    store.add_edges(DOC, [edge("1.1", "1.2", "1.2"), edge("1.2", "1.1", "1.1")])
    chain = traverse(store, DOC, ["1.1"])
    assert [n.clause.clause_id for n in chain.nodes] == ["1.1", "1.2"]
    assert chain.cycles_skipped == 1
    assert chain.status == "complete"


def test_depth_limit_is_reported_not_hidden(store):
    for i in range(1, 6):
        add(store, f"2.{i}", "clause", f"2.{i} text")
    store.add_edges(
        DOC, [edge(f"2.{i}", f"2.{i + 1}", f"2.{i + 1}") for i in range(1, 5)]
    )
    chain = traverse(store, DOC, ["2.1"], max_depth=2)
    assert [n.clause.clause_id for n in chain.nodes] == ["2.1", "2.2", "2.3"]
    assert chain.truncated == ["2.3"]
    assert chain.status == "incomplete"


def test_missing_entry_is_reported(store):
    chain = traverse(store, DOC, ["99.9"])
    assert chain.missing_entries == ["99.9"] and chain.status == "incomplete"


def test_section_reference_is_narrowed_by_named_symbol(store):
    add(
        store,
        "9.5.4.1",
        "clause",
        "9.5.4.1 If Tu < ϕTth, where Tth is given in 22.7, torsion may be neglected.",
    )
    add(store, "22.7", "section", "22.7—Torsional strength", title="Torsional strength")
    add(
        store,
        "22.7.3.1",
        "clause",
        "22.7.3.1 Tu shall not exceed the limit.",
        parent="22.7",
    )
    add(
        store,
        "22.7.4.1",
        "clause",
        "22.7.4.1 Threshold torsion Tth shall be calculated by Table 22.7.4.1.",
        parent="22.7",
    )
    add(
        store,
        "22.7.6.1",
        "clause",
        "22.7.6.1 Transverse reinforcement shall be provided.",
        parent="22.7",
    )
    # A fourth sub-clause, so 22.7 is too big to read in full and is narrowed.
    add(
        store,
        "22.7.7.1",
        "clause",
        "22.7.7.1 Longitudinal reinforcement shall be provided.",
        parent="22.7",
    )
    evidence = "If Tu < ϕTth, where Tth is given in 22.7, torsion may be neglected."
    store.add_edges(DOC, [edge("9.5.4.1", "22.7", "22.7", evidence=evidence)])
    chain = traverse(store, DOC, ["9.5.4.1"])
    ids = [n.clause.clause_id for n in chain.nodes]
    assert ids == ["9.5.4.1", "22.7", "22.7.4.1"]
    [note] = chain.section_notes
    assert (
        note.symbols == ["Tth"]
        and note.followed == ["22.7.4.1"]
        and note.not_followed == 3
    )
    assert chain.status == "incomplete"


def test_symbols_in_running_text():
    assert symbols_in("where Av,min and fc′ and ϕ are used; If Vc applies") == [
        "Av,min",
        "fc′",
        "ϕ",
        "Vc",
    ]


def test_same_section_clause_sharing_factor_symbols_is_hinted(store):
    add(
        store,
        "25.4.2",
        "section",
        "25.4.2 Development in tension",
        title="Development in tension",
    )
    add(
        store,
        "25.4.2.3",
        "clause",
        "25.4.2.3 ld shall be calculated by Table 25.4.2.3.",
        parent="25.4.2",
    )
    add(
        store,
        "Table 25.4.2.3",
        "table",
        "Table 25.4.2.3 fy ψ tψ eψ g / 2.1λ√fc′",
        parent="25.4.2.3",
    )
    add(
        store,
        "25.4.2.5",
        "clause",
        "25.4.2.5 Modification factors ψt, ψe, ψg and λ per Table 25.4.2.5.",
        parent="25.4.2",
    )
    add(
        store,
        "25.4.2.2",
        "clause",
        "25.4.2.2 Ktr shall not be smaller than 0.5db.",
        parent="25.4.2",
    )
    store.add_edges(DOC, [edge("25.4.2.3", "Table 25.4.2.3", "Table 25.4.2.3")])
    chain = traverse(store, DOC, ["25.4.2.3"])
    assert [(h.clause_id, h.shared) for h in chain.symbol_hints] == [
        ("25.4.2.5", ["λ", "ψe", "ψg", "ψt"])
    ]
    assert chain.status == "explicit_complete" and not chain.complete


def test_small_section_reference_is_read_in_full(store):
    add(
        store,
        "18.10.2.3",
        "clause",
        "18.10.2.3 Mechanical splices shall conform to 18.2.7.",
    )
    add(
        store,
        "18.2.7",
        "section",
        "18.2.7 Mechanical splices",
        title="Mechanical splices",
    )
    add(
        store,
        "18.2.7.1",
        "clause",
        "18.2.7.1 Splices shall be Class S.",
        parent="18.2.7",
    )
    add(
        store,
        "18.2.7.2",
        "clause",
        "18.2.7.2 Splices shall not be within 2h.",
        parent="18.2.7",
    )
    store.add_edges(
        DOC,
        [
            edge(
                "18.10.2.3",
                "18.2.7",
                "18.2.7",
                evidence="Mechanical splices shall conform to 18.2.7.",
            )
        ],
    )
    chain = traverse(store, DOC, ["18.10.2.3"])
    assert [n.clause.clause_id for n in chain.nodes] == [
        "18.10.2.3",
        "18.2.7",
        "18.2.7.1",
        "18.2.7.2",
    ]
    assert chain.section_notes == []


def test_section_reference_narrowed_by_title_words(store):
    add(
        store,
        "18.10.2.3",
        "clause",
        "18.10.2.3 Reinforcement shall be developed in tension in accordance with 25.4.",
    )
    add(store, "25.4", "section", "25.4 Development", title="Development and anchorage")
    for i, title in enumerate(
        [
            "Development of deformed bars in tension",
            "Development of standard hooks in compression",
            "Anchorage of strands",
            "Mechanical anchorage",
        ],
        start=2,
    ):
        add(
            store,
            f"25.4.{i}",
            "section",
            f"25.4.{i} {title}",
            parent="25.4",
            title=title,
        )
        add(store, f"25.4.{i}.1", "clause", f"25.4.{i}.1 text", parent=f"25.4.{i}")
    store.add_edges(
        DOC,
        [
            edge(
                "18.10.2.3",
                "25.4",
                "25.4",
                evidence="Reinforcement shall be developed in tension in accordance with 25.4.",
            )
        ],
    )
    chain = traverse(store, DOC, ["18.10.2.3"])
    [note] = chain.section_notes
    assert note.followed == ["25.4.2"] and note.words == ["develop", "tension"]
    assert "25.4.2.1" in [n.clause.clause_id for n in chain.nodes]
