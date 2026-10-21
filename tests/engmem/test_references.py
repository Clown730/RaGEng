"""Reference extraction and resolution on real ACI 318 sentences."""

import pytest

from engmem.codes.references import Resolver, extract_references

pytestmark = pytest.mark.offline


def refs(src, text):
    return {(r.dst_ref, r.edge_type) for r in extract_references(src, text)}


def test_except_as_provided_in_is_exception_in():
    text = "9.6.1.2 As,min shall be the larger of (a) and (b), except as provided in 9.6.1.3."
    assert refs("9.6.1.2", text) == {("9.6.1.3", "exception_in")}


def test_need_not_be_satisfied_is_exception_to_each_target():
    text = (
        "9.6.1.3 If As provided at every section is at least one-third greater than As "
        "required by analysis, 9.6.1.1 and 9.6.1.2 need not be satisfied."
    )
    assert refs("9.6.1.3", text) == {
        ("9.6.1.1", "exception_to"),
        ("9.6.1.2", "exception_to"),
    }


def test_contrasting_part_of_sentence_is_not_an_exception():
    text = (
        "The minimum reinforcement requirements of 9.6.4 need not be satisfied, "
        "but the detailing requirements of 9.7.5 and 9.7.6.3 apply."
    )
    assert refs("9.5.4.2", text) == {
        ("9.6.4", "exception_to"),
        ("9.7.5", "refers_to"),
        ("9.7.6.3", "refers_to"),
    }


def test_condition_according_to_is_applies_under():
    text = (
        "9.6.3.4 If shear reinforcement is required and torsional effects can be neglected "
        "according to 9.5.4.1, Av,min shall be in accordance with Table 9.6.3.4."
    )
    assert refs("9.6.3.4", text) == {
        ("9.5.4.1", "applies_under"),
        ("Table 9.6.3.4", "refers_to"),
    }


def test_except_for_the_cases_in_table():
    text = (
        "Av,min shall be provided in all regions except for the cases in Table 9.6.3.1."
    )
    assert refs("9.6.3.1", text) == {("Table 9.6.3.1", "exception_in")}


@pytest.mark.parametrize(
    "text",
    [
        "h ≤ greater of 2.5tf or 0.5bw and h ≤ 600 mm",
        "the ratio shall not be less than 1.0 nor greater than 2.5 times d",
        "ρℓ ≥ 0.0025 + 0.5(2.5 – hw/ℓw)(ρt – 0.0025)",
        "load combinations in ASCE/SEI 7, Section 2.4, and the allowable strength",
        "AASHTO LRFD Bridge Design Specifications, Articles 5.8.4.4.2, 5.8.4.4.3, and 5.8.4.5",
        "(0.33 + 0.08fc′)Ac",
    ],
)
def test_numbers_and_other_standards_are_not_clause_references(text):
    assert refs("1.1", text) == set()


def test_table_part_letter_and_chapter_references():
    text = (
        "Tth shall be calculated in accordance with Table 22.7.4.1(a) and Chapter 21."
    )
    found = {(r.dst_ref, r.target_id) for r in extract_references("22.7.4.1", text)}
    assert found == {("Table 22.7.4.1(a)", "Table 22.7.4.1(a)"), ("Chapter 21", "21")}


def test_own_heading_number_is_not_a_reference():
    assert refs(
        "9.7.1.1", "9.7.1.1 Concrete cover shall be in accordance with 20.5.1."
    ) == {("20.5.1", "refers_to")}


def test_resolver_explains_misses():
    toc = [("25.1", 509), ("25.2", 509), ("25.5", 534), ("9.6", 149), ("9.7", 152)]
    loaded = set(range(140, 221))
    r = Resolver({"9.6.1.3", "Table 22.7.4.1"}, toc, loaded)
    [hit] = extract_references("9.6.1.2", "except as provided in 9.6.1.3.")
    assert r.resolve("9.6.1.2", hit).dst_id == "9.6.1.3"
    # 25.4 is missing from the contents; bounded by 25.2..25.5, pages not loaded.
    [dev] = extract_references("9.7.1.2", "in accordance with 25.4.")
    assert r.resolve("9.7.1.2", dev).reason == "page_not_loaded"
    # 9.6.9 would sit on loaded pages 149-152 but does not exist.
    [ghost] = extract_references("9.6.1", "in accordance with 9.6.9.")
    assert r.resolve("9.6.1", ghost).reason == "not_found"
    # No contents entries at all for chapter 30: the page cannot be known.
    [far] = extract_references("9.6.1", "in accordance with 30.2.1.")
    assert r.resolve("9.6.1", far).reason == "unknown_page"
    # A stored table without its part letter still resolves.
    [tbl] = extract_references("22.7.4.1", "in accordance with Table 22.7.4.1(b).")
    assert r.resolve("22.7.4.1", tbl).dst_id == "Table 22.7.4.1"


def test_section_of_previous_edition_is_not_a_link():
    text = (
        "Mechanical splices prequalified to Type 2 requirements of ACI CODE- 318-19 "
        "Section 20.5.7.6 shall be deemed to satisfy Class L."
    )
    assert refs("25.5.7.2.5", text) == set()
    # The current edition is still linked.
    assert refs("1.1", "in accordance with ACI CODE-318-25 Section 20.5.1") == {
        ("20.5.1", "refers_to")
    }


def test_list_items_are_separate_sentences():
    text = (
        "18.10.2.3 Reinforcement shall be developed in accordance with 25.4, 25.5, and "
        "(a) through (d): (a) Except at the top of a wall, reinforcement need not extend "
        "more than ld. \x07(b) At locations of yielding, develop 1.25fy in accordance with 25.4."
    )
    assert refs("18.10.2.3", text) == {("25.4", "refers_to"), ("25.5", "refers_to")}


def test_not_required_inside_a_where_condition_is_a_condition():
    text = (
        "18.10.6.5 Where special boundary elements are not required by 18.10.6.2 or "
        "18.10.6.3, (a) and (b) shall be satisfied: (a) Except where Vu is small, "
        "transverse reinforcement shall satisfy 18.7.5.2."
    )
    assert refs("18.10.6.5", text) == {
        ("18.10.6.2", "applies_under"),
        ("18.10.6.3", "applies_under"),
        ("18.7.5.2", "refers_to"),
    }


def test_reference_after_the_condition_is_not_a_condition():
    text = "If Tu < ϕTth, where Tth is given in 22.7, torsion may be neglected."
    assert refs("9.5.4.1", text) == {("22.7", "refers_to")}
