from __future__ import annotations

import os
import re
from dataclasses import dataclass
from collections.abc import Callable
from typing import Any

from lightrag.ai_call_trace import count_ai_calls
from lightrag.base import DocStatus
from lightrag.utils import logger

DEFAULT_USER_ROLES = ("admin", "engineer", "guest", "admin_guest")


def _env_name(role: str, suffix: str) -> str:
    normalized = role.upper().replace("-", "_")
    return f"USERROLE_{normalized}_{suffix}"


def _env_value(role: str, suffix: str) -> str | None:
    value = os.getenv(_env_name(role, suffix))
    if value is None:
        return None
    value = value.strip()
    return value or None


def _env_float(role: str, suffix: str) -> float | None:
    value = _env_value(role, suffix)
    if value is None:
        return None
    return float(value)


def _env_int(role: str, suffix: str) -> int | None:
    value = _env_value(role, suffix)
    if value is None:
        return None
    return int(value)


def user_role_llm_override_meta(role: str) -> dict[str, Any] | None:
    meta: dict[str, Any] = {}
    field_map = {
        "binding": "LLM_BINDING",
        "model": "LLM_MODEL",
        "host": "LLM_BINDING_HOST",
        "api_key": "LLM_BINDING_API_KEY",
    }
    for key, suffix in field_map.items():
        value = _env_value(role, suffix)
        if value is not None:
            meta[key] = value

    timeout = _env_float(role, "LLM_TIMEOUT")
    if timeout is not None:
        meta["timeout"] = timeout

    max_async = _env_int(role, "LLM_MAX_ASYNC")
    if max_async is not None:
        meta["max_async"] = max_async

    return meta or None


def build_user_role_llm_funcs(
    role_llm_builder: Callable[[str, dict[str, Any]], Callable[..., Any]],
    roles: tuple[str, ...] = DEFAULT_USER_ROLES,
) -> dict[str, Callable[..., Any]]:
    funcs: dict[str, Callable[..., Any]] = {}
    for role in roles:
        meta = user_role_llm_override_meta(role)
        if not meta:
            continue
        funcs[role.lower()] = count_ai_calls("query", role_llm_builder(role, meta))
        logger.info(
            "Configured user-role LLM route for role '%s' (binding=%s, model=%s)",
            role,
            meta.get("binding", "<default>"),
            meta.get("model", "<default>"),
        )
    return funcs


def resolve_user_role(token_info: dict[str, Any] | None) -> str | None:
    if not token_info:
        return None
    role = token_info.get("role")
    if not isinstance(role, str) or not role.strip():
        return None
    return role.strip().lower()


def resolve_user_role_llm_func(
    rag: Any, token_info: dict[str, Any] | None
) -> Callable[..., Any] | None:
    role = resolve_user_role(token_info)
    if not role:
        return None
    funcs = getattr(rag, "user_role_llm_funcs", {}) or {}
    return funcs.get(role)


def resolve_user_role_calc_llm_func(
    rag: Any, token_info: dict[str, Any] | None
) -> Callable[..., Any]:
    return resolve_user_role_llm_func(rag, token_info) or rag.llm_model_func


def resolve_user_role_parser_engine(token_info: dict[str, Any] | None) -> str | None:
    role = resolve_user_role(token_info)
    if not role:
        return None
    return _env_value(role, "PARSER")


def configured_user_role_parser_engines(
    roles: tuple[str, ...] = DEFAULT_USER_ROLES,
) -> set[str]:
    engines: set[str] = set()
    for role in roles:
        engine = _env_value(role, "PARSER")
        if engine:
            engines.add(engine)
    return engines


def normalize_parser_engine_name(engine: str) -> str:
    normalized = re.sub(r"[^a-zA-Z0-9_]", "_", engine.strip().lower())
    return normalized.strip("_")


def parser_variant_workspace(base_workspace: str | None, parser_engine: str) -> str:
    base = (base_workspace or "default").strip() or "default"
    engine = normalize_parser_engine_name(parser_engine)
    return f"{base}__parser_{engine}"


@dataclass(frozen=True)
class ParserVariantSelection:
    rag: Any
    metadata: dict[str, Any]


def select_parser_variant_rag(rag: Any, token_info: dict[str, Any] | None) -> Any:
    return select_parser_variant_rag_with_metadata(rag, token_info).rag


async def _processed_doc_count(rag: Any) -> int | None:
    getter = getattr(rag, "get_docs_by_status", None)
    if getter is None:
        return None
    try:
        docs = await getter(DocStatus.PROCESSED)
    except Exception as exc:
        logger.warning(
            "Unable to inspect processed docs for parser variant workspace %s: %s",
            getattr(rag, "workspace", ""),
            exc,
        )
        return None
    return len(docs or {})


async def select_parser_variant_rag_for_query(
    rag: Any, token_info: dict[str, Any] | None
) -> ParserVariantSelection:
    base = select_parser_variant_rag_with_metadata(rag, token_info)
    metadata = dict(base.metadata)

    if not metadata.get("preferred_parser_engine"):
        return base

    preferred_count = await _processed_doc_count(base.rag)
    metadata["preferred_processed_docs"] = preferred_count

    if preferred_count not in (0,):
        return ParserVariantSelection(base.rag, metadata)

    variants = getattr(rag, "parser_variant_rags", {}) or {}
    for engine, variant_rag in variants.items():
        normalized_engine = normalize_parser_engine_name(engine)
        if normalized_engine == metadata.get("selected_parser_engine"):
            continue
        count = await _processed_doc_count(variant_rag)
        if count and count > 0:
            metadata.update(
                {
                    "selected_parser_engine": normalized_engine,
                    "selected_workspace": getattr(variant_rag, "workspace", ""),
                    "fallback": True,
                    "fallback_reason": "preferred_variant_has_no_processed_docs",
                    "fallback_processed_docs": count,
                }
            )
            return ParserVariantSelection(variant_rag, metadata)

    primary_count = await _processed_doc_count(rag)
    if primary_count and primary_count > 0:
        metadata.update(
            {
                "selected_parser_engine": "legacy",
                "selected_workspace": getattr(rag, "workspace", ""),
                "fallback": True,
                "fallback_reason": "preferred_variant_has_no_processed_docs",
                "fallback_processed_docs": primary_count,
            }
        )
        return ParserVariantSelection(rag, metadata)

    metadata["fallback"] = False
    metadata["fallback_reason"] = "no_processed_docs_available"
    return ParserVariantSelection(base.rag, metadata)


def select_parser_variant_rag_with_metadata(
    rag: Any, token_info: dict[str, Any] | None
) -> ParserVariantSelection:
    parser_engine = resolve_user_role_parser_engine(token_info)
    if not parser_engine:
        return ParserVariantSelection(
            rag,
            {
                "role": resolve_user_role(token_info),
                "preferred_parser_engine": None,
                "selected_parser_engine": "default",
                "selected_workspace": getattr(rag, "workspace", ""),
                "fallback": False,
            },
        )
    variants = getattr(rag, "parser_variant_rags", {}) or {}
    normalized_engine = normalize_parser_engine_name(parser_engine)
    variant = variants.get(normalized_engine)
    if variant is None:
        return ParserVariantSelection(
            rag,
            {
                "role": resolve_user_role(token_info),
                "preferred_parser_engine": normalized_engine,
                "selected_parser_engine": "legacy",
                "selected_workspace": getattr(rag, "workspace", ""),
                "fallback": True,
                "fallback_reason": "preferred_variant_not_configured",
            },
        )
    return ParserVariantSelection(
        variant,
        {
            "role": resolve_user_role(token_info),
            "preferred_parser_engine": normalized_engine,
            "selected_parser_engine": normalized_engine,
            "selected_workspace": getattr(variant, "workspace", ""),
            "fallback": False,
        },
    )
