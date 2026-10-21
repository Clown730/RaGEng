"""Render the original page region of a clause, so equations and tables can
be read from the source instead of the garbled text layer."""

from __future__ import annotations

from pathlib import Path

import base64

import fitz  # PyMuPDF

from engmem.store.db import SpanRow

MARGIN = 6.0


def render_crops(
    spans: list[SpanRow], out_dir: str | Path, stem: str, *, zoom: float = 2.0
) -> list[Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for i, span in enumerate(spans):
        with fitz.open(span.file_path) as doc:
            page = doc[span.page_index]
            x0, y0, x1, y1 = span.bbox
            clip = (
                fitz.Rect(x0 - MARGIN, y0 - MARGIN, x1 + MARGIN, y1 + MARGIN)
                & page.rect
            )
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip)
            page_label = (
                span.printed_page
                if span.printed_page is not None
                else f"i{span.page_index}"
            )
            path = out / f"{stem}_p{page_label}_{i}.png"
            pix.save(str(path))
            written.append(path)
    return written


def crop_png(span: SpanRow, *, zoom: float = 1.6) -> bytes | None:
    """PNG bytes of one clause region, or None when the source PDF is not
    available on this machine (the answer then simply has no image)."""
    try:
        with fitz.open(span.file_path) as doc:
            x0, y0, x1, y1 = span.bbox
            page = doc[span.page_index]
            clip = (
                fitz.Rect(x0 - MARGIN, y0 - MARGIN, x1 + MARGIN, y1 + MARGIN)
                & page.rect
            )
            return page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), clip=clip).tobytes(
                "png"
            )
    except Exception:  # missing or moved PDF: no image, never an error
        return None


def crop_markdown(spans: list[SpanRow], label: str, max_images: int = 2) -> list[str]:
    """Markdown image lines (PNG data URIs) for the first spans of a clause."""
    out: list[str] = []
    for span in spans[:max_images]:
        png = crop_png(span)
        if png:
            data = base64.b64encode(png).decode("ascii")
            out.append(f"![{label}](data:image/png;base64,{data})")
    return out
