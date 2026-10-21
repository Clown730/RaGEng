"""Template answers for project questions. No AI.

Wording follows the strength of the evidence; a missing fact is reported as
unknown, never as "no"."""

from __future__ import annotations

from pathlib import Path

from engmem.projects.rules import Fact
from engmem.projects.store import ProjectRow, ProjectStore
from engmem.projects.summary import FIELD_LABELS, FieldSummary, project_summary

STRENGTH_WORDS = {
    "confirmed": "confirmed",
    "indicated": "indicated (implied by the design criteria, not stated as a decision)",
    "mentioned": "only mentioned (table or generic text) - not established",
    "rejected": "ruled out",
}
YES_NO_WORDS = {
    "confirmed": "Yes - confirmed",
    "indicated": "Probably - indicated, not stated as a decision",
    "mentioned": "Not established - only mentioned",
    "rejected": "No - ruled out in the report",
}


def cite(f: Fact) -> str:
    return f"{Path(f.path).name}, {f.loc}"


def evidence_line(f: Fact, width: int = 200) -> str:
    quote = f.quote if len(f.quote) <= width else f.quote[: width - 1] + "…"
    return f'      "{quote}"  ({cite(f)})'


def one_line(store: ProjectStore, p: ProjectRow) -> str:
    s = project_summary(store.facts(p.project_id))
    parts = [p.name]
    for field in ("building_type", "location", "foundation"):
        fs = s.get(field)
        if fs and fs.known:
            vals = [v for v in fs.values if v.strength in ("confirmed", "indicated")][
                :3
            ]
            if vals:
                parts.append(
                    ", ".join(
                        f"{v.value}" + ("" if v.strength == "confirmed" else "?")
                        for v in vals
                    )
                )
                continue
        parts.append(f"{FIELD_LABELS[field].lower()} unknown")
    return " · ".join(parts)


def sentence_case(text: str) -> str:
    return text[:1].upper() + text[1:]


def unknown_text(store: ProjectStore, p: ProjectRow, field: str) -> str:
    n = len(store.docs(p.project_id))
    return (
        f"{p.name} · {FIELD_LABELS.get(field, field)}: unknown. None of its {n} document(s) states it. "
        "This does not mean it was absent."
    )


def field_answer(
    store: ProjectStore,
    p: ProjectRow,
    field: str,
    *,
    max_evidence: int = 2,
    only: str | None = None,
) -> str:
    fs = project_summary(store.facts(p.project_id)).get(field)
    if only and (fs is None or fs.strength_of(only) is None):
        return yes_no_answer(store, p, field, only)
    if fs is None or not fs.values:
        return unknown_text(store, p, field)
    if field == "codes_cited":
        return _codes_answer(p, fs)
    lines = [f"{p.name} · {FIELD_LABELS.get(field, field)}"]
    if fs.conflict:
        lines.append("  ! The documents disagree on this; check before relying on it.")
    for v in fs.values:
        if only and v.value != only:
            continue
        lines.append(f"  - {v.value}: {STRENGTH_WORDS[v.strength]}")
        for f in v.evidence[:max_evidence]:
            lines.append(evidence_line(f))
        if v.also_rejected is not None and v.strength != "rejected":
            lines.append("    also ruled out in another context:")
            lines.append(evidence_line(v.also_rejected))
        if v.strength == "rejected" and v.also_rejected is not None:
            lines.append(evidence_line(v.also_rejected))
    if field == "foundation" and max_evidence > 2:
        lines.append(
            "  Note: these are the passages that matched. The extractor does not read pile type, "
            "size or capacity; open the cited pages for those."
        )
    if field == "document_people":
        lines.append(
            "  Note: these are document roles (prepared / checked / approved). They do not list "
            "everyone who worked on the project."
        )
    return "\n".join(lines)


def _codes_answer(p: ProjectRow, fs: FieldSummary) -> str:
    """One line per code with the pages it is cited on; codes cited most
    often first. A citation is not proof the code governed every element."""
    rows = sorted(fs.values, key=lambda v: (-len(v.evidence), v.value))
    lines = [f"{p.name} · Codes cited ({len(rows)}), most cited first:"]
    for v in rows:
        locs = sorted({f.loc for f in v.evidence}, key=lambda s: (len(s), s))
        lines.append(
            f"  - {v.value}: {', '.join(locs[:6])}{' …' if len(locs) > 6 else ''}"
        )
    lines.append(
        "  Cited in the report's text or code list; ask '<code> in <project>' style questions "
        "against the code library for the requirement itself."
    )
    return "\n".join(lines)


def yes_no_answer(store: ProjectStore, p: ProjectRow, field: str, value: str) -> str:
    fs: FieldSummary | None = project_summary(store.facts(p.project_id)).get(field)
    strength = fs.strength_of(value) if fs else None
    if strength is None:
        n = len(store.docs(p.project_id))
        return (
            f"{p.name}: unknown whether it had {value}. None of its {n} document(s) mentions {value}. "
            "That does not mean it had none."
        )
    vs = next(v for v in fs.values if v.value == value)
    lines = [f"{p.name} · {value}: {YES_NO_WORDS[strength]}"]
    shown = vs.evidence[:2] or ([vs.also_rejected] if vs.also_rejected else [])
    lines.extend(evidence_line(f) for f in shown)
    if vs.also_rejected is not None and strength != "rejected":
        lines.append("    also ruled out in another context:")
        lines.append(evidence_line(vs.also_rejected))
    return "\n".join(lines)


def card(store: ProjectStore, p: ProjectRow) -> str:
    s = project_summary(store.facts(p.project_id))
    docs = store.docs(p.project_id)
    lines = [
        f"{p.name}  ({len(docs)} document(s): {', '.join(Path(d['path']).name for d in docs)})"
    ]
    for field in FIELD_LABELS:
        fs = s.get(field)
        if fs is None or not fs.known:
            lines.append(f"  {FIELD_LABELS[field]}: unknown")
            continue
        vals = [v for v in fs.values if v.strength != "rejected"]
        shown = ", ".join(
            v.value + ("" if v.strength == "confirmed" else f" ({v.strength})")
            for v in vals[:8]
        )
        more = f" +{len(vals) - 8} more" if len(vals) > 8 else ""
        flag = "  ! documents disagree" if fs.conflict else ""
        lines.append(f"  {FIELD_LABELS[field]}: {shown}{more}{flag}")
    lines.append(
        "  Ask about one field for the evidence, e.g. 'foundation of " + p.name + "'."
    )
    return "\n".join(lines)


def matches(store: ProjectStore, p: ProjectRow, filters: dict[str, str]) -> str | None:
    """Weakest strength across the filters, or None if any filter is unmet."""
    s = project_summary(store.facts(p.project_id))
    worst = "confirmed"
    order = ["mentioned", "indicated", "confirmed"]
    for field, wanted in filters.items():
        fs = s.get(field)
        if fs is None:
            return None
        if field == "location":
            hit = [
                v
                for v in fs.values
                if wanted.lower() in v.value.lower() and v.strength != "rejected"
            ]
        else:
            hit = [
                v for v in fs.values if v.value == wanted and v.strength != "rejected"
            ]
        if not hit:
            return None
        best = max((v.strength for v in hit), key=order.index)
        worst = min(worst, best, key=order.index)
    return worst


def describe_filters(filters: dict[str, str]) -> str:
    parts = []
    if "building_type" in filters:
        parts.append(f"{filters['building_type']} projects")
    else:
        parts.append("projects")
    if "location" in filters:
        parts.append(f"in {filters['location']}")
    if "foundation" in filters:
        parts.append(f"with {filters['foundation']}")
    return " ".join(parts)
