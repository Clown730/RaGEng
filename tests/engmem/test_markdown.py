"""Plain-text answers rendered as Markdown for the WebUI."""

import pytest

from engmem.query.markdown import to_markdown

pytestmark = pytest.mark.offline


def test_structure_is_kept_and_nothing_becomes_a_code_block():
    text = (
        "DMC · piles: Yes - confirmed\n"
        '      "piled foundations are recommended"  (report.docx, para 61)\n'
        "  - raft: indicated\n"
        "CODE TEXT (original wording; the PDF page is the authority)\n"
        "\n[9.6.1.2] p. 149 · part of 9.6.1\n"
        "  9.6.1.2 As,min shall be the larger of (a) and (b)\n"
        "[trace] chat 0.00s | AI calls: 0\n"
    )
    md = to_markdown(text)
    assert md.startswith("**DMC · piles: Yes - confirmed**")
    assert '\n- "piled foundations are recommended"' in md
    assert "- raft: indicated" in md
    assert "**[9.6.1.2]** p. 149" in md
    assert "> 9.6.1.2 As,min shall be" in md
    assert "[trace]" not in md


def test_emphasis_characters_are_escaped():
    md = to_markdown("Title\n  A_s * 2")
    assert "A\\_s \\* 2" in md


def test_evidence_nests_only_under_a_list_item():
    md = to_markdown('P\n  - piles: x\n      "q1"  (a, p. 1)\n')
    assert '    - "q1"' in md


def test_long_first_line_bolds_only_the_label():
    md = to_markdown(
        "Citizen School · People: unknown. " + "None of its documents. " * 5
    )
    assert md.startswith("**Citizen School · People:** unknown.")
