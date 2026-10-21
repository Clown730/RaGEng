"""Page crops are optional: no image when the PDF is missing or in the terminal;
an entry clause is titled by its section; same-symbol clauses are listed."""

import pytest

from engmem.codes.crops import crop_markdown
from engmem.codes.friendly import friendly_markdown
from engmem.codes.traverse import traverse
from tests.engmem.conftest import DOC, add, edge

pytestmark = pytest.mark.offline


def _chain(store):
    add(
        store,
        "25.4.2",
        "section",
        "25.4.2 Development in tension",
        "25",
        "Development in tension",
    )
    add(
        store,
        "25.4.2.3",
        "clause",
        "25.4.2.3 ld shall be calculated by Table 25.4.2.3.",
        "25.4.2",
    )
    add(
        store,
        "Table 25.4.2.3",
        "table",
        "Table 25.4.2.3—Development length\nrow",
        "25.4.2.3",
    )
    store.add_edges(DOC, [edge("25.4.2.3", "Table 25.4.2.3", "Table 25.4.2.3")])
    return traverse(store, DOC, ["25.4.2.3"])


def test_missing_pdf_gives_no_image_and_no_error(store):
    _chain(store)
    spans = store.spans(DOC, "Table 25.4.2.3")
    assert crop_markdown(spans, "t") == []


def test_entry_leaf_is_titled_by_its_section_and_hints_are_listed(store):
    chain = _chain(store)
    md = friendly_markdown(
        chain,
        code_label="T",
        question=None,
        candidates=None,
        notes=[],
        show_all=False,
        images=True,
        hint_text={"25.4.2.4": "25.4.2.4 ld shall be calculated by the full equation."},
    )
    assert "### 25.4.2 Development in tension" in md
    assert "Related: entry clause" not in md
    assert "**Also check**" in md and "25.4.2.4" in md
    assert "![" not in md  # no source PDF here, so no image
    assert "Table values are not reliable" in md  # falls back to the pointer
