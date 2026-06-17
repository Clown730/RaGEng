#!/usr/bin/env python
"""
Attach RAGAnything to an existing LightRAG instance.

Use this when you already have a populated LightRAG knowledge graph
and want to add multimodal document ingestion on top of it,
or query it with vision capabilities.

Usage:
    python load_existing.py
    python load_existing.py --working_dir ./data/rag_storage --file path/to/doc.pdf
"""

import asyncio
import argparse
import os
from functools import partial

from dotenv import load_dotenv
from lightrag import LightRAG
from lightrag.llm.openai import openai_complete_if_cache, openai_embed
from lightrag.kg.shared_storage import initialize_pipeline_status
from lightrag.utils import EmbeddingFunc
from raganything import RAGAnything

load_dotenv(dotenv_path=".env", override=False)


async def load_existing_lightrag(working_dir, file_path=None, output_dir="./output"):
    api_key = os.getenv("LLM_BINDING_API_KEY")
    base_url = os.getenv("LLM_BINDING_HOST")
    llm_model = os.getenv("LLM_MODEL", "gpt-5.4-nano")
    vision_model = os.getenv("VISION_MODEL", "gpt-5.4-nano")
    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    embedding_dim = int(os.getenv("EMBEDDING_DIM", "3072"))

    if os.path.exists(working_dir) and os.listdir(working_dir):
        print(f"Found existing LightRAG instance at {working_dir}, loading...")
    else:
        print(f"No existing instance found at {working_dir}, will create new one.")

    lightrag_instance = LightRAG(
        working_dir=working_dir,
        llm_model_func=lambda prompt, system_prompt=None, history_messages=[], **kwargs: openai_complete_if_cache(
            llm_model,
            prompt,
            system_prompt=system_prompt,
            history_messages=history_messages,
            api_key=api_key,
            base_url=base_url,
            **kwargs,
        ),
        embedding_func=EmbeddingFunc(
            embedding_dim=embedding_dim,
            max_token_size=8192,
            func=partial(
                openai_embed.func,
                model=embedding_model,
                api_key=api_key,
                base_url=base_url,
            ),
        ),
    )

    await lightrag_instance.initialize_storages()
    await initialize_pipeline_status()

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
            return lightrag_instance.llm_model_func(prompt, system_prompt, history_messages, **kwargs)

    # Wrap existing LightRAG instance with RAGAnything for multimodal support
    rag = RAGAnything(
        lightrag=lightrag_instance,
        vision_model_func=vision_model_func,
    )

    # Query the existing knowledge base
    result = await rag.aquery(
        "What data has been processed in this LightRAG instance?",
        mode="hybrid",
    )
    print("Query result:", result)

    # Optionally ingest a new multimodal document into the existing instance
    if file_path:
        print(f"\nIngesting new document: {file_path}")
        os.makedirs(output_dir, exist_ok=True)
        await rag.process_document_complete(
            file_path=file_path,
            output_dir=output_dir,
        )
        print("Document ingested.")


def main():
    parser = argparse.ArgumentParser(description="Load existing LightRAG and attach RAGAnything")
    parser.add_argument("--working_dir", "-w", default="./data/rag_storage", help="Existing LightRAG working dir")
    parser.add_argument("--file", "-f", default=None, help="Optional new document to ingest")
    parser.add_argument("--output", "-o", default="./output", help="Output directory for new document")
    args = parser.parse_args()

    asyncio.run(load_existing_lightrag(args.working_dir, args.file, args.output))


if __name__ == "__main__":
    main()
