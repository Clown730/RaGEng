#!/usr/bin/env python --- update 1.0
"""
Parse a PDF page-by-page with a vision LLM instead of MinerU, then insert the
resulting markdown straight into LightRAG. Async + concurrent -> minutes, not
hours, for CPU-bound MinerU-on-Windows setups.

Usage:
    python vision_parse.py <pdf_path> [--project DMC] [--concurrency 6]
"""

import argparse
import asyncio
import base64
import os
from functools import partial
from pathlib import Path

import fitz  # pymupdf
from dotenv import load_dotenv

from lightrag import LightRAG
from lightrag.kg.shared_storage import initialize_pipeline_status
from lightrag.llm.gemini import gemini_complete_if_cache
from lightrag.llm.openai import openai_embed
from lightrag.utils import EmbeddingFunc

load_dotenv(dotenv_path=".env", override=False)

VISION_MODEL = os.getenv("GEMINI_VISION_MODEL") or os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
PAGE_PROMPT = (
    "Transcribe this document page to clean markdown. Preserve headings, "
    "tables (as markdown tables), lists, and reading order. Describe any "
    "figures/diagrams briefly in [brackets]. Output only the markdown, no "
    "commentary."
)


def render_page_png_b64(pdf_path: str, page_idx: int, dpi: int = 200) -> str:
    doc = fitz.open(pdf_path)
    try:
        pix = doc[page_idx].get_pixmap(dpi=dpi)
        return base64.b64encode(pix.tobytes("png")).decode("ascii")
    finally:
        doc.close()


async def parse_page(pdf_path: str, page_idx: int, api_key: str, sem: asyncio.Semaphore) -> tuple[int, str]:
    async with sem:
        image_b64 = render_page_png_b64(pdf_path, page_idx)
        text = await gemini_complete_if_cache(
            model=VISION_MODEL,
            prompt=PAGE_PROMPT,
            api_key=api_key,
            image_inputs=[image_b64],
        )
        print(f"  page {page_idx + 1}: {len(text)} chars")
        return page_idx, text


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf_path")
    ap.add_argument("--project", default=None, help="Project tag, e.g. DMC")
    ap.add_argument("--concurrency", type=int, default=6)
    ap.add_argument("--working-dir", default="./data/rag_storage")
    args = ap.parse_args()

    api_key = os.getenv("GEMINI_API_KEY") or os.getenv("LLM_BINDING_API_KEY")
    if not api_key:
        raise SystemExit("Set LLM_BINDING_API_KEY or GEMINI_API_KEY.")

    doc = fitz.open(args.pdf_path)
    n_pages = doc.page_count
    doc.close()
    print(f"Parsing {n_pages} pages with {VISION_MODEL}, concurrency={args.concurrency}")

    sem = asyncio.Semaphore(args.concurrency)
    tasks = [parse_page(args.pdf_path, i, api_key, sem) for i in range(n_pages)]
    results = await asyncio.gather(*tasks)
    results.sort(key=lambda r: r[0])

    file_stem = Path(args.pdf_path).stem
    header = f"# {file_stem}\n\n" if not args.project else f"# [{args.project}] {file_stem}\n\n"
    body = "\n\n".join(f"## Page {idx + 1}\n\n{text}" for idx, text in results)
    full_text = header + body

    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    embedding_dim = int(os.getenv("EMBEDDING_DIM", "3072"))
    embedding_api_key = os.getenv("EMBEDDING_BINDING_API_KEY") or os.getenv("LLM_BINDING_API_KEY")
    embedding_base_url = os.getenv("EMBEDDING_BINDING_HOST") or os.getenv("LLM_BINDING_HOST")

    embedding_func = EmbeddingFunc(
        embedding_dim=embedding_dim,
        max_token_size=8192,
        func=partial(
            openai_embed.func,
            model=embedding_model,
            api_key=embedding_api_key,
            base_url=embedding_base_url,
        ),
    )

    def llm_model_func(prompt, system_prompt=None, history_messages=[], **kwargs):
        return gemini_complete_if_cache(
            os.getenv("GEMINI_MODEL", "gemini-3.5-flash"),
            prompt,
            system_prompt=system_prompt,
            history_messages=history_messages,
            api_key=api_key,
            **kwargs,
        )

    rag = LightRAG(
        working_dir=args.working_dir,
        llm_model_func=llm_model_func,
        embedding_func=embedding_func,
    )
    await rag.initialize_storages()
    await initialize_pipeline_status()

    file_name = f"[{args.project}] {file_stem}" if args.project else file_stem
    track_id = await rag.ainsert(full_text, file_paths=[file_name])
    print(f"Inserted into LightRAG, track_id={track_id}")

    await rag.finalize_storages()


if __name__ == "__main__":
    asyncio.run(main())
