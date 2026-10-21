"""A reader-friendly Markdown view of a clause chain, for the chat UI. No AI.

The wording stays the code's own. What changes is the layout: PDF line breaks
are joined into paragraphs, clauses are grouped under their heading, garbled
equations and tables are replaced by a pointer to the PDF page, and the
status is one plain line. The terminal `ask`/`chain` output is unchanged.
"""

from __future__ import annotations

import re

from engmem.codes.crops import crop_markdown
from engmem.codes.answer import has_equation, pages, status_lines, why
from engmem.codes.quick import LimitRow, condition_of, limits_in, symbol_notes
from engmem.codes.search import Candidate
from engmem.codes.traverse import ChainNode, ChainResult
from engmem.query.markdown import _escape

STATUS_LINE = {
    "complete": "✅ **Complete.** Every clause this one refers to is included.",
    "explicit_complete": (
        "☑️ **Complete for the references it names.** Related clauses may still apply."
    ),
    "incomplete": "⚠️ **Not complete.** Some references were not followed (see below).",
}


def friendly_markdown(
    chain: ChainResult,
    *,
    code_label: str,
    question: str | None,
    candidates: list[Candidate] | None,
    notes: list[str],
    show_all: bool,
    short_answer: bool = True,
    images: bool = False,
    hint_text: dict[str, str] | None = None,
) -> str:
    nodes = chain.nodes if show_all else [n for n in chain.nodes if n.depth == 0]
    by_id = {n.clause.clause_id: n for n in chain.nodes}
    out: list[str] = []
    where = " › ".join(f"{c.clause_id} {c.title or ''}".strip() for c in chain.scope)
    entry = candidates[0] if candidates else None
    head = f"**{_escape(code_label)}**"
    if entry:
        head += f" · {_escape(entry.clause_id)} {_escape(entry.title or '')}".rstrip()
    out.append(head)
    if where:
        out.append(f"*{_escape(where)}*")
    for note in notes:
        out.append(f"*{_escape(note)}*")
    out.append("")
    out.append(STATUS_LINE[chain.status])
    out.append("")
    rows = _limit_rows(nodes, entry) if short_answer else []
    out.extend(_short_answer(rows))
    out.extend(_where(rows, nodes))
    if rows:
        out.append("**Code text**")
        out.append("")

    groups: dict[str, list[ChainNode]] = {}
    tables: list[ChainNode] = []
    for n in nodes:
        c = n.clause
        if c.kind in ("chapter", "section"):
            continue  # headings become group titles below
        if c.kind == "table":
            tables.append(n)
            continue
        groups.setdefault(c.parent_id or "", []).append(n)
    budget = 4  # page images per answer: keeps the reply light
    for parent_id, members in groups.items():
        parent = by_id.get(parent_id)
        if parent is not None and parent.clause.kind in ("chapter", "section"):
            title = _one_line(parent.clause.text)
        elif members[0].via == "entry" and chain.scope:
            title = f"{chain.scope[-1].clause_id} {chain.scope[-1].title or ''}".strip()
        else:
            title = f"Related: {why(members[0])}"
        out.append(f"### {_escape(title)}")
        for n in members:
            out.append(_clause_block(n, show_all))
            if images and has_equation(n.clause.text) and budget > 0:
                budget -= 1
                out.extend(
                    crop_markdown(n.spans, f"{n.clause.clause_id} {pages(n)}", 1)
                )
    if tables and images:
        for n in tables:
            if budget <= 0:
                break
            shots = crop_markdown(n.spans, f"{n.clause.clause_id} {pages(n)}", 2)
            if shots:
                budget -= 1
                out.append(
                    f"**{_escape(_one_line(n.clause.text.splitlines()[0]))}** ({pages(n)}), as printed:"
                )
                out.extend(shots)
        tables = [] if budget < 4 else tables
    if tables:
        listing = ", ".join(
            f"{_escape(_one_line(n.clause.text.splitlines()[0]))} ({pages(n)})"
            for n in tables
        )
        out.append(
            f"**Tables:** {listing}. Table values are not reliable in the PDF text; read them on the page."
        )
        if show_all:
            for n in tables:
                out.append("")
                out.append(f"**{_escape(n.clause.clause_id)}** raw text:")
                out.extend(
                    f"> {_escape(ln.strip())}  " for ln in n.clause.text.splitlines()
                )
    out.append("")
    if hint_text:
        out.append(
            "**Also check** (same symbols, but no explicit link from the clause above):"
        )
        for cid, text in hint_text.items():
            out.append(f"- **{_escape(cid)}** {_escape(_one_line(text)[:170])}…")
        out.append("")
    out.extend(_checks(chain, nodes, by_id))
    if candidates and len(candidates) > 1:
        others = "; ".join(
            f"{c.clause_id} {c.title or ''}".strip() for c in candidates[1:4]
        )
        out.append(f"*Not what you meant? Other matches: {_escape(others)}.*")
    if len(nodes) < len(chain.nodes):
        out.append(
            f"*Showing {len(nodes)} of {len(chain.nodes)} clauses. "
            f"Say 'show all {len(chain.nodes)} clauses' for the rest.*"
        )
    return "\n".join(out).strip() + "\n"


def _clause_block(node: ChainNode, show_all: bool) -> str:
    c = node.clause
    # Drop only the bare underscore lines the PDF leaves for fraction bars.
    body = [ln for ln in c.text.splitlines() if not re.match(r"^\s*_+\s*$", ln)]
    text = _one_line(" ".join(body))
    num = _escape(c.clause_id)
    if text.startswith(c.clause_id):
        text = text[len(c.clause_id) :].strip()
    suffix = ""
    if has_equation(c.text):
        suffix = (
            f"\n> ⚠️ *Equation or values follow in the code; the PDF text for them is "
            f"scrambled. Check {pages(node)}.*"
        )
    via = "" if node.depth == 0 else f" *({why(node)})*"
    return f"> **{num}** {_escape(text)} *({pages(node)})*{via}{suffix}\n"


def _checks(chain: ChainResult, nodes: list[ChainNode], by_id) -> list[str]:
    shown = {n.clause.clause_id for n in nodes}
    lines: list[str] = []
    hidden = [
        n.clause.clause_id for n in chain.nodes if n.clause.clause_id not in shown
    ]
    # Clauses the visible text points to are the ones worth naming.
    pointed = [h for h in hidden if h in _mentioned(nodes)]
    if pointed:
        lines.append(f"**Also read:** {', '.join(pointed)} (referred to above).")
    status = status_lines(chain, compact=True)
    if status and chain.status != "complete":
        lines.append("**What to check:**")
        lines.extend(f"- {_escape(s)}" for s in status[:3])
    return lines


def _mentioned(nodes: list[ChainNode]) -> set[str]:
    found: set[str] = set()
    for n in nodes:
        found.update(re.findall(r"\b\d{1,2}(?:\.\d+){1,4}\b", n.clause.text))
    return found


def _one_line(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _limit_rows(nodes: list[ChainNode], entry) -> list[LimitRow]:
    rows: list[LimitRow] = []
    for n in nodes:
        c = n.clause
        if n.depth != 0 or c.kind in ("chapter", "section", "table"):
            continue
        found = limits_in(c.text)
        if found:
            rows.append(
                LimitRow(
                    c.clause_id,
                    condition_of(c.text, c.clause_id),
                    tuple(found),
                    pages(n),
                )
            )
    return rows


def _short_answer(rows: list[LimitRow]) -> list[str]:
    if not rows:
        return []
    first = rows[0]
    out = [
        f"### Short answer\n**{_escape(', '.join(first.limits))}** "
        f"({_escape(first.clause_id)}, {first.page}). {_escape(first.when)}.",
        "",
        "| When | Requirement | Clause |",
        "|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| {_escape(r.when)} | **{_escape(', '.join(r.limits))}** | {_escape(r.clause_id)} ({r.page}) |"
        )
    out.append("")
    out.append(
        "*Limits are read by pattern from the clause wording. The code text below is the authority.*"
    )
    out.append("")
    return out


def _where(rows: list[LimitRow], nodes: list[ChainNode]) -> list[str]:
    if not rows:
        return []
    texts = [", ".join(r.limits) for r in rows]
    texts += [
        n.clause.text
        for n in nodes
        if n.clause.clause_id in {r.clause_id for r in rows}
    ]
    notes = symbol_notes(texts)
    if not notes:
        return []
    out = ["**Where:**"]
    out.extend(f"- {n}" for n in notes)
    if any(n.endswith("†") for n in notes):
        out.append("")
        out.append(
            "*† read automatically from the notation chapter; not yet reviewed.*"
        )
    out.append("")
    return out
