"""Layout parser for ACI 318 PDFs. No AI.

ACI 318 pages have two columns: CODE on the left, COMMENTARY on the right.
Clause headings are set in bold ("9.6.1.2 As,min shall be ..."); references
inside body text never are, which is what makes headings reliable to detect.

The parser accepts a set of PDFs that are page-range splits of one book. It
orders them by printed page number, skips pages already seen (overlapping
splits), and carries the open clause across a file boundary only when the
printed pages are contiguous. Text that cannot be attached to a clause (a
split that starts mid-clause) is counted, not silently dropped.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable

import fitz  # PyMuPDF

# The title may be on the next line, so the number can stand alone ("18.12.5").
CLAUSE_HEAD = re.compile(r"^(R?)(\d{1,2}(?:\.\d{1,3}){1,6})(?:(?:—|\s+)(.*))?$")
NUMBER_ONLY = re.compile(r"^R?\d{1,2}(?:\.\d{1,3}){1,6}$")
TABLE_HEAD = re.compile(
    r"^Table\s+(R?\d{1,2}(?:\.\d{1,3}){1,6}(?:\([a-z0-9]+\))?)\s*—\s*(.*)$"
)
CHAPTER_HEAD = re.compile(r"^CHAPTER\s+(\d{1,2})\s*(?:—\s*(.*))?$")
SIDE_TAB = re.compile(r"^(\d{1,2})\s+(.+)$")
TOC_LINE = re.compile(r"^(\d{1,2}\.\d{1,2})—(.+?),\s*p\.\s*(\d{1,4})$")
TOC_START = re.compile(
    r"^\d{1,2}\.\d{1,2}—"
)  # a contents entry that wraps to the next line
NOISE = re.compile(
    r"Copyrighted|^CODE$|^COMMENTARY$|^[-`,\s]+$|^ACI CODE-318|^PART \d+:"
)
PAGE_NUMBER = re.compile(r"^\d{1,4}$")
FIG_CAPTION = re.compile(r"^Fig\.\s+R?\d{1,2}(?:\.\d{1,3})*")
LIST_ITEM = re.compile(r"^\(([a-z])\)\s+\S")
CONTROL_CHARS = re.compile(r"[\x00-\x08\x0b-\x1f\x7f]")

HEADER_MAX_Y = 50.0
FOOTER_MIN_Y = 755.0
SIDE_TAB_MIN_X = 565.0
MAX_CHAPTER = 30

_SPACES = str.maketrans({" ": " ", " ": " ", " ": " ", "\xa0": " ", "​": None})


@dataclass
class ParsedBlock:
    clause_id: str
    kind: str  # chapter | section | clause | table | commentary
    heading_rest: str
    parent_hint: str | None = None  # tables: the clause the table appeared in
    parent_block: "ParsedBlock | None" = field(default=None, repr=False)
    last_item: str | None = None  # last list letter seen, e.g. 'g' for "(g) ..."
    lines: list[str] = field(default_factory=list)
    # (file_index, page_index, printed_page) -> bbox union on that page
    spans: dict[tuple[int, int, int | None], list[float]] = field(default_factory=dict)

    def add_line(
        self, text: str, key: tuple[int, int, int | None], bbox: tuple
    ) -> None:
        if text:
            self.lines.append(text)
            m = LIST_ITEM.match(text)
            if m and self.kind != "table":
                self.last_item = m.group(1)
        box = self.spans.get(key)
        if box is None:
            self.spans[key] = list(bbox)
        else:
            box[0], box[1] = min(box[0], bbox[0]), min(box[1], bbox[1])
            box[2], box[3] = max(box[2], bbox[2]), max(box[3], bbox[3])

    @property
    def text(self) -> str:
        return join_lines(self.lines)


@dataclass
class ParsedFile:
    path: str
    sha256: str
    page_count: int
    printed_pages: dict[int, int | None]  # page_index -> printed page


@dataclass
class ParseResult:
    files: list[ParsedFile]
    blocks: list[ParsedBlock]
    chapter_titles: dict[str, str]
    toc: list[tuple[str, str, int]]
    skipped_duplicate_pages: int = 0
    orphan_lines: int = (
        0  # text before the first clause heading (cover, foreword, contents)
    )
    figure_lines: int = 0  # figure labels and captions left out of clause text
    pages_without_number: int = 0  # cover and blank pages


def join_lines(lines: Iterable[str]) -> str:
    out = ""
    for line in lines:
        if not out:
            out = line
        elif out.endswith("\xad"):
            out = out[:-1] + line
        elif re.search(r"[a-z]-$", out) and line[:1].islower():
            out = out[:-1] + line  # "devel-" + "oped"
        else:
            out += "\n" + line
    return out.replace("\xad", "")


def _clean(text: str) -> str:
    # The text layer carries stray control characters (e.g. \x07 before "(b)").
    text = CONTROL_CHARS.sub("", text.translate(_SPACES))
    return re.sub(r"[ \t]+", " ", text).strip()


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _page_lines(
    page: fitz.Page,
) -> list[tuple[str, tuple[float, float, float, float], bool, float, int]]:
    seen: set[tuple] = set()
    out = []
    for block_no, block in enumerate(page.get_text("dict")["blocks"]):
        for line in block.get("lines", []):
            spans = [s for s in line["spans"] if s["text"].strip()]
            if not spans:
                continue
            text = _clean("".join(s["text"] for s in line["spans"]))
            if not text:
                continue
            bbox = tuple(round(v, 1) for v in line["bbox"])
            key = (bbox, text)
            if key in seen:  # some pages carry the same text object twice
                continue
            seen.add(key)
            bold = _is_bold_heading(line["spans"])
            out.append((text, bbox, bold, spans[0]["size"], block_no))
    return out


def _figure_regions(page: fitz.Page, lines) -> tuple[list[fitz.Rect], set[int]]:
    """Drawing areas that belong to a figure, and the text blocks of figure
    captions. A figure's caption ("Fig. R18.10.2.3—...") sits below it; its
    labels ("Floor slab", "(a) Elevation") are text inside the drawing and
    must not be read as clause text. Drawings under a "Table ..." caption are
    tables and are kept."""
    captions = [
        (bbox, bno) for text, bbox, _b, _s, bno in lines if FIG_CAPTION.match(text)
    ]
    if not captions:
        return [], set()
    try:
        clusters = [
            r
            for r in page.cluster_drawings()
            if r.width > 40
            and r.height > 20
            and r.y0 > HEADER_MAX_Y
            and r.y1 < FOOTER_MIN_Y
        ]
    except Exception:  # older PyMuPDF without cluster_drawings
        return [], {bno for _, bno in captions}
    table_tops = [bbox for text, bbox, *_ in lines if TABLE_HEAD.match(text)]

    def under_table_caption(r: fitz.Rect) -> bool:
        return any(
            0 <= r.y0 - t[3] <= 40 and t[0] < r.x1 and t[2] > r.x0 for t in table_tops
        )

    regions: list[fitz.Rect] = []
    for cap, _ in captions:
        # Walk upward from the caption through drawings that touch each other
        # and overlap it horizontally; stop at the first gap.
        top, x0, x1, gap = cap[1], cap[0], cap[2], 60
        stack = sorted((r for r in clusters if r.y1 <= top + 5), key=lambda r: -r.y1)
        for r in stack:
            if top - r.y1 > gap:
                break
            if r.x1 < x0 or r.x0 > x1 or under_table_caption(r):
                continue
            regions.append(r)
            top, x0, x1, gap = r.y0, min(x0, r.x0), max(x1, r.x1), 40
    return regions, {bno for _, bno in captions}


def _is_figure_label(text: str) -> bool:
    """Only short, label-like text inside a figure is dropped; headings, list
    items and prose are never removed, even if they overlap a drawing."""
    return (
        len(text) <= 40
        and not CLAUSE_HEAD.match(text)
        and not TABLE_HEAD.match(text)
        and not LIST_ITEM.match(text)
    )


def _is_bold_heading(spans: list[dict]) -> bool:
    """Headings are bold. The publisher sometimes sets just the number in
    regular weight followed by a bold space ("9.3.1" + " " + italic title);
    that pattern counts, but a regular number followed by bold text does not
    (figure labels such as "1.25 Pne")."""
    if not spans:
        return False
    if "Bold" in spans[0]["font"]:
        return True
    return (
        len(spans) > 1
        and NUMBER_ONLY.match(spans[0]["text"].strip()) is not None
        and not spans[1]["text"].strip()
        and "Bold" in spans[1]["font"]
    )


def _printed_page(lines) -> int | None:
    for text, bbox, *_ in lines:
        if bbox[1] < HEADER_MAX_Y and PAGE_NUMBER.match(text):
            return int(text)
    return None


def _first_printed_page(doc: fitz.Document) -> int:
    """Printed number of page 0, inferred from the first numbered page
    (covers and blank pages carry no number). Unknown sorts last."""
    for i in range(min(doc.page_count, 6)):
        printed = _printed_page(_page_lines(doc[i]))
        if printed is not None:
            return printed - i
    return 10**9


def _valid_id(clause_id: str) -> bool:
    chapter = int(clause_id.lstrip("R").split(".")[0])
    return 1 <= chapter <= MAX_CHAPTER


def parse_code_pdfs(paths: Iterable[str | Path]) -> ParseResult:
    docs = []
    for p in paths:
        path = Path(p)
        doc = fitz.open(str(path))
        docs.append((_first_printed_page(doc), str(path), path, doc))
    docs.sort(key=lambda d: (d[0], d[1]))

    result = ParseResult(files=[], blocks=[], chapter_titles={}, toc=[])
    seen_printed: set[int] = set()
    current: dict[str, ParsedBlock | None] = {"L": None, "R": None}
    last_printed: int | None = None
    # Chapters only move forward through the book, so a "1.25" seen in
    # Chapter 22 is a number inside a figure, not a clause.
    chapter_seen = 0

    for file_index, (_first, _name, path, doc) in enumerate(docs):
        printed_map: dict[int, int | None] = {}
        for page_index in range(doc.page_count):
            page = doc[page_index]
            lines = _page_lines(page)
            printed = _printed_page(lines)
            printed_map[page_index] = printed
            if printed is None:
                result.pages_without_number += 1
            if printed is not None:
                if printed in seen_printed:
                    result.skipped_duplicate_pages += 1
                    continue
                seen_printed.add(printed)
                # A gap in printed pages means we cannot know what the open
                # clause continues into; start fresh.
                if last_printed is not None and printed != last_printed + 1:
                    current = {"L": None, "R": None}
                last_printed = printed
            key = (file_index, page_index, printed)
            mid = page.rect.width / 2 - 4
            toc_pending: str | None = None
            figures, caption_blocks = _figure_regions(page, lines)
            body = []
            for text, bbox, bold, size, block_no in lines:
                if bbox[1] < HEADER_MAX_Y or bbox[1] > FOOTER_MIN_Y:
                    continue
                cx, cy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
                if block_no in caption_blocks or (
                    not bold
                    and _is_figure_label(text)
                    and any(
                        r.x0 - 3 <= cx <= r.x1 + 3 and r.y0 - 3 <= cy <= r.y1 + 3
                        for r in figures
                    )
                ):
                    result.figure_lines += 1
                    continue
                if bbox[0] >= SIDE_TAB_MIN_X:
                    m = SIDE_TAB.match(text)
                    if m and bold and size >= 12:
                        result.chapter_titles[m.group(1)] = m.group(2).strip()
                    continue
                if NOISE.search(text):
                    continue
                if not bold and toc_pending is not None:
                    text = f"{toc_pending} {text}"
                    toc_pending = None
                m = TOC_LINE.match(text)
                if m and not bold:
                    result.toc.append((m.group(1), m.group(2).strip(), int(m.group(3))))
                    continue
                if (
                    not bold
                    and TOC_START.match(text)
                    and len(text) < 80
                    and page_index < 12
                ):
                    toc_pending = text
                    continue
                body.append((text, bbox, bold))
            body.sort(key=lambda t: (t[1][0] >= mid, t[1][1], t[1][0]))
            for text, bbox, bold in body:
                col = "R" if bbox[0] >= mid else "L"
                block = _heading_block(text, bold, current[col]) if bold else None
                if block is not None and block.kind in (
                    "section",
                    "clause",
                    "commentary",
                ):
                    chapter = int(
                        block.clause_id.replace("Table ", "").lstrip("R").split(".")[0]
                    )
                    if chapter < chapter_seen:
                        block = None
                    else:
                        chapter_seen = chapter
                open_block = current[col]
                if (
                    block is None
                    and open_block is not None
                    and open_block.kind == "table"
                    and open_block.parent_block is not None
                    and _continues_list(open_block.parent_block, text)
                ):
                    # "(h) ..." after a table continues the clause's list
                    # (a)-(g); the table has ended.
                    current[col] = open_block.parent_block
                if block is not None:
                    current[col] = block
                    result.blocks.append(block)
                    block.add_line(text, key, bbox)
                elif current[col] is not None:
                    current[col].add_line(text, key, bbox)
                else:
                    result.orphan_lines += 1
        result.files.append(
            ParsedFile(str(path), _sha256(path), doc.page_count, printed_map)
        )
        doc.close()
    return result


def _continues_list(block: ParsedBlock, text: str) -> bool:
    m = LIST_ITEM.match(text)
    return bool(m and block.last_item and ord(m.group(1)) == ord(block.last_item) + 1)


def _heading_block(
    text: str, bold: bool, open_block: ParsedBlock | None
) -> ParsedBlock | None:
    m = TABLE_HEAD.match(text)
    if m:
        table_id = f"Table {m.group(1)}"
        owner = (
            open_block
            if open_block and open_block.kind != "table"
            else (open_block.parent_block if open_block else None)
        )
        kind = "commentary" if m.group(1).startswith("R") else "table"
        return ParsedBlock(
            table_id,
            kind,
            m.group(2),
            parent_hint=owner.clause_id if owner else None,
            parent_block=owner,
        )
    m = CHAPTER_HEAD.match(text)
    if m:
        return ParsedBlock(m.group(1), "chapter", m.group(2) or "")
    m = CLAUSE_HEAD.match(text)
    if m and _valid_id(m.group(1) + m.group(2)):
        clause_id = m.group(1) + m.group(2)
        if m.group(1):
            kind = "commentary"
        else:
            kind = "section" if clause_id.count(".") <= 2 else "clause"
        return ParsedBlock(clause_id, kind, m.group(3) or "")
    return None
