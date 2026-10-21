"""Rule-based project facts. No AI.

Every fact keeps the sentence it came from and a strength:

- confirmed  the report states it as a decision or description
             ("the proposed foundation system for this project is piled foundations")
- indicated  the report's criteria imply it ("settlements of the piled footings
             will be limited to 10mm"), or it follows from the codes used
- mentioned  it only appears in a table, heading or generic text
             (a cover table row "Bored cast in-situ piles | 75")
- rejected   the report rules it out ("raft foundations ... is not recommended")

A field with no fact is unknown. Absence of a mention is never "no".
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from engmem.projects.reader import Unit, sentences

STRENGTH_ORDER = {"confirmed": 3, "indicated": 2, "mentioned": 1, "rejected": 0}


@dataclass(frozen=True)
class Fact:
    field: str
    value: str
    strength: str
    path: str
    loc: str
    quote: str
    rule: str


def _fact(field, value, strength, unit: Unit, quote: str, rule: str) -> Fact:
    return Fact(field, value, strength, unit.path, unit.loc, quote[:300], rule)


# ---------------------------------------------------------------- location

CITIES = {
    "Dubai": "UAE",
    "Abu Dhabi": "UAE",
    "Sharjah": "UAE",
    "Ajman": "UAE",
    "Ras Al Khaimah": "UAE",
    "Fujairah": "UAE",
    "Al Ain": "UAE",
    "Gurugram": "India",
    "Gurgaon": "India",
    "Delhi": "India",
    "New Delhi": "India",
    "Noida": "India",
    "Mumbai": "India",
    "Pune": "India",
    "Bengaluru": "India",
    "Hyderabad": "India",
    "Chennai": "India",
    "Ahmedabad": "India",
    "Riyadh": "Saudi Arabia",
    "Jeddah": "Saudi Arabia",
    "Doha": "Qatar",
    "Muscat": "Oman",
    "Manama": "Bahrain",
    "Kuwait City": "Kuwait",
}
_CITY_RE = re.compile(
    r"\b(" + "|".join(sorted(map(re.escape, CITIES), key=len, reverse=True)) + r")\b"
)
_LOCATED = re.compile(
    r"\b(located (?:in|at|on)|situated (?:in|at)|(?:project|development|site) (?:at|in))\b",
    re.I,
)


def location_facts(unit: Unit) -> list[Fact]:
    out = []
    for s in sentences(unit):
        m = _LOCATED.search(s)
        if not m:
            continue
        # Only places after "located in ..." describe the project site; the
        # consultant's office address ("Dubai, U.A.E." in every header) does not.
        after = s[m.end() :]
        city = _CITY_RE.search(after)
        if city:
            value = f"{city.group(1)}, {CITIES[city.group(1)]}"
            out.append(
                _fact("location", value, "confirmed", unit, s, "located-in sentence")
            )
    return out


# ----------------------------------------------------------- building type

BUILDING_TYPES = {
    "school": r"\bschools?\b|\beducational facilit",
    "residential": r"\bresidential (?:project|development|tower|building|villas?|complex)|\bapartments?\b",
    "villa": r"\bvillas?\b",
    "tower": r"\btowers?\b",
    "office": r"\boffice (?:building|tower|development)\b",
    "hotel": r"\bhotels?\b",
    "hospital": r"\bhospitals?\b",
    "retail": r"\b(?:mall|retail)\b",
    "mixed-use": r"\bmixed[- ]use\b",
    "industrial": r"\b(?:warehouse|industrial|factory)\b",
}
# Sentences about *this* project. "a retail building which typically ..." is
# generic and does not count.
_DESCRIBES = re.compile(
    r"\b(project|development|proposed|facility|comprises|consists)\b", re.I
)
_GENERIC = re.compile(
    r"\b(?:a|any|typical(?:ly)?|such)\s+(?:\w+\s+)?(?:building|structure)s?\b", re.I
)


def building_type_facts(unit: Unit) -> list[Fact]:
    out = []
    first_page = unit.loc in ("p. 1", "para 1", "para 2", "para 3")
    for s in sentences(unit):
        for value, pattern in BUILDING_TYPES.items():
            if re.search(pattern, s, re.I):
                if (
                    unit.kind != "table_row"
                    and _DESCRIBES.search(s)
                    and not _GENERIC.search(s)
                    and len(s) > 30
                ):
                    out.append(
                        _fact(
                            "building_type",
                            value,
                            "confirmed",
                            unit,
                            s,
                            "description sentence",
                        )
                    )
                elif first_page:
                    out.append(
                        _fact(
                            "building_type", value, "indicated", unit, s, "title page"
                        )
                    )
    return out


# -------------------------------------------------------------- foundation

FOUNDATION_TYPES = {
    "piles": r"\bpil(?:e|es|ed)\b|\bpile[- ]raft\b",
    "raft": r"\braft\b",
    "isolated footings": r"\bisolated(?:/combined)? (?:footings?|foundations?)\b",
    "strip footings": r"\bstrip (?:footings?|foundations?)\b",
}
_DECISION = re.compile(
    r"\b(foundation (?:system|solution|type)s?\b[^.]{0,80}\b(?:is|are|shall be|will be|adopted|proposed|recommended|anticipated)"
    r"|shall be adopted|is adopted|are adopted|is proposed|is anticipated|are recommended|is recommended"
    r"|supported (?:by|on) [^.]{0,40}piles|piles? (?:are|is) considered for the foundation)",
    re.I,
)
_NEGATED = re.compile(
    r"\bnot (?:recommended|suitable|adopted|be used|feasible)\b", re.I
)
_NOT_FOUNDATION = re.compile(r"\bsheet pil|\bpile tests?\b|\btest piles?\b", re.I)
# What analysis software can model says nothing about this project's foundation.
_SOFTWARE = re.compile(
    r"\b(?:modell?ing|software|SAFE|ETABS|PLAXIS|Finite Element)\b", re.I
)


def foundation_facts(unit: Unit) -> list[Fact]:
    out = []
    previous = ""
    for s in sentences(unit):
        # A decision word counts in the same sentence, or in a lead-in such as
        # "Two foundation systems shall be adopted:" right before it.
        lead_in = (
            previous
            if re.search(r"foundation", previous, re.I)
            and previous.rstrip().endswith(":")
            else ""
        )
        window = f"{lead_in} {s}"
        for value, pattern in FOUNDATION_TYPES.items():
            if not re.search(pattern, s, re.I) or (
                value == "piles"
                and _NOT_FOUNDATION.search(s)
                and not _DECISION.search(s)
            ):
                continue
            if _NEGATED.search(s):
                strength, rule = "rejected", "ruled out"
            elif _DECISION.search(window):
                strength, rule = "confirmed", "foundation decision"
            elif (
                unit.kind != "table_row"
                and len(s) > 40
                and not _SOFTWARE.search(s)
                and re.search(r"\b(will|shall|are|is)\b", s)
            ):
                strength, rule = "indicated", "design criteria"
            else:
                strength, rule = "mentioned", "table/heading mention"
            out.append(_fact("foundation", value, strength, unit, s, rule))
        previous = s
    return out


# ------------------------------------------------------------------ codes

_CODE_PATTERNS = [
    (r"\bACI\s*-?\s*(\d{3}(?:\.\d)?R?M?)(?:\s*[-–]\s*(\d{2,4}))?", "ACI {0}{1}"),
    (
        r"\bIS\s*[:\-]?\s*(\d{3,5})(?:\s*\(Part\s*\d+\))?(?:\s*[:\-–]\s*((?:19|20)\d{2}))?",
        "IS {0}{1}",
    ),
    (r"\bASCE(?:/SEI)?\s*-?\s*7\s*-?\s*(\d{2})\b", "ASCE 7-{0}"),
    (r"\bBS\s*EN\s*(\d{3,5}(?:-\d{1,2})*)", "BS EN {0}"),
    (r"\bBS\s+(\d{3,5})(?:\s*[:\-]\s*((?:19|20)\d{2}))?", "BS {0}{1}"),
    (r"\bEN\s*199(\d)(?:-\d-\d)?", "EN 199{0}"),
    (
        r"\b(?:DBC|Dubai Building Code)\s*[-–(]?\s*((?:20)?\d{2})?",
        "Dubai Building Code {0}",
    ),
    (r"\bAISC\s*(\d{3})(?:\s*-\s*(\d{4}|\d{2}))?", "AISC {0}{1}"),
    (r"\bNational Building Code of India\b", "National Building Code of India"),
    (r"\bIBC\s*((?:20)\d{2})?", "IBC {0}"),
]


def _code_name(template: str, groups: tuple) -> str:
    parts = [g or "" for g in groups]
    if template.endswith("{1}"):
        name = template.replace(
            "{1}", f"-{parts[1]}" if len(parts) > 1 and parts[1] else ""
        )
        return " ".join(name.format(*parts).split())
    year = parts[0] if parts else ""
    if "Dubai Building Code" in template and year and len(year) == 2:
        year = "20" + year
    return " ".join(template.format(year, *parts[1:]).split())


def code_facts(unit: Unit) -> list[Fact]:
    out = []
    for s in sentences(unit):
        for pattern, template in _CODE_PATTERNS:
            for m in re.finditer(pattern, s):
                name = _code_name(template, m.groups())
                out.append(
                    _fact("codes_cited", name, "confirmed", unit, s, "code citation")
                )
    return out


# -------------------------------------------------------- concrete grades

_GRADE_CONTEXT = re.compile(r"concrete|grade|f'c|f’c|fck|fcu|cube|cylinder", re.I)


def concrete_grade_facts(unit: Unit) -> list[Fact]:
    out = []
    # Table rows carry their header row as context ("Minimum Grade f'c/fcu").
    if not _GRADE_CONTEXT.search(unit.text + " " + unit.context):
        return out
    previous = ""
    for raw in unit.text.splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        # PDF grade tables put the element on the line before its grade.
        for m in re.finditer(r"\b(\d{2})\s*\((\d{2})\)", line):
            out.append(
                _fact(
                    "concrete_grades",
                    f"{m.group(1)}/{m.group(2)} MPa",
                    "confirmed",
                    unit,
                    f"{previous}: {line}" if previous else line,
                    "grade table (f'c/fcu)",
                )
            )
        for m in re.finditer(r"\bC\d{2}/\d{2}\b", line):
            out.append(
                _fact(
                    "concrete_grades",
                    m.group(0),
                    "confirmed",
                    unit,
                    line,
                    "grade table",
                )
            )
        # Indian grades: M20..M100 in steps of 5 (bolt sizes like M12 excluded).
        for m in re.finditer(r"\bM(100|[2-9][05])\b", line):
            out.append(
                _fact(
                    "concrete_grades",
                    m.group(0),
                    "confirmed",
                    unit,
                    line,
                    "grade table",
                )
            )
        if unit.kind == "table_row":
            for m in re.finditer(r"(?<![C\d])(\d{2})\s*/\s*(\d{2})\b", line):
                out.append(
                    _fact(
                        "concrete_grades",
                        f"{m.group(1)}/{m.group(2)} MPa",
                        "confirmed",
                        unit,
                        line,
                        "grade table row",
                    )
                )
        previous = line
    return out


# -------------------------------------------------------------- storeys

_STOREYS = re.compile(r"\b(?:\d?B\+)?(?:LG\+)?G\+\d{1,3}(?:\+Roof)?\b", re.I)


def storey_facts(unit: Unit) -> list[Fact]:
    out = []
    for s in sentences(unit):
        for m in _STOREYS.finditer(s):
            out.append(
                _fact(
                    "storeys",
                    m.group(0).upper().replace("ROOF", "Roof"),
                    "confirmed",
                    unit,
                    s,
                    "storey notation",
                )
            )
    return out


# ----------------------------------------------------- project number, people

_PROJECT_NO = re.compile(r"\bP\d{5}\b")
_ROLE_LINE = re.compile(r"^(Prepared|Checked|Approved|Designed|Reviewed) By$", re.I)
_PERSON = re.compile(r"^[A-Z][a-z]+(?: [A-Z][a-z]+){1,3}$")


def project_number_facts(unit: Unit) -> list[Fact]:
    return [
        _fact(
            "project_number",
            m.group(0),
            "confirmed",
            unit,
            line.strip(),
            "project number",
        )
        for line in unit.text.splitlines()
        for m in _PROJECT_NO.finditer(line)
    ]


def people_facts(unit: Unit) -> list[Fact]:
    """Names next to document roles (Prepared/Checked/Approved By). These are
    document roles; they do not say who else worked on the project."""
    out = []
    lines = [ln.strip() for ln in unit.text.splitlines() if ln.strip()]
    for i, line in enumerate(lines[:-1]):
        m = _ROLE_LINE.match(line)
        if m and _PERSON.match(lines[i + 1]) and not _ROLE_LINE.match(lines[i + 1]):
            role = f"{m.group(1).capitalize()} by"
            out.append(
                _fact(
                    "document_people",
                    f"{lines[i + 1]} ({role})",
                    "confirmed",
                    unit,
                    f"{line}: {lines[i + 1]}",
                    "document role",
                )
            )
    return out


def uae_facts(unit: Unit) -> list[Fact]:
    """Country only, and only when a sentence says "in the UAE". The Dubai
    Building Code alone does not place a project in Dubai."""
    return [
        _fact("location", "UAE", "indicated", unit, s, "'in the UAE' sentence")
        for s in sentences(unit)
        if re.search(r"\bin the U\.?A\.?E\b", s)
    ]


def name_facts(project: str, path: str) -> list[Fact]:
    """Building type suggested by the project's own name (Citizen School,
    H-Villas, DHC Iconic Tower)."""
    unit = Unit(path, "project name", project, "file")
    return [
        _fact("building_type", value, "indicated", unit, project, "project name")
        for value, pattern in BUILDING_TYPES.items()
        if value in ("school", "villa", "tower", "hotel", "hospital")
        and re.search(pattern, project, re.I)
    ]


def file_facts(path: str) -> list[Fact]:
    """Facts from the file name itself, e.g. the project number in P24065-...pdf."""
    unit = Unit(path, "file name", Path(path).name, "file")
    return [
        _fact(
            "project_number",
            m.group(0),
            "confirmed",
            unit,
            Path(path).name,
            "file name",
        )
        for m in _PROJECT_NO.finditer(Path(path).name)
    ]


EXTRACTORS = (
    location_facts,
    building_type_facts,
    foundation_facts,
    code_facts,
    concrete_grade_facts,
    storey_facts,
    project_number_facts,
    people_facts,
    uae_facts,
)


def extract_facts(units: list[Unit]) -> list[Fact]:
    facts: list[Fact] = []
    for unit in units:
        for extractor in EXTRACTORS:
            facts.extend(extractor(unit))
    return facts
