"""Render engmem's plain-text answers as Markdown for the WebUI.

The plain text is indented for a terminal; in Markdown, four leading spaces
would turn those lines into code blocks. This keeps the structure (title,
bullets, quoted evidence, clause text) without changing any wording.
"""

from __future__ import annotations

import re

_CLAUSE_HEAD = re.compile(r"^\[(?P<id>[^\]]+)\]\s*(?P<rest>.*)$")
_NUMBERED = re.compile(r"^(\d+)\.\s+(.*)$")


def to_markdown(text: str) -> str:
    lines = text.splitlines()
    out: list[str] = []
    in_code_text = False
    for i, raw in enumerate(lines):
        if raw.startswith("[trace]"):
            continue
        stripped = raw.strip()
        indent = len(raw) - len(raw.lstrip(" "))
        if not stripped:
            out.append("")
            continue
        if i == 0 and not stripped.startswith("("):
            out.append(_title(stripped))
            continue
        if stripped.startswith("CODE TEXT"):
            in_code_text = True
            out.append(f"\n**{_escape(stripped)}**")
            continue
        head = _CLAUSE_HEAD.match(stripped) if indent == 0 else None
        if head:
            out.append(f"\n**[{head.group('id')}]** {_escape(head.group('rest'))}")
            continue
        if in_code_text and indent >= 2:
            # Original clause wording: quote it line by line, keeping breaks.
            out.append(f"> {_escape(stripped)}  ")
            continue
        if stripped.startswith('"') and indent >= 4:
            # Nested only under a list item; after a bold line, four spaces
            # would render as a code block.
            nested = bool(out) and out[-1].lstrip().startswith("- ")
            out.append(f"{'    ' if nested else ''}- {_escape(stripped)}")
            continue
        if stripped.startswith("- "):
            level = "  " if indent >= 4 else ""
            out.append(f"{level}- {_escape(stripped[2:])}")
            continue
        numbered = _NUMBERED.match(stripped)
        if numbered and indent >= 2:
            out.append(f"{numbered.group(1)}. {_escape(numbered.group(2))}")
            continue
        out.append(f"{_escape(stripped)}  ")
    return "\n".join(out).strip() + "\n"


def _title(line: str) -> str:
    """Bold a short title whole; for a long first line bold only the label
    before the first colon."""
    if len(line) <= 90 or ": " not in line:
        return f"**{_escape(line)}**"
    label, rest = line.split(": ", 1)
    return f"**{_escape(label)}:** {_escape(rest)}"


def _escape(text: str) -> str:
    # Underscores and asterisks in clause text (As,min, f'c, *) must not
    # become emphasis.
    return text.replace("\\", "\\\\").replace("*", "\\*").replace("_", "\\_")
