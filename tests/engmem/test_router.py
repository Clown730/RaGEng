"""Routing questions to intents, with conversation state."""

import pytest

from engmem.projects.store import ProjectRow
from engmem.query.router import route
from engmem.query.state import ConversationState

pytestmark = pytest.mark.offline

PROJECTS = [
    ProjectRow(
        "citizen-school",
        "Citizen School",
        ["citizen", "citizen school", "citizenschool"],
    ),
    ProjectRow("gurugram", "Gurugram", ["gurugram"]),
    ProjectRow("h-villas", "H-VILLAS", ["h villas", "h-villas", "hvillas"]),
]


def r(q, state=None):
    return route(q, PROJECTS, state or ConversationState())


def test_filter_question():
    i = r("Show me school projects we have done in Dubai")
    assert i.kind == "filter" and i.filters == {
        "building_type": "school",
        "location": "Dubai",
    }


def test_which_of_those_filters_previous_results():
    i = r("Which of those had piles?")
    assert i.kind == "filter" and i.on_previous and i.filters == {"foundation": "piles"}


def test_ordinal_resolves_against_last_results():
    state = ConversationState(results=["gurugram", "citizen-school"])
    i = r("Give me the pile details from School 2", state)
    assert (
        i.kind == "fact"
        and i.projects == ["citizen-school"]
        and i.field == "foundation"
    )
    assert r("Did School 3 have piles?", state).projects == ["?ordinal"]


def test_project_name_is_not_a_location_filter():
    i = r("Which codes are used in the Gurugram project?")
    assert i.kind == "fact" and i.projects == ["gurugram"] and i.field == "codes_cited"


def test_name_containing_a_filter_word():
    i = r("Did H-Villas have piles?")
    assert i.kind == "fact" and i.projects == ["h-villas"] and i.value_query == "piles"


def test_pronoun_uses_selected_project():
    i = r("Who worked on that project?", ConversationState(selected_project="gurugram"))
    assert (
        i.kind == "fact" and i.projects == ["gurugram"] and i.field == "document_people"
    )


def test_code_questions():
    assert r("What is the minimum beam reinforcement for shear?").kind == "code"
    i = r("minimum reinforcement as per IS 456")
    assert i.kind == "code" and i.code_family == "IS 456"


def test_practice_and_across():
    assert r("What did our projects use?").kind == "practice"
    i = r("concrete grades in our projects")
    assert i.kind == "across" and i.field == "concrete_grades"


def test_drawing_and_list():
    assert r("Find the drawing and show its location").kind == "drawing"
    assert r("list all projects").kind == "list_all"
    assert r("tell me a joke").kind == "unknown"


def test_named_foundation_type_narrows_the_answer():
    i = r("Give me the pile details from Gurugram")
    assert i.kind == "fact" and i.field == "foundation"
    assert i.only_value == "piles" and i.value_query is None
    assert r("foundation details of Gurugram").only_value is None


def test_place_name_alone_is_not_a_project_filter():
    assert r("What is the weather in Dubai today?").kind == "unknown"
    assert r("what is in dubai").kind == "unknown"
    assert r("which projects are in Dubai").kind == "filter"
    assert r("which schools are in Dubai").kind == "filter"
    assert r("any piles in Dubai").kind == "filter"


def test_topic_words_do_not_steal_project_questions():
    assert r("details on pile foundation as per ACi").kind == "code"
    assert r("rules for column sizing as perACI").kind == "code"
    assert r("pile details of the second one").kind != "code"
    assert r("which of those have piles").kind != "code"
