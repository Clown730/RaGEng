"""Does a project question ask for more than the register holds?

The register answers fixed fields (foundation, location, codes...). A question
such as "what dia for pile is used in DMC" names a field word (pile) but also
asks for something the register does not store (diameter). Words the router
already understands, and chatty words, are removed; if any content word is
left, the question goes to the open passage search instead.
"""

from __future__ import annotations

import re

from engmem.projects.passages import question_terms

IGNORE = {
    "type", "kind", "report", "reports", "document", "documents", "project",
    "projects", "did", "does", "has", "have", "had", "was", "were", "who",
    "uses", "use", "used", "using", "cited", "mentioned", "stated", "specified",
    "adopted", "provided", "listed", "given", "done", "list", "find", "show",
    "tell", "located", "number", "also", "there", "any", "much", "many", "give",
    "that", "this", "it", "its", "same", "those", "these", "them", "one", "ones",
    "all", "above", "last", "next", "previous", "earlier", "list", "name",
}  # fmt: skip


def extra_terms(
    q_rest: str,
    patterns: list[str],
    known_words: set[str],
    ordinal: int | None,
) -> list[str]:
    known = set(known_words)
    for pattern in patterns:
        for m in re.finditer(pattern, q_rest):
            known.update(re.findall(r"[a-z0-9]+", m.group(0)))
    out = []
    for t in question_terms(q_rest):
        stem = t.rstrip("s")
        if t in IGNORE or t in known or stem in known or stem in IGNORE:
            continue
        if t.isdigit() and ordinal is not None and int(t) == ordinal:
            continue
        out.append(t)
    return out
