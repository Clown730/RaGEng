"""Short-answer limits are read only from plain wording; anything complex gives nothing."""

import pytest

from engmem.codes.quick import condition_of, limits_in, symbol_notes

pytestmark = pytest.mark.offline


def test_plain_limits_are_read():
    text = (
        "10.6.1.1 For nonprestressed columns, area of longitudinal\n"
        "reinforcement shall be at least 0.01Ag but shall not exceed\n0.08Ag."
    )
    assert limits_in(text) == ["≥ 0.01Ag", "≤ 0.08Ag"]
    assert limits_in("10.6.1.2 the minimum area shall not be less than 0.005Ag.") == [
        "≥ 0.005Ag"
    ]


def test_alternatives_and_exceptions_give_nothing():
    text = "9.6.1.2 As,min shall be the larger of (a) and (b), except as provided in 9.6.1.3. fy limited to a maximum of 80,000 psi."
    assert limits_in(text) == []
    assert (
        limits_in("Av,min shall be in accordance with Table 9.6.3.4, at least 50 mm")
        == []
    )


def test_condition_is_cut_at_a_word():
    long = (
        "10.6.1.1 "
        + "For columns " * 20
        + "area of reinforcement shall be at least 1%."
    )
    assert condition_of(long, "10.6.1.1").endswith("…")
    assert (
        condition_of(
            "10.6.1.2 For oversized columns, the minimum area shall not be less than 0.005Ag.",
            "10.6.1.2",
        )
        == "For oversized columns"
    )


def test_symbol_notes_flag_unreviewed_entries():
    notes = symbol_notes(["≥ 0.01Ag"])
    assert any(n.startswith("`Ag` = gross area") and not n.endswith("†") for n in notes)
