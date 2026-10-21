"""The project conversation from the plan, on the 5 real design basis reports."""

from pathlib import Path

import pytest

from engmem.projects.build import build_projects
from engmem.projects.store import ProjectStore
from engmem.query.chat import Chat
from engmem.query.state import ConversationState

pytestmark = pytest.mark.offline

DBR = Path(__file__).resolve().parents[2] / "resources" / "DBR"


@pytest.fixture(scope="module")
def chat():
    if not DBR.exists():
        pytest.skip("DBR sample reports not present")
    store = ProjectStore(":memory:")
    report = build_projects(store, DBR)
    assert len(report.projects) == 5
    assert any(
        "pages already in another file" in s for s in report.skipped
    )  # Gurugram splits
    yield Chat(store, None)
    store.close()


def test_conversation_keeps_its_thread(chat):
    state = ConversationState()
    text, _ = chat.ask("Show me school projects we have done in Dubai", state)
    assert "1 of 5" in text and "Citizen School" in text
    text, _ = chat.ask("Which of those had piles?", state)
    assert "Indicated only" in text and "Citizen School" in text
    text, _ = chat.ask("Did School 3 have piles?", state)
    assert "can't tell which one" in text
    text, _ = chat.ask("Give me the pile details from School 1", state)
    assert "piled footings will be limited to 10mm" in text and "p. 19" in text
    text, _ = chat.ask("Find the drawing and show its location", state)
    assert "No drawings are registered for Citizen School" in text
    text, _ = chat.ask("Who worked on that project?", state)
    assert "Citizen School" in text and "unknown" in text


def test_strength_wording_per_project(chat):
    s = ConversationState()
    assert "Yes - confirmed" in chat.ask("Does DMC have piles?", s)[0]
    assert "only mentioned" in chat.ask("Does DHC have piles?", s)[0]
    assert "unknown whether it had piles" in chat.ask("Did H-Villas have piles?", s)[0]


def test_conflicting_project_numbers_are_flagged(chat):
    text, _ = chat.ask("project number of citizen school", ConversationState())
    assert "disagree" in text and "P24071" in text and "P24084" in text


def test_people_are_document_roles(chat):
    text, _ = chat.ask("Who prepared the Gurugram report?", ConversationState())
    assert "Mohammad Arastu (Prepared by)" in text and "document roles" in text


def test_across_projects_states_the_denominator(chat):
    text, _ = chat.ask("concrete grades in our projects", ConversationState())
    assert "5 project(s)" in text and "of 5" in text


def test_follow_up_hint_does_not_repeat_the_filter(chat):
    st = ConversationState()
    chat.ask("Show me school projects in Dubai", st)
    text, _ = chat.ask("Which of those had piles?", st)
    assert "Follow up" in text and "had piles" not in text.split("Follow up")[1]


def test_pile_details_say_what_is_not_extracted(chat):
    text, _ = chat.ask("Give me the pile details of DMC", ConversationState())
    assert "does not read pile type" in text
