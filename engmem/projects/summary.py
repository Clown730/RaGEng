"""Collapse raw facts into one answer per field: value, strength, evidence,
and conflicts. No AI."""

from __future__ import annotations

from dataclasses import dataclass, field

from engmem.projects.rules import STRENGTH_ORDER, Fact

# Fields where two different confirmed values mean the documents disagree.
SINGLE_VALUED = {"location", "project_number"}

FIELD_LABELS = {
    "location": "Location",
    "building_type": "Building type",
    "foundation": "Foundation",
    "storeys": "Storeys",
    "concrete_grades": "Concrete grades",
    "codes_cited": "Codes cited",
    "project_number": "Project number",
    "document_people": "People named in documents",
}


@dataclass
class ValueSummary:
    value: str
    strength: str  # best positive strength; 'rejected' only if never stated positively
    evidence: list[Fact] = field(default_factory=list)
    also_rejected: Fact | None = None


@dataclass
class FieldSummary:
    field: str
    values: list[ValueSummary]
    conflict: bool = False

    @property
    def known(self) -> bool:
        return any(v.strength != "rejected" for v in self.values)

    def strength_of(self, value: str) -> str | None:
        for v in self.values:
            if v.value == value:
                return v.strength
        return None


def summarize(field_name: str, facts: list[Fact]) -> FieldSummary:
    by_value: dict[str, ValueSummary] = {}
    for f in facts:
        vs = by_value.setdefault(f.value, ValueSummary(f.value, f.strength))
        if f.strength == "rejected":
            vs.also_rejected = vs.also_rejected or f
            continue
        if (
            vs.strength == "rejected"
            or STRENGTH_ORDER[f.strength] > STRENGTH_ORDER[vs.strength]
        ):
            vs.strength = f.strength
        vs.evidence.append(f)
    for vs in by_value.values():
        # Strongest evidence first.
        vs.evidence.sort(key=lambda f: -STRENGTH_ORDER[f.strength])
    values = sorted(
        by_value.values(),
        key=lambda v: (-STRENGTH_ORDER[v.strength], -len(v.evidence), v.value),
    )
    if field_name == "location":
        values = _drop_contained(values)
    if field_name == "codes_cited":
        values = _fold_editions(values)
    confirmed = {v.value for v in values if v.strength == "confirmed"}
    conflict = field_name in SINGLE_VALUED and len(confirmed) > 1
    return FieldSummary(field_name, values, conflict)


def _fold_editions(values: list[ValueSummary]) -> list[ValueSummary]:
    """'IS 456' cited without an edition belongs to 'IS 456-2000' when that is
    the only edition cited; with several editions it stays separate."""
    by_name = {v.value: v for v in values}
    out = []
    for v in values:
        editions = [n for n in by_name if n.startswith(v.value + "-")]
        if len(editions) == 1:
            by_name[editions[0]].evidence.extend(v.evidence)
            continue
        out.append(v)
    return out


def _drop_contained(values: list[ValueSummary]) -> list[ValueSummary]:
    """'UAE' (indicated) adds nothing next to 'Dubai, UAE' (confirmed)."""
    names = [v.value for v in values]
    return [
        v
        for v in values
        if not any(v.value != n and n.endswith(", " + v.value) for n in names)
    ]


def project_summary(facts: list[Fact]) -> dict[str, FieldSummary]:
    fields: dict[str, list[Fact]] = {}
    for f in facts:
        fields.setdefault(f.field, []).append(f)
    return {name: summarize(name, fs) for name, fs in fields.items()}
