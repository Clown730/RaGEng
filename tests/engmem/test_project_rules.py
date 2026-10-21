"""Project fact rules on sentences taken from the real reports."""

import pytest

from engmem.projects.reader import Unit
from engmem.projects.rules import (
    building_type_facts,
    code_facts,
    concrete_grade_facts,
    foundation_facts,
    location_facts,
    people_facts,
    uae_facts,
)

pytestmark = pytest.mark.offline


def unit(text, kind="page", loc="p. 5", context=""):
    return Unit("r.pdf", loc, text, kind, context)


def values(facts):
    return {(f.value, f.strength) for f in facts}


def test_decision_sentence_confirms_piles():
    u = unit(
        "Based on the loads, the proposed foundation system for this project is piled foundations."
    )
    assert values(foundation_facts(u)) == {("piles", "confirmed")}


def test_settlement_criteria_only_indicate():
    u = unit("Settlements of the piled footings will be limited to 10mm.")
    assert values(foundation_facts(u)) == {("piles", "indicated")}


def test_cover_table_row_is_only_a_mention():
    u = unit("Bored cast in-situ piles | 75", kind="table_row", loc="table 13 row 2")
    assert values(foundation_facts(u)) == {("piles", "mentioned")}


def test_not_recommended_is_rejected():
    u = unit(
        "The use of shallow foundations (raft foundations) under current conditions is not recommended."
    )
    assert values(foundation_facts(u)) == {("raft", "rejected")}


def test_decision_word_in_previous_sentence_does_not_count():
    u = unit(
        "An HDPE bonded solution is recommended as per specifications. "
        "Specification of watertight concrete for the raft foundation and retaining walls."
    )
    assert ("raft", "confirmed") not in values(foundation_facts(u))


def test_lead_in_line_carries_the_decision():
    u = unit(
        "Two foundation systems shall be adopted:\nTower Area: Raft foundation supported on piles"
    )
    assert ("piles", "confirmed") in values(foundation_facts(u))


def test_software_capability_is_only_a_mention():
    u = unit(
        "SAFE is used for Finite Element modelling of concrete floors and raft foundations."
    )
    assert values(foundation_facts(u)) == {("raft", "mentioned")}


def test_location_needs_located_in_and_ignores_office_address():
    assert values(location_facts(unit("Date Dubai, U. A. E."))) == set()
    u = unit(
        "The proposed development is an extension of an educational facility located in Al Satwa, Dubai."
    )
    assert values(location_facts(u)) == {("Dubai, UAE", "confirmed")}


def test_in_the_uae_only_indicates_the_country():
    u = unit(
        "Ground water in the UAE is extremely aggressive due to the presence of sulphates."
    )
    assert values(uae_facts(u)) == {("UAE", "indicated")}


def test_generic_building_sentence_is_not_this_project():
    u = unit(
        "This is very important for a retail building which typically requires open spaces in this project."
    )
    assert ("retail", "confirmed") not in values(building_type_facts(u))
    u = unit(
        "This report outlines the design of the DMC Plot 2A tower residential project located in Dubai."
    )
    assert ("residential", "confirmed") in values(building_type_facts(u))


def test_codes_with_editions():
    u = unit(
        "Design to IS 456:2000, IS-1893-2016, ACI 318M-25, ASCE/SEI 7-16, AISC 341-2010 and DBC 2021."
    )
    assert {f.value for f in code_facts(u)} >= {
        "IS 456-2000",
        "IS 1893-2016",
        "ACI 318M-25",
        "ASCE 7-16",
        "AISC 341-2010",
        "Dubai Building Code 2021",
    }


def test_concrete_grades_pdf_and_docx_tables():
    pdf = unit("Concrete grades\nColumns\n50(60)\nM40\nM12 bolts")
    assert {f.value for f in concrete_grade_facts(pdf)} == {"50/60 MPa", "M40"}
    row = unit(
        "Piles | 40/50 | min cement",
        kind="table_row",
        loc="table 12 row 3",
        context="Structural Element | Minimum Grade f'c/fcu (N/mm2) | Comments",
    )
    assert {f.value for f in concrete_grade_facts(row)} == {"40/50 MPa"}


def test_people_are_document_roles():
    u = unit(
        "Revision Date\nPrepared By\nMohammad Arastu\nChecked By\nKiran Joshi\nApproved By\nApproved By"
    )
    assert {f.value for f in people_facts(u)} == {
        "Mohammad Arastu (Prepared by)",
        "Kiran Joshi (Checked by)",
    }
