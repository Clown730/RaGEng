"""Build one code document (code + edition) into the store. No AI."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

from engmem.codes.aci_parser import ParsedBlock, ParseResult, parse_code_pdfs
from engmem.codes.references import Resolver, extract_references
from engmem.store.db import ClauseRow, CodeStore

HEADING_ID = re.compile(r"^R?\d{1,2}(?:\.\d{1,3})*\s*—?\s*")


@dataclass
class BuildReport:
    doc_id: str
    files: int
    pages: int
    skipped_duplicate_pages: int
    orphan_lines: int
    figure_lines: int = 0
    pages_without_number: int = 0
    duplicate_ids: list[str] = field(default_factory=list)
    counts: dict[str, int] = field(default_factory=dict)
    unresolved_by_reason: dict[str, int] = field(default_factory=dict)


def expand_pdf_paths(inputs: Iterable[str | Path]) -> list[Path]:
    paths: list[Path] = []
    for item in inputs:
        p = Path(item)
        paths.extend(sorted(p.glob("*.pdf")) if p.is_dir() else [p])
    return paths


def build_code_document(
    store: CodeStore,
    doc_id: str,
    code: str,
    edition: str,
    pdf_paths: Iterable[str | Path],
    *,
    title: str | None = None,
    amendment: str | None = None,
    national_annex: str | None = None,
) -> BuildReport:
    parsed = parse_code_pdfs(expand_pdf_paths(pdf_paths))
    store.reset_doc(
        doc_id,
        code,
        edition,
        amendment=amendment,
        national_annex=national_annex,
        title=title,
    )
    file_ids = _store_files(store, doc_id, parsed)
    blocks, duplicate_ids = _merge_duplicates(parsed.blocks)
    for b in blocks:
        _settle_kind(b)
    titles = {b.clause_id: _title(b, parsed.chapter_titles) for b in blocks}
    known = set(titles)
    parents = {b.clause_id: _parent(b, known) for b in blocks}

    for seq, b in enumerate(blocks):
        cid = b.clause_id
        row = ClauseRow(doc_id, cid, b.kind, titles[cid], b.text, parents[cid], seq)
        store.add_clause(
            row, context=_context(cid, parents, titles, parsed.chapter_titles)
        )
        for (file_index, page_index, printed), box in b.spans.items():
            store.add_span(
                doc_id, cid, file_ids[file_index], page_index, printed, tuple(box)
            )

    loaded = {
        printed
        for f in parsed.files
        for printed in f.printed_pages.values()
        if printed is not None
    }
    resolver = Resolver(known, [(s, p) for s, _t, p in parsed.toc], loaded)
    for b in blocks:
        if b.kind == "commentary":
            continue  # commentary explains; it does not add requirements to traverse
        edges = [
            resolver.resolve(b.clause_id, r)
            for r in extract_references(b.clause_id, b.text)
        ]
        store.add_edges(doc_id, edges)
    store.commit()

    return BuildReport(
        doc_id=doc_id,
        files=len(parsed.files),
        pages=len(loaded),
        skipped_duplicate_pages=parsed.skipped_duplicate_pages,
        orphan_lines=parsed.orphan_lines,
        figure_lines=parsed.figure_lines,
        pages_without_number=parsed.pages_without_number,
        duplicate_ids=duplicate_ids,
        counts=store.counts(doc_id),
        unresolved_by_reason=store.unresolved_by_reason(doc_id),
    )


def _store_files(store: CodeStore, doc_id: str, parsed: ParseResult) -> dict[int, int]:
    file_ids: dict[int, int] = {}
    by_sha: dict[str, int] = {}
    for i, f in enumerate(parsed.files):
        if f.sha256 not in by_sha:
            by_sha[f.sha256] = store.add_file(doc_id, f.path, f.sha256, f.page_count)
        file_ids[i] = by_sha[f.sha256]
        for page_index, printed in f.printed_pages.items():
            if printed is not None:
                store.add_loaded_page(doc_id, printed, file_ids[i], page_index)
    for section, toc_title, page in parsed.toc:
        store.add_toc_entry(doc_id, section, toc_title, page)
    return file_ids


def _merge_duplicates(blocks: list[ParsedBlock]) -> tuple[list[ParsedBlock], list[str]]:
    """Same id seen twice (e.g. 'CHAPTER 9' in the contents and at the chapter
    start): keep the first block, append the later text and spans to it."""
    merged: dict[str, ParsedBlock] = {}
    duplicates: list[str] = []
    for b in blocks:
        first = merged.get(b.clause_id)
        if first is None:
            merged[b.clause_id] = b
            continue
        duplicates.append(b.clause_id)
        first.lines.extend(b.lines)
        for key, box in b.spans.items():
            first.spans.setdefault(key, box)
    return list(merged.values()), duplicates


def _settle_kind(b: ParsedBlock) -> None:
    """Decide heading vs provision by content, not only by number depth:
    '21.2.1 Strength reduction factors ϕ shall be ...' is a provision, and
    '20.5.1.3 Specified concrete cover requirements' is a heading."""
    if b.kind == "section" and b.clause_id.count(".") == 2:
        if " shall " in b.text or len(b.text) > 200:
            b.kind = "clause"
    elif b.kind == "clause" and _looks_like_heading(b.text):
        b.kind = "section"


def _looks_like_heading(text: str) -> bool:
    body = HEADING_ID.sub("", text).strip()
    return (
        bool(body)
        and len(body) <= 100
        and " shall " not in f" {body} "
        and "." not in body
    )


def _title(b: ParsedBlock, chapter_titles: dict[str, str]) -> str | None:
    if b.kind == "chapter":
        return chapter_titles.get(b.clause_id) or b.heading_rest or None
    if b.kind == "table":
        return _wrapped_title(b) or None
    if b.kind == "section" or (b.kind == "commentary" and b.clause_id.count(".") <= 2):
        # Section headings carry no body; their whole text is the title.
        heading = " ".join(HEADING_ID.sub("", b.text).split()).rstrip(" _")
        return heading if len(heading) <= 160 else b.heading_rest
    return None


def _wrapped_title(b: ParsedBlock) -> str:
    """Table captions wrap: 'Specified concrete cover for' + 'cast-in-place
    nonprestressed concrete members'. Join continuation lines that start in
    lowercase."""
    title = b.heading_rest.strip()
    for line in b.lines[1:3]:
        if line[:1].islower():
            title = f"{title} {line.strip()}"
        else:
            break
    return title


def _parent(b: ParsedBlock, known: set[str]) -> str | None:
    if b.kind == "table":
        return b.parent_hint
    if b.kind in ("chapter", "commentary"):
        return None
    parts = b.clause_id.split(".")
    while len(parts) > 1:
        parts = parts[:-1]
        candidate = ".".join(parts)
        if candidate in known:
            return candidate
    return None


def _context(
    cid: str,
    parents: dict[str, str | None],
    titles: dict[str, str | None],
    chapter_titles: dict[str, str],
) -> str:
    """Ancestor titles ('Beams > Reinforcement limits > Minimum shear
    reinforcement'), so a search for 'beam shear' finds 9.6.3.x."""
    names: list[str] = []
    seen: set[str] = set()
    node = parents.get(cid)
    while node and node not in seen:
        seen.add(node)
        if titles.get(node):
            names.append(titles[node])
        node = parents.get(node)
    chapter = cid.replace("Table ", "").lstrip("R").split(".")[0]
    if chapter in chapter_titles and chapter_titles[chapter] not in names:
        names.append(chapter_titles[chapter])
    return " > ".join(reversed(names))
