"""
/calculate endpoint — runs the cited equation-solving engine over LightRAG.
"""
import sys
import os
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from lightrag.api.utils_api import get_combined_auth_dependency
from lightrag.base import QueryParam

# Add project root to path so calc/ is importable
_PROJECT_ROOT = Path(__file__).parent.parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from calc.config_loader import load_config
from calc.engine import solve, CalculationError
from calc.prompts import call_prompt_a_with_retry, call_prompt_b, call_prompt_clarify
from calc.symbols import sanitize_extraction


class CalculateRequest(BaseModel):
    query: str = Field(min_length=3, description="Structural engineering question")


class CalculateResponse(BaseModel):
    report: str
    error: str | None = None


def _validate_extraction(extraction: dict | None, config: dict) -> str | None:
    if extraction is None:
        return "LLM returned no parseable JSON"
    mode = extraction.get("calculation_mode", "")
    if mode in ("insufficient_context", "unsupported"):
        return f"LLM reported: {mode} — {extraction.get('equation', '')}"
    if mode not in config["calculation_modes"]:
        return f"Unknown calculation_mode: '{mode}'"
    for field in config["calculation_modes"][mode]["required_fields"]:
        if not extraction.get(field):
            return f"Missing required field '{field}' for mode '{mode}'"
    if not extraction.get("code_reference"):
        return "Missing code_reference — cannot cite equation"
    if not extraction.get("source_chunk"):
        return "Missing source_chunk — cannot cite source text"
    return None


def _merge_knowns(llm_known, llm_assumptions, config_assumptions, llm_symbols) -> dict:
    merged: dict = {}

    def _add(sym, value, unit, source):
        if not unit:
            unit = llm_symbols.get(sym, {}).get("unit", "dimensionless")
        merged[sym] = {"value": float(value), "unit": unit, "source": source}

    for sym, val in llm_assumptions.items():
        _add(sym, val, llm_symbols.get(sym, {}).get("unit", "dimensionless"), "LLM assumption")

    for sym, val_str in config_assumptions.items():
        parts = str(val_str).split()
        try:
            val = float(parts[0])
        except ValueError:
            continue  # ponytail: skip non-numeric config values (e.g. "tied", "spiral")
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

    return merged


def create_calculate_routes(rag, api_key: str | None = None) -> APIRouter:
    router = APIRouter(prefix="/calculate", tags=["calculate"])
    auth = get_combined_auth_dependency(api_key)
    config = load_config()
    llm_func = rag.llm_model_func

    @router.post("", response_model=CalculateResponse)
    async def calculate(request: CalculateRequest, _=Depends(auth)):
        # RAG retrieval
        try:
            rag_context = await rag.aquery(
                request.query,
                param=QueryParam(mode="hybrid", only_need_context=True),
            )
        except Exception as e:
            raise HTTPException(500, detail=f"RAG retrieval failed: {e}")

        # Prompt A with retry
        validate_fn = lambda ex: _validate_extraction(ex, config)
        extraction = await call_prompt_a_with_retry(
            llm_func, rag_context, request.query, config, validate_fn=validate_fn
        )

        err = _validate_extraction(extraction, config)
        if err:
            return CalculateResponse(report="", error=err)

        sanitize_extraction(extraction)
        element_type = extraction.get("element_type", "generic")
        element_config = config["element_configs"].get(element_type) or config["element_configs"]["generic"]

        merged_knowns = _merge_knowns(
            extraction.get("known", {}),
            extraction.get("assumptions", {}),
            element_config.get("assumptions", {}),
            extraction.get("symbols", {}),
        )

        try:
            result = solve(extraction, element_config, config, merged_knowns)
        except CalculationError as e:
            clarification = await call_prompt_clarify(llm_func, request.query, extraction, str(e))
            return CalculateResponse(report=clarification, error=None)

        report = await call_prompt_b(
            llm_func,
            python_results=result,
            code_reference=result["code_reference"],
            source_chunk=result["source_chunk"],
            equation=extraction.get("equation", ""),
            safety_disclaimer=config["safety_disclaimer"],
        )

        return CalculateResponse(report=report)

    return router
