#!/usr/bin/env python
"""
Direct multimodal content processing with RAGAnything.

Processes images and tables directly using modal processors,
without going through the full document parsing pipeline.

Query options reference (examples 4 & 5):
    # Pure text queries
    result = await rag.aquery("question", mode="hybrid")   # hybrid / local / global / naive
    result = rag.query("question", mode="hybrid")           # synchronous version

    # VLM enhanced queries (auto-enabled when vision_model_func is provided)
    result = await rag.aquery("question", mode="hybrid", vlm_enhanced=True)
    result = await rag.aquery("question", mode="hybrid", vlm_enhanced=False)

    # Multimodal queries with inline content
    result = await rag.aquery_with_multimodal(
        "question",
        multimodal_content=[{"type": "table", "table_data": "...", "table_caption": "..."}],
        mode="hybrid",
    )
    result = await rag.aquery_with_multimodal(
        "question",
        multimodal_content=[{"type": "equation", "latex": "...", "equation_caption": "..."}],
        mode="hybrid",
    )

    # Custom modal processor skeleton (example 4)
    from raganything.modalprocessors import GenericModalProcessor
    class CustomModalProcessor(GenericModalProcessor):
        async def process_multimodal_content(self, modal_content, content_type, file_path, entity_name):
            enhanced_description = await self.analyze_custom_content(modal_content)
            entity_info = self.create_custom_entity(enhanced_description, entity_name)
            return await self._create_entity_and_chunk(enhanced_description, entity_info, file_path)
"""

import asyncio
import os
from functools import partial

from dotenv import load_dotenv
from lightrag import LightRAG
from lightrag.llm.openai import openai_complete_if_cache, openai_embed
from lightrag.utils import EmbeddingFunc
from raganything.modalprocessors import ImageModalProcessor, TableModalProcessor

load_dotenv(dotenv_path=".env", override=False)


async def process_multimodal_content():
    api_key = os.getenv("LLM_BINDING_API_KEY")
    base_url = os.getenv("LLM_BINDING_HOST")

    rag = LightRAG(
        working_dir="./data/rag_storage",
        llm_model_func=lambda prompt, system_prompt=None, history_messages=[], **kwargs: openai_complete_if_cache(
            "gpt-5.4-nano",
            prompt,
            system_prompt=system_prompt,
            history_messages=history_messages,
            api_key=api_key,
            base_url=base_url,
            **kwargs,
        ),
        embedding_func=EmbeddingFunc(
            embedding_dim=3072,
            max_token_size=8192,
            func=partial(
                openai_embed.func,
                model="text-embedding-3-large",
                api_key=api_key,
                base_url=base_url,
            ),
        ),
    )
    await rag.initialize_storages()

    # --- Image processor ---
    image_processor = ImageModalProcessor(
        lightrag=rag,
        modal_caption_func=lambda prompt, system_prompt=None, history_messages=[], image_data=None, **kwargs: (
            openai_complete_if_cache(
                "gpt-5.4-nano",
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
            if image_data
            else openai_complete_if_cache(
                "gpt-5.4-nano",
                prompt,
                system_prompt=system_prompt,
                history_messages=history_messages,
                api_key=api_key,
                base_url=base_url,
                **kwargs,
            )
        ),
    )

    image_content = {
        "img_path": "path/to/image.jpg",
        "image_caption": ["Figure 1: Experimental results"],
        "image_footnote": ["Data collected in 2024"],
    }

    description, entity_info = await image_processor.process_multimodal_content(
        modal_content=image_content,
        content_type="image",
        file_path="research_paper.pdf",
        entity_name="Experimental Results Figure",
    )
    print("Image description:", description)

    # --- Table processor ---
    table_processor = TableModalProcessor(
        lightrag=rag,
        modal_caption_func=lambda prompt, system_prompt=None, history_messages=[], **kwargs: openai_complete_if_cache(
            "gpt-5.4-nano",
            prompt,
            system_prompt=system_prompt,
            history_messages=history_messages,
            api_key=api_key,
            base_url=base_url,
            **kwargs,
        ),
    )

    table_content = {
        "table_body": """
        | Method      | Accuracy | F1-Score |
        |-------------|----------|----------|
        | RAGAnything | 95.2%    | 0.94     |
        | Baseline    | 87.3%    | 0.85     |
        """,
        "table_caption": ["Performance Comparison"],
        "table_footnote": ["Results on test dataset"],
    }

    description, entity_info = await table_processor.process_multimodal_content(
        modal_content=table_content,
        content_type="table",
        file_path="research_paper.pdf",
        entity_name="Performance Results Table",
    )
    print("Table description:", description)


if __name__ == "__main__":
    asyncio.run(process_multimodal_content())
