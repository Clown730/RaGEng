#!/usr/bin/env python
"""
Detect low-text (scanned/handwritten) pages in a mineru content_list.json and
re-OCR just those pages with a cheap-tier vision LLM, patching the markdown.

Usage:
    python ocr_fallback.py <content_list.json> <source.pdf> <output.md> [--min-chars 40]
"""

import argparse
import asyncio
import base64
import json
import os
from pathlib import Path

import fitz  # pymupdf
from dotenv import load_dotenv

from lightrag.llm.gemini import gemini_complete_if_cache

load_dotenv(dotenv_path=".env", override=False)

VISION_MODEL = os.getenv("OCR_FALLBACK_MODEL", "gemini-2.5-flash-lite")
OCR_PROMPT = (
    "Transcribe every word of text visible on this page image exactly as written, "
    "including handwritten text. Preserve line breaks and reading order. "
    "Output only the transcribed text, no commentary."
)


def flagged_pages(content_list: list[dict], min_chars: int) -> set[int]:
    """ponytail: char-count heuristic, not layout-aware — good enough to catch blank/garbled OCR pages."""
    per_page: dict[int, int] = {}
    for block in content_list:
        page = block.get("page_idx", 0)
        text = block.get("text", "") if block.get("type") == "text" else ""
        per_page[page] = per_page.get(page, 0) + len(text.strip())
    return {page for page, count in per_page.items() if count < min_chars}


def render_page_png_b64(pdf_path: str, page_idx: int) -> str:
    doc = fitz.open(pdf_path)
    try:
        pix = doc[page_idx].get_pixmap(dpi=200)
        return base64.b64encode(pix.tobytes("png")).decode("ascii")
    finally:
        doc.close()


async def ocr_page(pdf_path: str, page_idx: int, api_key: str) -> str:
    image_b64 = render_page_png_b64(pdf_path, page_idx)
    return await gemini_complete_if_cache(
        model=VISION_MODEL,
        prompt=OCR_PROMPT,
        api_key=api_key,
        image_inputs=[image_b64],
    )


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("content_list_json")
    ap.add_argument("pdf_path")
    ap.add_argument("output_md")
    ap.add_argument("--min-chars", type=int, default=40)
    args = ap.parse_args()

    content_list = json.loads(Path(args.content_list_json).read_text(encoding="utf-8"))
    pages = flagged_pages(content_list, args.min_chars)

    if not pages:
        print("No low-text pages found — nothing to re-OCR.")
        return

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_BINDING_API_KEY")
    if not api_key:
        raise SystemExit("Set LLM_BINDING_API_KEY or GEMINI_API_KEY to run OCR fallback.")

    print(f"Flagged {len(pages)} low-text page(s): {sorted(pages)} — re-OCRing with {VISION_MODEL}")

    results: dict[int, str] = {}
    for page in sorted(pages):
        results[page] = await ocr_page(args.pdf_path, page, api_key)
        print(f"  page {page}: {len(results[page])} chars recovered")

    lines = ["# OCR fallback — recovered text", ""]
    for page in sorted(results):
        lines.append(f"## Page {page}")
        lines.append(results[page])
        lines.append("")
    Path(args.output_md).write_text("\n".join(lines), encoding="utf-8")
    print(f"Written: {args.output_md}")


if __name__ == "__main__":
    asyncio.run(main())
