#!/usr/bin/env python
"""One-off: inject a real 'Project' entity per project tag into the knowledge graph.

Project tags currently live only in file_path metadata ("[ProjectName] doc.pdf"),
invisible to the LLM entity extractor which only ever sees document text. This
creates first-class Project nodes so graph queries can actually find them.
"""

import asyncio
import json
import os
from functools import partial

from dotenv import load_dotenv
from lightrag import LightRAG
from lightrag.kg.shared_storage import initialize_pipeline_status
from lightrag.llm.openai import openai_embed
from lightrag.llm.gemini import gemini_complete_if_cache
from lightrag.utils import EmbeddingFunc

load_dotenv(os.path.join(os.path.dirname(__file__), ".env"))

WORKING_DIR = "./data/rag_storage"


def build_project_doc_map():
    with open(os.path.join(WORKING_DIR, "kv_store_doc_status.json"), encoding="utf-8") as f:
        doc_status = json.load(f)
    projects = {}
    for v in doc_status.values():
        fp = v.get("file_path", "")
        if fp.startswith("["):
            name = fp.split("]")[0][1:]
            doc_name = fp.split("]", 1)[1].strip()
            projects.setdefault(name, []).append(doc_name)
    return projects


async def main():
    llm_model = os.getenv("LLM_MODEL", "gemini-3.5-flash")
    llm_api_key = os.getenv("LLM_BINDING_API_KEY")

    async def llm_model_func(prompt, system_prompt=None, history_messages=[], **kwargs):
        return await gemini_complete_if_cache(
            llm_model, prompt, system_prompt=system_prompt,
            history_messages=history_messages, api_key=llm_api_key, **kwargs,
        )

    embedding_dim = int(os.getenv("EMBEDDING_DIM", "3072"))
    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    embedding_func = EmbeddingFunc(
        embedding_dim=embedding_dim,
        max_token_size=8192,
        func=partial(
            openai_embed.func,
            model=embedding_model,
            api_key=os.getenv("EMBEDDING_BINDING_API_KEY"),
            base_url=os.getenv("EMBEDDING_BINDING_HOST"),
        ),
    )

    rag = LightRAG(
        working_dir=WORKING_DIR,
        llm_model_func=llm_model_func,
        embedding_func=embedding_func,
    )
    await rag.initialize_storages()
    await initialize_pipeline_status()

    projects = build_project_doc_map()
    print("Projects found:", projects)

    chunks = []
    entities = []
    relationships = []

    for name, docs in projects.items():
        source_id = f"chunk-project-meta-{name.lower().replace(' ', '-')}"
        content = (
            f"Project: {name}\n"
            f"This project has {len(docs)} document(s) in the knowledge base: "
            + ", ".join(docs)
        )
        chunks.append({
            "content": content,
            "source_id": source_id,
            "file_path": f"[{name}] project-meta",
            "chunk_order_index": 0,
        })
        entities.append({
            "entity_name": name,
            "entity_type": "Project",
            "description": f"Engineering project '{name}' with {len(docs)} structural design document(s) in the RAG knowledge base.",
            "source_id": source_id,
            "file_path": f"[{name}] project-meta",
        })

    custom_kg = {"chunks": chunks, "entities": entities, "relationships": relationships}
    await rag.ainsert_custom_kg(custom_kg, full_doc_id="project-meta-index")

    print(f"Injected {len(entities)} Project entities.")
    await rag.finalize_storages()


if __name__ == "__main__":
    asyncio.run(main())
