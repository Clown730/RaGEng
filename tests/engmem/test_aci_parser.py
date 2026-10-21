"""Heading detection rules of the ACI layout parser."""

import pytest

from engmem.codes.aci_parser import CLAUSE_HEAD, _is_bold_heading

pytestmark = pytest.mark.offline

BOLD = "TimesNewRomanPS-BoldMT"
REGULAR = "TimesNewRomanPSMT"


def span(text, font):
    return {"text": text, "font": font}


def test_bold_number_is_a_heading():
    assert _is_bold_heading([span("9.6.1.2 ", BOLD), span("As,min shall", REGULAR)])


def test_regular_number_then_bold_space_is_a_heading():
    # How the publisher set "9.3.1 Minimum beam depth".
    assert _is_bold_heading(
        [span("9.3.1", REGULAR), span(" ", BOLD), span("Minimum beam depth", "Italic")]
    )


def test_figure_label_with_bold_symbol_is_not_a_heading():
    # "1.25 Pne" inside an interaction-diagram figure.
    assert not _is_bold_heading([span("1.25 ", "Roman"), span("P", "BoldObl")])


def test_heading_number_may_stand_alone_on_its_line():
    m = CLAUSE_HEAD.match("18.12.5")
    assert m and m.group(2) == "18.12.5" and m.group(3) is None
