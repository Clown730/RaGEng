#!/usr/bin/env python
"""
Batch document processing with RAGAnything.

Processes all documents in a folder (PDFs, DOCX, PPTX, etc.)
and ingests them into the shared LightRAG knowledge graph.

Usage:
    python process_batch.py ./documents
    python process_batch.py ./documents --output ./output --workers 4
"""

import asyncio
import argparse
import os
from functools import partial

from dotenv import load_dotenv
from lightrag.llm.openai import openai_complete_if_cache, openai_embed
from lightrag.utils import EmbeddingFunc
from raganything import RAGAnything, RAGAnythingConfig

load_dotenv(dotenv_path=".env", override=False)


async def process_batch(folder_path, output_dir, working_dir, parser, max_workers):
    api_key = os.getenv("LLM_BINDING_API_KEY")
    base_url = os.getenv("LLM_BINDING_HOST")
    llm_model = os.getenv("LLM_MODEL", "gpt-5.4-nano")
    vision_model = os.getenv("VISION_MODEL", "gpt-5.4-nano")
    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    embedding_dim = int(os.getenv("EMBEDDING_DIM", "3072"))

    config = RAGAnythingConfig(
        working_dir=working_dir,
        parser=parser,
        parse_method="auto",
        enable_image_processing=True,
        enable_table_processing=True,
        enable_equation_processing=True,
    )

    def llm_model_func(prompt, system_prompt=None, history_messages=[], **kwargs):
        return openai_complete_if_cache(
            llm_model,
            prompt,
            system_prompt=system_prompt,
            history_messages=history_messages,
            api_key=api_key,
            base_url=base_url,
            **kwargs,
        )

    def vision_model_func(
        prompt, system_prompt=None, history_messages=[], image_data=None, messages=None, **kwargs
    ):
        if messages:
            return openai_complete_if_cache(
                vision_model,
                "",
                system_prompt=None,
                history_messages=[],
                messages=messages,
                api_key=api_key,
                base_url=base_url,
                **kwargs,
            )
        elif image_data:
            return openai_complete_if_cache(
                vision_model,
                "",
                system_prompt=None,
                history_messages=[],
                messages=[
                    {"role": "system", "content": system_prompt} if system_prompt else None,
                    {
                        "role": "user",
                        "content": [
                            {"type": "text", "text": prompt},
                            {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_data}"}},
                        ],
                    } if image_data else {"role": "user", "content": prompt},
                ],
                api_key=api_key,
                base_url=base_url,
                **kwargs,
            )
        else:
            return llm_model_func(prompt, system_prompt, history_messages, **kwargs)

    embedding_func = EmbeddingFunc(
        embedding_dim=embedding_dim,
        max_token_size=8192,
        func=partial(
            openai_embed.func,
            model=embedding_model,
            api_key=api_key,
            base_url=base_url,
        ),
    )

    rag = RAGAnything(
        config=config,
        llm_model_func=llm_model_func,
        vision_model_func=vision_model_func,
        embedding_func=embedding_func,
    )

    print(f"Processing folder: {folder_path}")
    await rag.process_folder_complete(
        folder_path=folder_path,
        output_dir=output_dir,
        file_extensions=[".pdf", ".docx", ".pptx"],
        recursive=True,
        max_workers=max_workers,
    )
    print("Batch processing complete.")


def main():
    parser = argparse.ArgumentParser(description="Batch document processing with RAGAnything")
    parser.add_argument("folder_path", help="Folder containing documents to process")
    parser.add_argument("--working_dir", "-w", default="./data/rag_storage", help="Working directory path")
    parser.add_argument("--output", "-o", default="./output", help="Output directory path")
    parser.add_argument("--parser", default=os.getenv("PARSER", "mineru"), help="Parser: mineru, docling, paddleocr")
    parser.add_argument("--workers", type=int, default=4, help="Max parallel workers")
    args = parser.parse_args()

    os.makedirs(args.output, exist_ok=True)
    asyncio.run(process_batch(args.folder_path, args.output, args.working_dir, args.parser, args.workers))


if __name__ == "__main__":
    main()
