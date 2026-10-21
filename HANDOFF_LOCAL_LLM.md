# Handoff: Local offline RAG setup (LightRAG + LM Studio)

## Target machine spec
AMD Threadripper PRO 5945WX (12c/24t), 64GB RAM, RTX 2000 Ada 16GB VRAM, Windows 11.
(Previous machine: Core Ultra 9 185H laptop, 64GB RAM, only 8GB VRAM — that's why it was slow.)

## Goal
Run LightRAG fully offline/free using LM Studio as the local model server (OpenAI-compatible API on `localhost:1234/v1`) instead of paid cloud APIs (Gemini/OpenAI), for both parsing/extraction and query.

## What failed on the old machine (root cause, not a bug in our config)
- Entity extraction sometimes had to process chunks containing **dense reference tables** (e.g. a 50-row table of building codes/standards) or **embedded drawing/image references**.
- Extracting structured entities+relationships from a dense table produces a huge output (thousands of tokens).
- With only 8GB VRAM, the 30B model ran mostly on CPU → generation was extremely slow (single chunks took 30+ minutes, some longer).
- **Critical gotcha**: LightRAG only commits a document's entities/relationships to the permanent knowledge graph after the *entire* document finishes. If one chunk times out, the WHOLE document is marked "failed" and **nothing is saved** — hours of compute can be lost on a single slow chunk.
- With the new machine's 16GB VRAM + better CPU, this should mostly disappear (more of the model fits on GPU, way faster token generation), but keep the long timeout anyway as a safety net (see config below).

## Models to download in LM Studio (via Explore tab)
1. **Chat / extraction model**: `Qwen3 Coder 30B A3B Instruct` (GGUF, Q4_K_M) — same as before. It's MoE (only ~3B active params/token) so it's fast even though the file is ~18.6GB; with 16GB VRAM most/all of it should fit now, much faster than the old 8GB-VRAM box.
   - Alternative if you want a faster/lighter option instead: `Qwen2.5-14B-Instruct` (GGUF Q4_K_M, ~9GB) — dense model, fits **fully** in 16GB VRAM with room to spare, likely faster wall-clock throughput than the 30B MoE on CPU-limited hardware, slightly less capable reasoning.
2. **Vision model** (for analyzing embedded drawings/tables/images): `Qwen2.5-VL-7B-Instruct` (GGUF, Q4_K_M, ~6GB). Do NOT reuse the chat/coder model for vision — it has no vision support and silently misbehaves on image inputs (this caused real problems on the old machine).
3. **Embedding model**: `nomic-embed-text-v1.5` (GGUF, ~84MB). Tiny, no alternative needed.

## LM Studio setup steps
1. Download all 3 models above (Explore tab, search each name, download the GGUF Q4_K_M variant).
2. Go to **Developer tab** → Local Model API:
   - Local API server: **Running**, port `1234` (default, `http://localhost:1234/v1`).
   - **Turn OFF "Just-in-time model loading"** — must manually load and keep all 3 models resident at once (JIT caused model-swap thrashing and request failures last time).
3. Load all 3 models manually with the `lms` CLI (bundled at `%USERPROFILE%\.lmstudio\bin\lms.exe`, or wherever this app installs it — search for `lms.exe` if path differs):
   ```
   lms load qwen3-coder-30b-a3b-instruct --context-length 32768 --gpu max -y
   lms load qwen2.5-vl-7b-instruct --gpu max -y
   lms load text-embedding-nomic-embed-text-v1.5 -y
   ```
   (Run `lms ls` first to get exact model keys as downloaded — they may differ slightly, e.g. `@q4_k_m` suffix.)
4. For the chat model, open its **Model Default Configuration** (Library → wrench icon next to it):
   - **Uncheck "Reasoning Budget"** (or set to 0) — thinking/CoT mode massively slows down entity extraction, which doesn't need it.
   - Under **Memory**: **turn OFF "Unified KV Cache"** (experimental flag) — it caused hangs/crashes after the first few requests on the old machine.
5. Verify all 3 loaded: `curl http://localhost:1234/v1/models` should list all three, and `lms ps` should show them all as loaded (not idle-unloaded).

## LightRAG `.env` changes (copy these into the project's `.env`)
```
LLM_BINDING=openai
LLM_BINDING_HOST=http://localhost:1234/v1
LLM_BINDING_API_KEY=lm-studio
LLM_MODEL=qwen3-coder-30b-a3b-instruct
VISION_MODEL=qwen2.5-vl-7b-instruct

QUERY_LLM_BINDING_API_KEY=lm-studio
QUERY_LLM_BINDING_HOST=http://localhost:1234/v1
QUERY_LLM_BINDING=openai
QUERY_LLM_MODEL=qwen3-coder-30b-a3b-instruct

EMBEDDING_BINDING=openai
EMBEDDING_BINDING_HOST=http://localhost:1234/v1
EMBEDDING_BINDING_API_KEY=lm-studio
EMBEDDING_MODEL=text-embedding-nomic-embed-text-v1.5   # or with @q4_k_m suffix — check `lms ls` / /v1/models for exact id
EMBEDDING_DIM=768
EMBEDDING_TOKEN_LIMIT=8192

ENTITY_EXTRACTION_USE_JSON=false   # LM Studio's OpenAI-compat server rejects response_format=json_object; must be false
LLM_TIMEOUT=1800                   # generous — worker timeout becomes LLM_TIMEOUT*2 = 3600s per chunk, covers dense-table chunks
MAX_ASYNC_LLM=2
KEYWORD_MAX_ASYNC_LLM=2
QUERY_MAX_ASYNC_LLM=2
MAX_PARALLEL_INSERT=1
```
Also apply the same 4 role overrides in `role_query_models.env` (ADMIN, ADMIN_GUEST, ENGINEER, GUEST) — same openai binding / host / model / key as above, replacing whatever cloud provider they currently point to.

**Important — embedding dimension mismatch**: if there's existing indexed data using OpenAI embeddings (3072-dim), it is NOT compatible with nomic's 768-dim vectors. Either wipe `data/rag_storage` and re-ingest everything fresh, or use a separate `--working-dir` for the local-only knowledge base (that's what we did: `data/rag_storage_dbr` + `--input-dir ./inputs_dbr`, kept the old cloud-embedded storage untouched).

## Starting the backend (adjust paths for the new machine)
```
cd <project-dir>
PYTHONUTF8=1 PYTHONIOENCODING=utf-8 ./.venv/Scripts/python.exe -m lightrag.api.lightrag_server --host 0.0.0.0 --port 9622 --working-dir "./data/rag_storage_dbr" --input-dir "./inputs_dbr"
```
Then trigger ingestion via API (needs the bootstrap admin login token first):
```
POST /login  (form: username=admin&password=<BOOTSTRAP_ADMIN_PASSWORD from .env>)
POST /documents/scan   (with Authorization: Bearer <token>)
```
Poll `GET /documents/pipeline_status` (needs same bearer token) to watch progress; check `GET /documents` for per-doc status (`failed`/`processed`/`processing`).

## What to test once ingestion completes
1. Confirm `data/rag_storage_dbr/vdb_entities.json`, `vdb_relationships.json`, and `graph_chunk_entity_relation.graphml` are non-empty (this is where we got burned last time — check this before assuming success).
2. Run a real query through `/query` or the WebUI and check: response latency, answer quality, whether retrieval pulls relevant chunks.
3. If a doc still fails on a timeout, check `GET /documents` for its `error_msg` and `chunks_count` to see which chunk — dense tables/many embedded images are the known slow case.

## Docs being ingested (source: `resources/DBR/`)
5 project reports, copied with `[ProjectName]` prefix into `inputs_dbr/`:
- Citizen School (PDF)
- Gurugram (PDF)
- H-Villas (PDF)
- DMC (DOCX, has ~70 embedded images/drawings — heaviest doc)
- DHC Iconic Tower (DOCX, has a parsing quirk — see below)

**DHC Iconic Tower caveat**: on the old machine, chunking this specific docx deadlocked (zero CPU, never progressed) — its parsed sidecar folder was missing a `drawings.json` file that other docs' sidecars had, suspected cause. We excluded it and it was never successfully tested. Worth retrying fresh on the new machine (delete any stale `.parsed` sidecar for it first to force a clean re-parse), but don't be surprised if it needs separate debugging.
