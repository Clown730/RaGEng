"""Turn a question into an intent with filters, using rules and the saved
conversation state. No AI. When nothing matches, the intent is 'unknown'
(that is where an optional small model would come in later)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from engmem.projects.rules import CITIES
from engmem.query.open_terms import extra_terms
from engmem.projects.store import ProjectRow
from engmem.query.state import ConversationState

FIELD_WORDS = [
    (
        "document_people",
        r"\b(who|people|person|prepared|checked|approved|engineers?|worked|team)\b",
    ),
    ("codes_cited", r"\b(codes?|standards?)\b"),
    (
        "concrete_grades",
        r"\b(concrete grades?|grades? of concrete|concrete strength|grades?|mpa)\b",
    ),
    ("foundation", r"\b(foundations?|piles?|piled|pile[- ]raft|raft|footings?)\b"),
    ("storeys", r"\b(storeys?|stories|floors|height|how tall)\b"),
    ("location", r"\b(where|location|located|city|country)\b"),
    ("project_number", r"\bproject (?:number|no)\b"),
    ("building_type", r"\b(building type|type of building|what kind)\b"),
]
BUILDING_WORDS = {
    "school": r"\bschools?\b",
    "residential": r"\bresidential\b",
    "villa": r"\bvillas?\b",
    "tower": r"\btowers?\b|\bhigh[- ]rise\b",
    "hotel": r"\bhotels?\b",
    "hospital": r"\bhospitals?\b",
    "office": r"\boffices?\b",
    "retail": r"\b(?:mall|retail)\b",
}
FOUNDATION_WORDS = {
    "piles": r"\bpil(?:e|es|ed)\b",
    "raft": r"\braft\b",
    "isolated footings": r"\bisolated\b",
}
COUNTRIES = {
    "uae": "UAE",
    "india": "India",
    "saudi": "Saudi Arabia",
    "qatar": "Qatar",
    "oman": "Oman",
}
ORDINALS = {
    "first": 1,
    "second": 2,
    "third": 3,
    "fourth": 4,
    "fifth": 5,
    "1st": 1,
    "2nd": 2,
    "3rd": 3,
    "4th": 4,
    "5th": 5,
}
CODE_FAMILIES = r"(?<![A-Za-z])(ACI|IS\s?\d{3,5}|IS code|Indian Standard|Eurocode|EN\s?199\d|BS\s?\d{3,5}|ASCE)(?![A-Za-z])"
CODE_TOPICS = (
    r"\b(clause|minimum|maximum|min\.?|max\.?|development length|lap splice|splice|cover|spacing|"
    r"reinforcement|shear|flexur\w*|torsion|deflection|crack\w*|anchorage|hook|stirrups?|ties|"
    r"columns?|beams?|slabs?|walls?|footings?|piles?|foundations?|sizing|dimensions?|detailing)\b"
)
PRONOUN = (
    r"\b(it|its|that project|this project|the project|same project|that one|this one)\b"
)
THOSE = r"\b(those|these|them|of those|among them|the above)\b"
YES_NO = r"^\s*(did|does|do|is|was|has|have|had|were|are)\b"


@dataclass
class Intent:
    kind: str  # list_all | filter | fact | card | across | practice | code | drawing | open | unknown
    projects: list[str] = field(default_factory=list)
    filters: dict[str, str] = field(default_factory=dict)
    field: str | None = None
    value_query: str | None = None  # "did X have piles" -> 'piles'
    only_value: str | None = None  # "pile details of X" -> show piles only
    on_previous: bool = False  # filter the previous result list ("which of those")
    code_family: str | None = None
    reason: str = ""


def _ordinal(q: str) -> int | None:
    m = re.search(
        r"\b(?:school|project|tower|villa|building|number|no\.?|#)\s*(\d{1,2})\b", q
    )
    if m:
        return int(m.group(1))
    m = re.search(r"\bthe (first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\b", q)
    if m:
        return ORDINALS[m.group(1)]
    if re.search(r"\bthe last (?:one|project)\b", q):
        return -1
    return None


def _named_projects(q: str, projects: list[ProjectRow]) -> tuple[list[str], str]:
    """Projects named in the question, and the question with those names
    blanked out (so "H-Villas" does not also read as the filter "villas")."""
    found: list[tuple[int, str]] = []
    rest = q
    for p in projects:
        for alias in sorted(p.aliases, key=len, reverse=True):
            m = re.search(rf"(?<![\w-]){re.escape(alias)}(?![\w-])", q)
            if m:
                found.append((m.start(), p.project_id))
                rest = rest.replace(alias, " ")
                break
    return [pid for _, pid in sorted(found)], rest


def _filters(q: str) -> dict[str, str]:
    f: dict[str, str] = {}
    for value, pattern in BUILDING_WORDS.items():
        if re.search(pattern, q):
            f["building_type"] = value
            break
    for city in CITIES:
        if re.search(rf"\b{re.escape(city.lower())}\b", q):
            f["location"] = city
            break
    else:
        for word, country in COUNTRIES.items():
            if re.search(rf"\b{word}\b", q):
                f["location"] = country
                break
    for value, pattern in FOUNDATION_WORDS.items():
        if re.search(pattern, q):
            f["foundation"] = value
            break
    return f


def _extras(q_rest: str, q: str) -> list[str]:
    patterns = [p for _, p in FIELD_WORDS] + list(BUILDING_WORDS.values())
    patterns += list(FOUNDATION_WORDS.values())
    known = {w for c in CITIES for w in c.lower().split()}
    known |= set(COUNTRIES) | {c.lower() for c in COUNTRIES.values()} | set(ORDINALS)
    return extra_terms(q_rest, patterns, known, _ordinal(q))


def route(
    question: str, projects: list[ProjectRow], state: ConversationState
) -> Intent:
    q = question.lower().strip()
    named, q_rest = _named_projects(q, projects)
    plural = bool(
        re.search(
            r"\bprojects\b|\bschools\b|\bvillas\b|\btowers\b|\bwhich of\b|\bany\b|\bhow many\b",
            q_rest,
        )
    )
    field_name = next(
        (name for name, pattern in FIELD_WORDS if re.search(pattern, q)), None
    )
    code_family = re.search(CODE_FAMILIES, question, re.I)

    if state.last_code_entry and re.search(
        r"\b(show|read|give)\b.*\b(all|every|rest)\b.*\bclauses?\b|\bshow all\b", q
    ):
        return Intent("code_more", reason="expand the last code answer")

    if re.search(r"\b(drawings?|sheet|dwg)\b", q):
        target = named or _resolve_reference(q, state)
        return Intent("drawing", projects=target, reason="drawing request")

    # Code questions: a code is named, or a requirement topic without any project.
    if code_family or (
        re.search(CODE_TOPICS, q)
        and not named
        and not plural
        and not re.search(PRONOUN, q)
        and _ordinal(q) is None
        and not re.search(THOSE, q)
    ):
        if not re.search(r"\bour\b|\bprojects?\b|\bwe (?:used|use|adopted)\b", q):
            return Intent(
                "code",
                code_family=code_family.group(1) if code_family else None,
                reason="code topic",
            )

    if (
        re.search(
            r"\bour projects\b|\ball (?:the )?projects\b|\bmost projects\b|\bwe (?:usually|typically|normally)\b",
            q,
        )
        and field_name
        and not _filters(q).get("building_type")
    ):
        return Intent("across", field=field_name, reason="field across all projects")

    if field_name is None and re.search(
        r"\bour (?:projects|practice)\b|\bwe (?:used|use|adopted|provided?)\b|\bwhat did (?:our|we)\b|\bmost (?:of our )?projects\b",
        q,
    ):
        return Intent("practice", reason="company practice for the last code topic")

    filters = _filters(q_rest)
    if named and not plural:
        filters.pop(
            "location", None
        )  # "the Gurugram project" names a project, not a filter
        if _extras(q_rest, q):
            return Intent("open", projects=named, reason="asks beyond the register")
        return _fact_intent(q, named, field_name, filters)

    on_previous = bool(re.search(THOSE, q))
    # A city or country alone is not a project question ("weather in Dubai"):
    # it needs a project word, or a building type / foundation to go with it.
    only_place = set(filters) == {"location"} and not (plural or on_previous)
    if (
        filters
        and not only_place
        and (plural or on_previous or re.search(r"\b(show|list|find|which|what)\b", q))
    ):
        if _extras(q_rest, q):
            return Intent("open", reason="filter plus a detail the register lacks")
        return Intent(
            "filter", filters=filters, on_previous=on_previous, reason="filter"
        )

    if re.search(
        r"\b(list|show|all|what|which)\b.*\bprojects?\b|\bprojects?\b.*\b(list|have|done)\b",
        q,
    ):
        if _extras(q_rest, q):
            return Intent("open", reason="project question with a detail")
        return Intent("list_all", reason="list projects")

    target = _resolve_reference(q, state)
    if target:
        if target[0] != "?ordinal" and _extras(q_rest, q):
            return Intent("open", projects=target, reason="asks beyond the register")
        return _fact_intent(q, target, field_name, filters)

    return Intent("unknown", reason="no rule matched")


def _resolve_reference(q: str, state: ConversationState) -> list[str]:
    n = _ordinal(q)
    if n is not None:
        for results in (state.results, state.previous_results):
            if results and (n == -1 or 1 <= n <= len(results)):
                return [results[n - 1] if n != -1 else results[-1]]
        return ["?ordinal"]
    if re.search(PRONOUN, q) or re.search(r"^\s*(and|what about|how about)\b", q):
        if state.selected_project:
            return [state.selected_project]
    return []


def _fact_intent(
    q: str, projects: list[str], field_name: str | None, filters: dict[str, str]
) -> Intent:
    value_query = None
    if re.search(YES_NO, q):
        if "foundation" in filters:
            field_name, value_query = "foundation", filters["foundation"]
        elif "building_type" in filters:
            field_name, value_query = "building_type", filters["building_type"]
    if field_name is None and re.search(r"\bdetails?\b", q) and "foundation" in filters:
        field_name = "foundation"
    only_value = None
    if field_name == "foundation" and value_query is None:
        only_value = filters.get("foundation")
    kind = "fact" if field_name else "card"
    return Intent(
        kind,
        projects=projects,
        field=field_name,
        value_query=value_query,
        only_value=only_value,
        reason="project question",
    )
