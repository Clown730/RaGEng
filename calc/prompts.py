"""Prompt A (extraction) and Prompt B (formatting) with async LLM calls."""
import json
import re
import logging

logger = logging.getLogger(__name__)

_PROMPT_A_SYSTEM = """\
You are a structural engineering assistant. Extract a calculation plan as JSON only.
No explanation. No markdown. Raw JSON only."""

_PROMPT_A_USER_TEMPLATE = """\
Code/standard context retrieved:
{rag_context}

User question:
{user_query}

Extract this exact JSON structure:
{{
  "element_type": "", "calculation_mode": "",
  "symbols": {{ "SYMBOL_NAME": {{"description": "", "unit": ""}} }},
  "equation": "", "sympy_expr": "", "capacity_expr": "",
  "demand_symbol": "", "unknown_symbol": "",
  "known": {{}}, "missing": [], "assumptions": {{}},
  "derived_formulas": {{}}, "postprocessors": [],
  "code_reference": "", "source_chunk": ""
}}

Rules:
- calculation_mode must be one of: {available_modes}, insufficient_context, unsupported
- symbols must list every variable used in any expression, with units
- sympy_expr must equal zero when rearranged; use only symbols defined in symbols
- sympy_expr must NOT reference derived symbols (e.g. Ast); expand them inline (e.g. use rho*Ag, not Ast)
- For solve_unknown: capacity_expr and demand_symbol may be empty
- For capacity_check / member_preliminary_sizing: capacity_expr and demand_symbol required
- unknown_symbol is the symbol to solve for
- code_reference: exact clause/section from retrieved context
- source_chunk: exact quoted text from retrieved context
- If code_reference or source_chunk not found, set calculation_mode to "insufficient_context"
- postprocessors must only contain values from: {available_postprocessors}
- Only list postprocessors actually needed for THIS question. Leave empty for a plain solve.
  (empty -> engine applies the mode default)
- units must be valid engineering units (kN, MPa, mm, mm2, kN*m, dimensionless, etc.)"""

_PROMPT_B_SYSTEM = """\
You are a structural engineer. Format this calculation result as a professional report.
Use the exact numbers provided. Do not compute, alter, round, or invent any numbers.
If a postprocessor result is marked "skipped", state it was not applicable. Do not fabricate it."""

_PROMPT_B_USER_TEMPLATE = """\
Calculation data:
{python_computed_results}

Include:
1. Given values with units — mark each USER-PROVIDED or ASSUMED
2. Code reference: {code_reference}
3. Source text (exact quote): {source_chunk}
4. Exact equation: {equation}
5. Step-by-step numeric substitution with units
6. Postprocessor results if present; skipped ones noted as not applicable
7. Known limitations"""


def build_prompt_a(rag_context: str, user_query: str, config: dict) -> tuple[str, str]:
    available_modes = ", ".join(config["calculation_modes"].keys())
    available_postprocessors = ", ".join(config["postprocessors"].keys())
    system = _PROMPT_A_SYSTEM
    user = _PROMPT_A_USER_TEMPLATE.format(
        rag_context=rag_context,
        user_query=user_query,
        available_modes=available_modes,
        available_postprocessors=available_postprocessors,
    )
    return system, user


def build_prompt_b(
    python_results: dict,
    code_reference: str,
    source_chunk: str,
    equation: str,
) -> tuple[str, str]:
    system = _PROMPT_B_SYSTEM
    user = _PROMPT_B_USER_TEMPLATE.format(
        python_computed_results=json.dumps(python_results, indent=2, ensure_ascii=False),
        code_reference=code_reference,
        source_chunk=source_chunk,
        equation=equation,
    )
    return system, user


async def call_prompt_a(llm_func, rag_context: str, user_query: str, config: dict) -> dict | None:
    """Call Prompt A once. Returns parsed dict or None on failure."""
    system, user = build_prompt_a(rag_context, user_query, config)
    try:
        response = await llm_func(user, system_prompt=system)
        return _parse_json_response(response)
    except Exception as e:
        logger.error("Prompt A LLM call failed: %s", e)
        return None


async def call_prompt_a_with_retry(
    llm_func, rag_context: str, user_query: str, config: dict,
    validate_fn=None,
) -> dict | None:
    """One attempt + one retry on parse failure OR validation failure. Returns dict or None."""
    result = await call_prompt_a(llm_func, rag_context, user_query, config)
    needs_retry = result is None or (validate_fn is not None and validate_fn(result) is not None)
    if needs_retry:
        reason = "parse failed" if result is None else "validation failed"
        logger.info("Prompt A %s — retrying once", reason)
        result = await call_prompt_a(llm_func, rag_context, user_query, config)
    return result


async def call_prompt_b(
    llm_func,
    python_results: dict,
    code_reference: str,
    source_chunk: str,
    equation: str,
    safety_disclaimer: str,
) -> str:
    """Call Prompt B and append safety disclaimer."""
    system, user = build_prompt_b(python_results, code_reference, source_chunk, equation)
    try:
        report = await llm_func(user, system_prompt=system)
    except Exception as e:
        logger.error("Prompt B LLM call failed: %s", e)
        report = "(Report generation failed — see raw calculation data above.)"
    return report + "\n\n---\n" + safety_disclaimer


_PROMPT_CLARIFY_SYSTEM = """\
You are a structural engineering assistant. A calculation could not complete.
Ask the user — in plain conversational English — for the specific values needed.
List only what is actually missing or ambiguous. Be concise (3-6 lines max). No JSON."""

_PROMPT_CLARIFY_USER_TEMPLATE = """\
User question: {user_query}
Calculation mode attempted: {mode}
Symbols already known: {known}
Symbols flagged missing by LLM: {missing}
Solver error: {error}

Write a short message asking the user to supply the missing information."""


async def call_prompt_clarify(
    llm_func,
    user_query: str,
    extraction: dict | None,
    error: str,
) -> str:
    """Generate a clarification request when the solver fails."""
    mode = extraction.get("calculation_mode", "unknown") if extraction else "unknown"
    known = list((extraction or {}).get("known", {}).keys())
    missing = (extraction or {}).get("missing", [])
    user = _PROMPT_CLARIFY_USER_TEMPLATE.format(
        user_query=user_query,
        mode=mode,
        known=known or "none",
        missing=missing or "none",
        error=error,
    )
    try:
        return await llm_func(user, system_prompt=_PROMPT_CLARIFY_SYSTEM)
    except Exception:
        return f"Could not complete the calculation ({error}). Please provide more specific values such as concrete strength, steel ratio, or load type."


def _parse_json_response(response: str) -> dict | None:
    """Strip markdown fences and parse JSON."""
    text = response.strip()
    # Remove ```json ... ``` or ``` ... ``` fences
    text = re.sub(r"^```(?:json)?\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s*```$", "", text, flags=re.MULTILINE)
    text = text.strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError as e:
        logger.error("JSON parse failed: %s\nResponse was: %s", e, response[:500])
        return None
