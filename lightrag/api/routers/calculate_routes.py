"""
/calculate endpoint — runs the cited equation-solving engine over LightRAG.
"""
import sys
import os
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from lightrag.ai_call_trace import count_ai_calls, stage, start_trace
from lightrag.api.utils_api import get_combined_auth_dependency
from lightrag.api.user_roles import (
    resolve_user_role_calc_llm_func,
    resolve_user_role_llm_func,
    select_parser_variant_rag_for_query,
)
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
    metadata: dict | None = None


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

    @router.post("", response_model=CalculateResponse)
    async def calculate(request: CalculateRequest, token_info=Depends(auth)):
        with start_trace("calculate"):
            return await _calculate(request, token_info)

    async def _calculate(request: CalculateRequest, token_info) -> CalculateResponse:
        selection = await select_parser_variant_rag_for_query(rag, token_info)
        query_rag = selection.rag
        llm_func = resolve_user_role_calc_llm_func(rag, token_info)
        if llm_func is rag.llm_model_func:
            # User-role funcs are already counted; the base func is not.
            llm_func = count_ai_calls("calc", llm_func)
        # RAG retrieval
        try:
            param = QueryParam(mode="hybrid", only_need_context=True)
            role_query_llm = resolve_user_role_llm_func(rag, token_info)
            with stage("retrieval"):
                if role_query_llm is None:
                    rag_result = await query_rag.aquery_llm(
                        request.query, param=param
                    )
                else:
                    rag_result = await query_rag.aquery_llm(
                        request.query,
                        param=param,
                        query_llm_func=role_query_llm,
                    )
            rag_context = rag_result.get("llm_response", {}).get("content", "")
        except Exception as e:
            raise HTTPException(500, detail=f"RAG retrieval failed: {e}")

        # Prompt A with retry
        validate_fn = lambda ex: _validate_extraction(ex, config)
        with stage("plan"):
            extraction = await call_prompt_a_with_retry(
                llm_func, rag_context, request.query, config, validate_fn=validate_fn
            )

        err = _validate_extraction(extraction, config)
        if err:
            return CalculateResponse(
                report="",
                error=err,
                metadata={"parser_variant": selection.metadata},
            )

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
            with stage("solve"):
                result = solve(extraction, element_config, config, merged_knowns)
        except CalculationError as e:
            with stage("clarify"):
                clarification = await call_prompt_clarify(
                    llm_func, request.query, extraction, str(e)
                )
            return CalculateResponse(
                report=clarification,
                error=None,
                metadata={"parser_variant": selection.metadata},
            )

        with stage("report"):
            report = await call_prompt_b(
                llm_func,
                python_results=result,
                code_reference=result["code_reference"],
                source_chunk=result["source_chunk"],
                equation=extraction.get("equation", ""),
                safety_disclaimer=config["safety_disclaimer"],
            )

        return CalculateResponse(
            report=report,
            metadata={"parser_variant": selection.metadata},
        )

    return router
