"""Turn a clause chain into a cited, template answer. No AI.

The answer is the original clause text in traversal order, each with its
page, why it was included, and a status block that states what is missing.
Equations come out of the PDF text layer garbled, so clauses containing one
are flagged for checking against the page crop.
"""

from __future__ import annotations

import re
from dataclasses import asdict

from engmem.codes.search import Candidate
from engmem.codes.traverse import ChainNode, ChainResult

EQUATION_HINT = re.compile(r"^\s*_{2,}\s*$|√", re.M)

STATUS_TEXT = {
    "complete": "COMPLETE",
    "explicit_complete": "COMPLETE FOR EXPLICIT REFERENCES (check related clauses)",
    "incomplete": "INCOMPLETE",
}
REASON_TEXT = {
    "page_not_loaded": "page not loaded",
    "not_found": "not found on loaded pages",
    "not_in_contents": "not a section of this code (number, or another standard)",
    "unknown_page": "page unknown (contents pages not loaded)",
}
VIA_TEXT = {
    "entry": "entry clause",
    "contains": "part of {src}",
    "narrowed": "part of {src} (uses the named symbol)",
    "refers_to": "referenced by {src}",
    "exception_in": "exception to {src}",
    "exception_to": "exception to {src}",
    "applies_under": "condition for {src}",
}


def has_equation(text: str) -> bool:
    return bool(EQUATION_HINT.search(text))


def why(node: ChainNode) -> str:
    if node.via == "exception_to":
        # Incoming edge: this clause declares itself an exception to via_from.
        return f"exception to {node.via_from}"
    return VIA_TEXT.get(node.via, node.via).format(src=node.via_from)


def pages(node: ChainNode) -> str:
    nums = sorted({s.printed_page for s in node.spans if s.printed_page is not None})
    if not nums:
        return "p. ?"
    return "p. " + ", ".join(str(n) for n in nums)


def _short(clause) -> str:
    title = clause.title or ""
    return (
        f"{clause.clause_id} {title[:48] + '…' if len(title) > 48 else title}".strip()
    )


def status_lines(chain: ChainResult, compact: bool = False) -> list[str]:
    lines: list[str] = []
    if chain.missing_entries:
        lines.append(
            f"Entry clause not in this edition: {', '.join(chain.missing_entries)}"
        )
    by_reason: dict[str, list[str]] = {}
    for u in chain.unresolved:
        by_reason.setdefault(u.reason, []).append(f"{u.from_id} -> {u.ref}")
    for reason, items in by_reason.items():
        lines.append(
            f"{len(items)} reference(s) {REASON_TEXT.get(reason, reason)}: {'; '.join(items)}"
        )
    notes = chain.section_notes
    if compact and len(notes) > 4:
        extra = len(notes) - 4
        notes = notes[:4]
    else:
        extra = 0
    for note in notes:
        sym = ", ".join(note.symbols) or (
            f"title words {', '.join(note.words)}"
            if note.words
            else "no symbol or matching title"
        )
        line = (
            f"Section {note.section_id} (cited by {note.from_id}): followed {len(note.followed)} "
            f"sub-clause(s) using {sym}; {note.not_followed} not read"
        )
        if note.candidates:
            line += f"; likely relevant (not read): {', '.join(note.candidates)}"
        lines.append(line)
    if extra:
        lines.append(f"...and {extra} more sections cited but not fully read.")
    if chain.truncated:
        if compact and len(chain.truncated) > 8:
            lines.append(
                f"Limit reached; links not followed from {len(chain.truncated)} clauses "
                f"(first 8: {', '.join(chain.truncated[:8])}). The question is broad: "
                "ask about one member or one clause to narrow it."
            )
        else:
            lines.append(
                f"Limit reached; links not followed from: {', '.join(chain.truncated)}"
            )
    if chain.symbol_hints:
        items = "; ".join(
            f"{h.clause_id} ({', '.join(h.shared)})" for h in chain.symbol_hints
        )
        lines.append(
            "Not linked by any reference, but the same section uses the same "
            f"symbols; check: {items}"
        )
    return lines


def format_answer(
    chain: ChainResult,
    *,
    code_label: str,
    question: str | None = None,
    candidates: list[Candidate] | None = None,
    include_commentary: bool = False,
    timings: str | None = None,
    show_all: bool = True,
) -> str:
    out: list[str] = []
    out.append(f"{code_label}" + (f'  ·  "{question}"' if question else ""))
    if candidates:
        first = candidates[0]
        out.append(f"Entry: {first.clause_id} {first.title or ''}".rstrip())
        if len(candidates) > 1:
            others = ", ".join(
                f"{c.clause_id} {c.title or ''}".strip() for c in candidates[1:]
            )
            out.append(f"Other matches (ask to switch): {others}")
    if chain.scope:
        out.append(
            "Scope: "
            + " > ".join(f"{c.clause_id} {c.title or ''}".strip() for c in chain.scope)
        )
    if chain.ref_scope:
        out.append("Also under: " + "; ".join(_short(c) for c in chain.ref_scope))
    status = STATUS_TEXT[chain.status]
    out.append(f"Status: {status} · {len(chain.nodes)} clause(s)")
    for line in status_lines(chain, compact=not show_all):
        out.append(f"  - {line}")
    out.append("")
    shown = chain.nodes if show_all else [n for n in chain.nodes if n.depth == 0]
    out.append("CODE TEXT (original wording; the PDF page is the authority)")
    if len(shown) < len(chain.nodes):
        out.append(
            f"Showing the entry clause and its own parts ({len(shown)} of "
            f"{len(chain.nodes)}). The status above covers all {len(chain.nodes)}."
        )
    for node in shown:
        c = node.clause
        flag = "  [equation: check page crop]" if has_equation(c.text) else ""
        out.append(f"\n[{c.clause_id}] {pages(node)} · {why(node)}{flag}")
        for line in c.text.splitlines():
            out.append(f"  {line}")
        if include_commentary and node.commentary is not None:
            out.append(f"  Commentary {node.commentary.clause_id}:")
            for line in node.commentary.text.splitlines():
                out.append(f"    {line}")
    if len(shown) < len(chain.nodes):
        rest = ", ".join(n.clause.clause_id for n in chain.nodes if n.depth > 0)
        out.append(f"\nNot shown: {rest}")
        out.append(f"Say 'show all {len(chain.nodes)} clauses' to read them.")
    if timings:
        out.append("")
        out.append(timings)
    return "\n".join(out)


def chain_as_dict(chain: ChainResult) -> dict:
    return {
        "doc_id": chain.doc_id,
        "entry_ids": chain.entry_ids,
        "status": chain.status,
        "nodes": [
            {
                "clause_id": n.clause.clause_id,
                "kind": n.clause.kind,
                "title": n.clause.title,
                "text": n.clause.text,
                "depth": n.depth,
                "via": n.via,
                "via_from": n.via_from,
                "pages": sorted(
                    {s.printed_page for s in n.spans if s.printed_page is not None}
                ),
                "spans": [asdict(s) for s in n.spans],
                "has_equation": has_equation(n.clause.text),
                "commentary_id": n.commentary.clause_id if n.commentary else None,
            }
            for n in chain.nodes
        ],
        "scope": [{"clause_id": c.clause_id, "title": c.title} for c in chain.scope],
        "ref_scope": [
            {"clause_id": c.clause_id, "title": c.title} for c in chain.ref_scope
        ],
        "unresolved": [asdict(u) for u in chain.unresolved],
        "symbol_hints": [asdict(h) for h in chain.symbol_hints],
        "section_notes": [asdict(s) for s in chain.section_notes],
        "truncated": chain.truncated,
        "missing_entries": chain.missing_entries,
    }
