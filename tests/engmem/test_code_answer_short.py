"""Chat code answers are short; 'show all' expands them. Status covers the full chain."""

import pytest

from engmem.codes.answer import format_answer
from engmem.codes.traverse import traverse
from engmem.projects.store import ProjectStore
from engmem.query.chat import Chat
from engmem.query.router import route
from engmem.query.state import ConversationState
from tests.engmem.conftest import DOC, add, edge

pytestmark = pytest.mark.offline


def _two_hop(store):
    add(store, "9.6.3", "clause", "9.6.3 Av,min applies as in 22.7.", title="Shear")
    add(store, "22.7", "clause", "22.7 Torsion details LINKED-TEXT.")
    store.add_edges(DOC, [edge("9.6.3", "22.7", "22.7")])


def test_short_form_shows_entry_only_and_names_the_rest(store):
    _two_hop(store)
    chain = traverse(store, DOC, ["9.6.3"])
    text = format_answer(chain, code_label="T", show_all=False)
    assert "Av,min applies" in text and "LINKED-TEXT" not in text
    assert "1 of 2" in text and "Not shown: 22.7" in text
    assert "show all 2 clauses" in text
    assert "Status:" in text and "2 clause(s)" in text


def test_full_form_is_unchanged(store):
    _two_hop(store)
    chain = traverse(store, DOC, ["9.6.3"])
    text = format_answer(chain, code_label="T")
    assert "LINKED-TEXT" in text and "Not shown" not in text


def test_show_all_routes_only_after_a_code_answer():
    q = "show all 2 clauses"
    assert route(q, [], ConversationState(last_code_entry="9.6.3")).kind == "code_more"
    assert route(q, [], ConversationState()).kind != "code_more"


def test_chat_expands_last_code_answer(store):
    _two_hop(store)
    chat = Chat(ProjectStore(":memory:"), store)
    state = ConversationState(code_doc=DOC, last_code_entry="9.6.3")
    text, intent = chat.ask("show all 2 clauses", state)
    assert intent.kind == "code_more" and "LINKED-TEXT" in text


def test_friendly_view_joins_lines_keeps_words_and_hides_nothing_silently(store):
    from engmem.codes.friendly import friendly_markdown

    add(store, "9.6", "section", "9.6 Limits", title="Limits")
    add(
        store,
        "9.6.1",
        "clause",
        "9.6.1 Av shall be at least\nthe larger of (a)\n__\nand (b) 0.35bw.",
        "9.6",
    )
    chain = traverse(store, DOC, ["9.6"])
    md = friendly_markdown(
        chain,
        code_label="T",
        question=None,
        candidates=None,
        notes=["Read x as y."],
        show_all=True,
    )
    assert "**9.6.1** Av shall be at least the larger of (a) and (b) 0.35bw." in md
    assert "*Read x as y.*" in md and "Complete" in md
    assert "\n__\n" not in md
