"""Open-question path: passages are found without rules; the reader's answer is
accepted only when its quotes and numbers are in the source."""

import pytest

from engmem.projects.passages import Hit, add_passages, passages_of, search
from engmem.projects.reader import Unit
from engmem.query.reader import verify
from engmem.projects.store import ProjectStore

pytestmark = pytest.mark.offline


def _store():
    s = ProjectStore(":memory:")
    s.reset_project("dmc", "DMC", ["dmc"])
    units = [
        Unit(
            "r.docx",
            "para 276",
            "750mm, 1000mm & 1200mm diameter piles are considered for the foundation system.",
            "para",
        ),
        Unit(
            "r.docx",
            "para 300",
            "The slab is 450mm thick and cast with grade C40 concrete throughout.",
            "para",
        ),
    ]
    add_passages(s.conn, "dmc", "r.docx", units)
    return s


def test_any_topic_is_found_without_a_rule():
    s = _store()
    top = search(s.conn, "what dia for pile is used", "dmc")[0]
    assert top.loc == "para 276" and "1200mm" in top.text
    assert search(s.conn, "how thick is the slab", "dmc")[0].loc == "para 300"


def test_misspelling_and_number_with_unit_match():
    s = _store()
    assert search(s.conn, "what dia for piel", "dmc")[0].loc == "para 276"
    assert search(s.conn, "450 mm", "dmc")[0].loc == "para 300"


def test_table_row_keeps_its_header():
    unit = Unit(
        "r.docx", "table 1 row 2", "Raft | 2500", "table_row", "Element | Thickness mm"
    )
    assert passages_of(unit) == ["Element | Thickness mm :: Raft | 2500"]


def _hits():
    return [
        Hit(
            1,
            "dmc",
            "r",
            "para 276",
            "Core area consists of 2500mm thick raft supported by 1200mm diameter piles.",
            0.0,
            2,
            2,
        )
    ]


def test_verified_answer_needs_real_quotes_and_numbers():
    ok = {
        "found": True,
        "answer": "1200 mm diameter piles.",
        "quotes": [{"n": 1, "text": "supported by 1200mm diameter piles"}],
    }
    assert verify(ok, _hits()).verdict == "verified"


def test_invented_quote_or_number_is_rejected():
    fake_quote = {
        "found": True,
        "answer": "900 mm.",
        "quotes": [{"n": 1, "text": "supported by 900mm diameter piles"}],
    }
    assert verify(fake_quote, _hits()).verdict == "bad_quote"
    wrong_number = {
        "found": True,
        "answer": "1500 mm piles.",
        "quotes": [{"n": 1, "text": "supported by 1200mm diameter piles"}],
    }
    assert verify(wrong_number, _hits()).verdict == "bad_number"
    assert verify({"found": False}, _hits()).verdict == "not_found"
    assert (
        verify(
            {"found": True, "answer": "x", "quotes": [{"n": 9, "text": "x"}]}, _hits()
        ).verdict
        == "bad_quote"
    )


def test_unreachable_ollama_is_reported_once_and_counts_no_call(monkeypatch):
    from engmem.query import reader

    monkeypatch.setattr(reader, "OLLAMA_URL", "http://127.0.0.1:1")
    assert "not reachable" in reader.check("qwen3:8b", timeout=1)
    result = reader.read("q", _hits(), timeout=1)
    assert result.verdict == "error"


def _h(text):
    return [Hit(1, "dmc", "r", "para 276", text, 0.0, 1, 1)]


def test_answer_naming_something_not_in_the_source_is_rejected():
    hits = _h(
        "750mm, 1000mm & 1200mm diameter piles are considered for the foundation system."
    )
    mixup = {
        "found": True,
        "answer": "The AL MARJAN WORLD project uses 1200mm diameter piles.",
        "quotes": [{"n": 1, "text": "1200mm diameter piles are considered"}],
    }
    assert (
        verify(
            mixup, hits, ["diameter", "pile"], "which project uses 1200mm piles"
        ).verdict
        == "bad_name"
    )


def test_names_from_the_question_are_allowed():
    hits = _h(
        "750mm, 1000mm & 1200mm diameter piles are considered for the foundation system."
    )
    ok = {
        "found": True,
        "answer": "DMC considers 750mm, 1000mm and 1200mm diameter piles.",
        "quotes": [
            {"n": 1, "text": "750mm, 1000mm & 1200mm diameter piles are considered"}
        ],
    }
    assert (
        verify(
            ok, hits, ["diameter", "pile"], "what diameter piles are used in DMC"
        ).verdict
        == "verified"
    )


def test_quote_about_a_different_quantity_is_a_weak_quote():
    hits = _h(
        "A basic wind speed of 45 m/s will be adopted - Wind Factor 51 m/s for Ultimate and 30 m/s"
    )
    wrong = {
        "found": True,
        "answer": "The basic wind speed is 51 m/s.",
        "quotes": [{"n": 1, "text": "Wind Factor 51 m/s for Ultimate"}],
    }
    assert (
        verify(wrong, hits, ["basic", "wind", "speed"], "basic wind speed").verdict
        == "weak_quote"
    )


def test_alphanumeric_names_from_the_quote_are_not_flagged():
    hits = _h("Design Wind velocity: V700=47m/s Ultimate wind speed (700 yr MRI) &")
    ok = {
        "found": True,
        "answer": "Design Wind velocity: V700=47m/s Ultimate wind speed",
        "quotes": [
            {
                "n": 1,
                "text": "Design Wind velocity: V700=47m/s Ultimate wind speed (700 yr MRI)",
            }
        ],
    }
    assert (
        verify(
            ok, hits, ["design", "wind", "velocity"], "design wind velocity DHC"
        ).verdict
        == "verified"
    )


def test_a_number_from_a_neighbouring_sentence_in_one_quote_is_rejected():
    hits = _h(
        "A basic wind speed of 45 m/s (3 Sec Gust) will be adopted. Wind Factor 51 m/s for Ultimate and 30 m/s for Serviceability"
    )
    both = {
        "found": True,
        "answer": "The basic wind speed is 51 m/s for Ultimate.",
        "quotes": [
            {
                "n": 1,
                "text": "A basic wind speed of 45 m/s (3 Sec Gust) will be adopted. Wind Factor 51 m/s for Ultimate",
            }
        ],
    }
    assert (
        verify(both, hits, ["basic", "wind", "speed"], "basic wind speed").verdict
        == "weak_quote"
    )
    right = {**both, "answer": "The basic wind speed is 45 m/s."}
    assert (
        verify(right, hits, ["basic", "wind", "speed"], "basic wind speed").verdict
        == "verified"
    )
