#!/usr/bin/env python
"""
CLI for the cited equation-solving engine on top of LightRAG/RAGAnything.

Usage:
    python query_calculate.py
    python query_calculate.py --working_dir ./data/rag_storage
"""
import asyncio
import argparse
import json
import os
import logging
from functools import partial

from dotenv import load_dotenv

load_dotenv(dotenv_path=".env", override=False)

logging.basicConfig(
    level=logging.INFO,
    format="%(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)

# ── calc imports (only this file may import from calc/) ──────────────────────
from calc.config_loader import load_config
from calc.engine import solve, CalculationError
from calc.prompts import call_prompt_a_with_retry, call_prompt_b


# ── LightRAG / RAGAnything loader (copied from load_existing.py style) ────────

async def _build_rag(working_dir: str):
    from lightrag import LightRAG
    from lightrag.llm.openai import openai_complete_if_cache, openai_embed
    from lightrag.kg.shared_storage import initialize_pipeline_status
    from lightrag.utils import EmbeddingFunc
    from raganything import RAGAnything

    api_key = os.getenv("LLM_BINDING_API_KEY")
    base_url = os.getenv("LLM_BINDING_HOST")
    llm_model = os.getenv("LLM_MODEL", "gpt-5.4-nano")
    embedding_model = os.getenv("EMBEDDING_MODEL", "text-embedding-3-large")
    embedding_dim = int(os.getenv("EMBEDDING_DIM", "3072"))

    lightrag_instance = LightRAG(
        working_dir=working_dir,
        llm_model_func=lambda prompt, system_prompt=None, history_messages=[], **kwargs: (
            openai_complete_if_cache(
                llm_model, prompt,
                system_prompt=system_prompt,
                history_messages=history_messages,
                api_key=api_key,
                base_url=base_url,
                **kwargs,
            )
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

    rag = RAGAnything(lightrag=lightrag_instance)
    return rag, lightrag_instance.llm_model_func


# ── Orchestration ─────────────────────────────────────────────────────────────

def _validate_extraction(extraction: dict, config: dict) -> str | None:
    """Return an error string or None if valid."""
    if extraction is None:
        return "LLM returned no parseable JSON"

    mode = extraction.get("calculation_mode", "")
    if mode in ("insufficient_context", "unsupported"):
        return f"LLM reported: {mode} — {extraction.get('equation', '')}"

    if mode not in config["calculation_modes"]:
        return f"Unknown calculation_mode: '{mode}'"

    required_fields = config["calculation_modes"][mode]["required_fields"]
    for field in required_fields:
        if not extraction.get(field):
            return f"Missing required field '{field}' for mode '{mode}'"

    if not extraction.get("code_reference"):
        return "Missing code_reference — cannot cite equation"
    if not extraction.get("source_chunk"):
        return "Missing source_chunk — cannot cite source text"

    for pp in extraction.get("postprocessors", []):
        if pp not in config["postprocessors"]:
            return f"LLM requested unknown postprocessor '{pp}'"

    return None


def _merge_knowns(
    llm_known: dict,
    llm_assumptions: dict,
    config_assumptions: dict,
    user_overrides: dict,
    llm_symbols: dict,
) -> dict:
    """
    Merge values into a single knowns dict with source metadata.
    Priority: user_overrides > llm_known > config_assumptions > llm_assumptions
    """
    merged: dict = {}

    def _add(sym, value, unit, source):
        # unit from LLM symbols table if not specified
        if not unit:
            unit = llm_symbols.get(sym, {}).get("unit", "dimensionless")
        merged[sym] = {"value": float(value), "unit": unit, "source": source}

    for sym, val in llm_assumptions.items():
        _add(sym, val, llm_symbols.get(sym, {}).get("unit", "dimensionless"), "LLM assumption")

    for sym, val_str in config_assumptions.items():
        # config assumptions may be "0.65" or "25 MPa"
        parts = str(val_str).split()
        val = float(parts[0])
        unit = parts[1] if len(parts) > 1 else llm_symbols.get(sym, {}).get("unit", "dimensionless")
        merged[sym] = {"value": val, "unit": unit, "source": "config assumption"}

    for sym, info in llm_known.items():
        if isinstance(info, dict):
            val = info.get("value", info.get("magnitude", 0))
            unit = info.get("unit", llm_symbols.get(sym, {}).get("unit", "dimensionless"))
        else:
            val = info
            unit = llm_symbols.get(sym, {}).get("unit", "dimensionless")
        _add(sym, val, unit, "user-provided (LLM extracted)")

    for sym, info in user_overrides.items():
        _add(sym, info["value"], info.get("unit", ""), "user override")

    return merged


def _get_user_overrides(
    missing_symbols: list[str],
    input_symbols: list[str],
    config_assumptions: dict,
    llm_symbols: dict,
) -> dict:
    """
    Show approval prompt for missing input symbols; return user overrides.
    b, h and other candidate-only symbols are never shown as missing.
    """
    # Only prompt for input_symbols, not candidate/postprocessor-only symbols
    truly_missing = [s for s in missing_symbols if s in input_symbols]
    if not truly_missing:
        return {}

    print("\nThe following values are missing (press Enter to use default, or type a value):")
    overrides: dict = {}
    for sym in truly_missing:
        default_str = config_assumptions.get(sym, "")
        unit = llm_symbols.get(sym, {}).get("unit", "?")
        prompt_str = f"  {sym} [{unit}]"
        if default_str:
            prompt_str += f" (default: {default_str})"
        prompt_str += ": "
        raw = input(prompt_str).strip()
        if raw:
            try:
                overrides[sym] = {"value": float(raw), "unit": unit}
            except ValueError:
                print(f"  Invalid number, skipping '{sym}'")
    return overrides


async def _run_query(
    rag, llm_func, user_query: str, config: dict, working_dir: str,
    rag_context: str | None = None,
) -> str | None:
    """Returns rag_context so caller can reuse it. Returns None on fatal error."""
    # Step 4: RAG retrieval (skip if caller passed cached context)
    if rag_context is None:
        print("\nQuerying knowledge graph...")
        rag_context = await rag.aquery(user_query, mode="hybrid")

    # Steps 5-7: Prompt A with retry (retry on both parse and validation failure)
    print("Extracting calculation plan from LLM...")
    validate_fn = lambda ex: _validate_extraction(ex, config)
    extraction = await call_prompt_a_with_retry(
        llm_func, rag_context, user_query, config, validate_fn=validate_fn
    )

    err = _validate_extraction(extraction, config)
    if err:
        print(f"\nCannot calculate: {err}")
        print("Please rephrase your question or index more document pages.")
        return rag_context  # return context even on failure so loop can reuse it

    mode = extraction["calculation_mode"]
    element_type = extraction.get("element_type", "generic")
    llm_symbols: dict = extraction.get("symbols", {})

    # Step 9: look up element config
    element_config = config["element_configs"].get(element_type) or config["element_configs"]["generic"]

    # Step 10: find missing input symbols
    input_symbols: list[str] = element_config.get("input_symbols", list(llm_symbols.keys()))
    config_assumptions: dict = element_config.get("assumptions", {})
    llm_known: dict = extraction.get("known", {})
    llm_assumptions: dict = extraction.get("assumptions", {})

    all_provided = set(llm_known.keys()) | set(config_assumptions.keys()) | set(llm_assumptions.keys())
    missing = [s for s in input_symbols if s not in all_provided]

    # Step 10 continued: show approval prompt
    user_overrides = _get_user_overrides(missing, input_symbols, config_assumptions, llm_symbols)

    # Step 11: merge knowns
    merged_knowns = _merge_knowns(
        llm_known, llm_assumptions, config_assumptions, user_overrides, llm_symbols
    )

    # Step 12: call solver
    print("Solving...")
    try:
        result = solve(extraction, element_config, config, merged_knowns)
    except CalculationError as e:
        print(f"\nSolver error: {e}")
        print("Please rephrase your question.")
        return rag_context

    # Steps 14-16: Prompt B → report
    print("Formatting report...")
    report = await call_prompt_b(
        llm_func,
        python_results=result,
        code_reference=result["code_reference"],
        source_chunk=result["source_chunk"],
        equation=extraction.get("equation", ""),
        safety_disclaimer=config["safety_disclaimer"],
    )

    print("\n" + "=" * 70)
    print(report)
    print("=" * 70)
    return rag_context


async def main(working_dir: str) -> None:
    print("Loading config...")
    config = load_config()

    print("Connecting to RAG storage...")
    rag, llm_func = await _build_rag(working_dir)

    try:
        while True:
            print()
            user_query = input("Enter your structural engineering question (or 'quit'): ").strip()
            if user_query.lower() in ("quit", "exit", "q"):
                break
            if not user_query:
                continue

            cached_context = await _run_query(rag, llm_func, user_query, config, working_dir)

            # Step 17: reuse same RAG context, only re-prompt for values
            while True:
                again = input("\nRun with different values? (y/n): ").strip().lower()
                if again != "y":
                    break
                await _run_query(rag, llm_func, user_query, config, working_dir,
                                 rag_context=cached_context)
    finally:
        from lightrag import LightRAG
        # finalize storages if accessible
        try:
            await rag.lightrag.finalize_storages()
        except Exception:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Cited equation-solving engine over LightRAG")
    parser.add_argument(
        "--working_dir", "-w",
        default="./data/rag_storage",
        help="LightRAG working directory",
    )
    args = parser.parse_args()
    asyncio.run(main(args.working_dir))
