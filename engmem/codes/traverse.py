"""Follow clause links until the evidence is closed, or say why it is not.

Starting from entry clauses, collect:
- sub-clauses and tables of an entry section (``contains``),
- clauses it uses (``refers_to``), exceptions in either direction
  (``exception_in`` out, ``exception_to`` in), and conditions (``applies_under``),
- the parent chain of every collected clause, as scope,
- the commentary for each clause, attached but not traversed.

A reference to a whole section ("where Tth is given in 22.7") is narrowed:
only sub-clauses that use a symbol named in the citing sentence are followed;
if none match, the section's headings are listed but not followed. Either way
a ``SectionNote`` records it, because the rest of the section was not read.

The result is only ``complete`` when every reference was resolved, no
section was narrowed and no limit stopped the walk. Cycles are detected and
never re-expanded.
"""

from __future__ import annotations

import re
from collections import deque
from dataclasses import dataclass, field

from engmem.store.db import ClauseRow, CodeStore, SpanRow

FOLLOW_OUT = ("refers_to", "exception_in", "applies_under")
FOLLOW_IN = ("exception_to",)

# Engineering symbols in running text: Tth, Vc, Av,min, fc′, ϕ, λ...
SYMBOL = re.compile(
    r"(?<![\w,])(?:[A-Z][a-z]{1,3}(?:,[a-z]{2,4})?|[a-z]{1,2}′|[ϕφλβγρε][a-z]{0,3})(?![\w′])"
)
DEFINED_IN = re.compile(
    rf"({SYMBOL.pattern})\s+(?:is|are|shall be)\s+(?:given|defined|calculated|determined|obtained)"
    r"\s+(?:in|by|from)\s+(?:accordance with\s+)?(?:Chapter\s+)?$"
)
NOT_SYMBOLS = {
    "If",
    "The",
    "It",
    "In",
    "For",
    "Where",
    "When",
    "This",
    "That",
    "An",
    "At",
    "Be",
    "Each",
    "Use",
    "See",
    "As",
    "Is",
    "Or",
    "And",
    "Not",
    "All",
}


@dataclass
class ChainNode:
    clause: ClauseRow
    depth: int  # reference hops from an entry clause
    via: str  # 'entry', 'contains', or an edge type
    via_from: str | None  # clause the link was found on
    spans: list[SpanRow]
    commentary: ClauseRow | None = None


@dataclass
class Unresolved:
    from_id: str
    ref: str
    edge_type: str
    reason: str
    evidence: str | None


@dataclass
class SectionNote:
    section_id: str
    from_id: str
    symbols: list[str]
    followed: list[str]  # sub-clauses followed because they use the symbols
    not_followed: int  # sub-clauses of the section that were not read


@dataclass
class ChainResult:
    doc_id: str
    entry_ids: list[str]
    nodes: list[ChainNode] = field(default_factory=list)
    scope: list[ClauseRow] = field(default_factory=list)  # parents of the entry clauses
    ref_scope: list[ClauseRow] = field(
        default_factory=list
    )  # parents of referenced clauses
    unresolved: list[Unresolved] = field(default_factory=list)
    # Clauses whose links were not followed because a limit was reached.
    truncated: list[str] = field(default_factory=list)
    cycles_skipped: int = 0
    missing_entries: list[str] = field(default_factory=list)
    section_notes: list[SectionNote] = field(default_factory=list)

    @property
    def complete(self) -> bool:
        return not (
            self.unresolved
            or self.truncated
            or self.missing_entries
            or self.section_notes
        )

    @property
    def status(self) -> str:
        return "complete" if self.complete else "incomplete"


def traverse(
    store: CodeStore,
    doc_id: str,
    entry_ids: list[str],
    *,
    max_depth: int = 3,
    max_nodes: int = 60,
) -> ChainResult:
    result = ChainResult(doc_id, list(entry_ids))
    visited: set[str] = set()
    queue: deque[tuple[str, int, str, str | None, str | None]] = deque(
        (cid, 0, "entry", None, None) for cid in entry_ids
    )

    while queue:
        cid, depth, via, via_from, evidence = queue.popleft()
        if cid in visited:
            result.cycles_skipped += 1
            continue
        clause = store.clause(doc_id, cid)
        if clause is None:
            if via == "entry":
                result.missing_entries.append(cid)
            continue
        if len(result.nodes) >= max_nodes:
            result.truncated.append(cid)
            continue
        visited.add(cid)
        result.nodes.append(
            ChainNode(
                clause,
                depth,
                via,
                via_from,
                store.spans(doc_id, cid),
                store.clause(doc_id, f"R{cid}") if clause.kind != "table" else None,
            )
        )

        children = store.children(doc_id, cid)
        if children and via not in ("entry", "contains", "narrowed"):
            # Reached by a reference: narrow instead of reading the whole section.
            note = _narrow(store, doc_id, cid, via_from or "", evidence or "")
            if note.not_followed:
                result.section_notes.append(note)
            for target in note.followed:
                if target not in visited:
                    queue.append((target, depth, "narrowed", cid, None))
        else:
            # Sub-clauses and tables are part of the same provision: same depth.
            for child in children:
                if child.clause_id not in visited:
                    queue.append((child.clause_id, depth, "contains", cid, None))

        links = [e for e in store.outgoing(doc_id, cid) if e.edge_type in FOLLOW_OUT]
        links += [e for t in FOLLOW_IN for e in store.incoming(doc_id, cid, t)]
        for e in links:
            incoming = e.edge_type in FOLLOW_IN
            target = e.src_id if incoming else e.dst_id
            if target is None:
                result.unresolved.append(
                    Unresolved(
                        cid,
                        e.dst_ref,
                        e.edge_type,
                        e.reason or "unresolved",
                        e.evidence,
                    )
                )
                continue
            if target in visited:
                result.cycles_skipped += 1
                continue
            if depth + 1 > max_depth:
                if cid not in result.truncated:
                    result.truncated.append(cid)
                continue
            queue.append((target, depth + 1, e.edge_type, cid, e.evidence))

    collected = {n.clause.clause_id for n in result.nodes}
    entry_nodes = [n.clause for n in result.nodes if n.depth == 0]
    result.scope = _scope(store, doc_id, entry_nodes, collected)
    shown = collected | {c.clause_id for c in result.scope}
    result.ref_scope = _scope(
        store, doc_id, [n.clause for n in result.nodes if n.depth > 0], shown
    )
    return result


def _descendants(store: CodeStore, doc_id: str, cid: str) -> list[ClauseRow]:
    out: list[ClauseRow] = []
    stack = list(reversed(store.children(doc_id, cid)))
    while stack:
        node = stack.pop()
        out.append(node)
        stack.extend(reversed(store.children(doc_id, node.clause_id)))
    return out


def symbols_in(text: str) -> list[str]:
    return [s for s in dict.fromkeys(SYMBOL.findall(text)) if s not in NOT_SYMBOLS]


def _narrow(
    store: CodeStore, doc_id: str, section_id: str, from_id: str, evidence: str
) -> SectionNote:
    # "Tth is given in 22.7" names exactly what is taken from the section;
    # otherwise use every symbol before the reference.
    cut = evidence.find(section_id)
    before = evidence[:cut] if cut > 0 else evidence
    named = DEFINED_IN.findall(before)
    symbols = [s for s in named if s not in NOT_SYMBOLS] or symbols_in(before)
    descendants = [
        d for d in _descendants(store, doc_id, section_id) if d.kind != "commentary"
    ]
    followed: list[str] = []
    if symbols:
        patterns = [re.compile(rf"(?<![\w,]){re.escape(s)}(?![\w′])") for s in symbols]
        followed = [
            d.clause_id
            for d in descendants
            if d.kind in ("clause", "table") and any(p.search(d.text) for p in patterns)
        ]
    return SectionNote(
        section_id, from_id, symbols, followed, len(descendants) - len(followed)
    )


def _scope(
    store: CodeStore, doc_id: str, clauses: list[ClauseRow], exclude: set[str]
) -> list[ClauseRow]:
    """Ancestors of ``clauses`` that are not in ``exclude``."""
    collected = exclude
    seen: set[str] = set()
    scope: list[ClauseRow] = []
    for c in clauses:
        parent_id = c.parent_id
        while parent_id and parent_id not in seen and parent_id not in collected:
            seen.add(parent_id)
            parent = store.clause(doc_id, parent_id)
            if parent is None:
                break
            scope.append(parent)
            parent_id = parent.parent_id
    return sorted(scope, key=lambda r: r.seq)
