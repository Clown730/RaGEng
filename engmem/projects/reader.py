"""Read project documents into located text units. No AI.

A unit is a piece of text with a location a person can open: a PDF page
("p. 7") or a DOCX paragraph / table row ("para 61", "table 10 row 2").
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

import fitz  # PyMuPDF

SUPPORTED = (".pdf", ".docx")


@dataclass(frozen=True)
class Unit:
    path: str
    loc: str  # 'p. 7' | 'para 61' | 'table 10 row 2'
    text: str
    kind: str  # 'page' | 'para' | 'table_row'
    context: str = ""  # table rows: the table's header row


def read_document(path: str | Path) -> list[Unit]:
    p = Path(path)
    if p.suffix.lower() == ".pdf":
        return _read_pdf(p)
    if p.suffix.lower() == ".docx":
        return _read_docx(p)
    raise ValueError(f"Unsupported file type: {p.suffix}")


def _read_pdf(path: Path) -> list[Unit]:
    with fitz.open(str(path)) as doc:
        return [
            Unit(str(path), f"p. {i + 1}", page.get_text(), "page")
            for i, page in enumerate(doc)
        ]


def _read_docx(path: Path) -> list[Unit]:
    import docx  # python-docx

    document = docx.Document(str(path))
    units = [
        Unit(str(path), f"para {i + 1}", para.text, "para")
        for i, para in enumerate(document.paragraphs)
        if para.text.strip()
    ]
    for ti, table in enumerate(document.tables):
        header = ""
        for ri, row in enumerate(table.rows):
            cells: list[str] = []
            for cell in row.cells:
                text = cell.text.strip()
                if text and text not in cells:  # merged cells repeat their text
                    cells.append(text)
            if cells:
                text = " | ".join(cells)
                units.append(
                    Unit(
                        str(path),
                        f"table {ti + 1} row {ri + 1}",
                        text,
                        "table_row",
                        header,
                    )
                )
                header = header or text
    return units


def sentences(unit: Unit) -> list[str]:
    """Sentences of a unit, whitespace-normalised. PDF line breaks inside a
    sentence are joined; bullets and new lines starting a capitalised item
    start a new sentence."""
    text = unit.text.replace("’", "'").replace(" ", " ")
    parts = re.split(r"(?<=[.;])\s+|\n(?=[A-Z•\-])", text)
    return [" ".join(s.split()) for s in parts if s.strip()]
