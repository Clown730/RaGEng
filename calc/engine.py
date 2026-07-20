"""Core solver: validate extraction, solve, dispatch postprocessors."""
import sympy
import logging
from .units import normalize_value, infer_output_unit
from .symbols import validate_name, build_whitelist, check_free_symbols
from .parsing import safe_sympify
from .postprocessors.registry import REGISTRY

logger = logging.getLogger(__name__)


class CalculationError(Exception):
    pass


def solve(
    extraction: dict,
    element_config: dict,
    config: dict,
    merged_knowns: dict,
) -> dict:
    """
    Run the full calculation pipeline.

    merged_knowns: {"SYM": {"value": ..., "unit": ..., "source": ...}}

    Returns:
    {
        "solved":                {"SYM": {"value", "unit"}},
        "post_solve_derived":    {"SYM": {"value", "unit"}},
        "postprocessor_results": {"name": result_dict},
        "inputs_used":           {"SYM": {"value", "unit", "source"}},
        "code_reference":        str,
        "source_chunk":          str,
    }
    """
    mode = extraction["calculation_mode"]
    mode_cfg = config["calculation_modes"][mode]
    unit_dimension_map = config["unit_dimension_map"]
    allowed_builtins = config["allowed_sympy_builtins"]
    symbol_regex = config["symbol_name_regex"]

    # Step 2: validate LLM symbol names
    llm_symbols: dict = extraction.get("symbols", {})
    for name in llm_symbols:
        if not validate_name(name, symbol_regex):
            raise CalculationError(f"Invalid symbol name from LLM: '{name}'")

    whitelist = build_whitelist(llm_symbols, element_config, allowed_builtins)

    # Step 4: normalize all known values to canonical units
    inputs_used: dict = {}
    for sym, info in merged_knowns.items():
        orig_val = float(info["value"])
        orig_unit = info.get("unit", "dimensionless")
        norm_val, norm_unit = normalize_value(orig_val, orig_unit, unit_dimension_map)
        inputs_used[sym] = {
            "value": norm_val,
            "unit": norm_unit,
            "original_value": orig_val,   # for display in Prompt B
            "original_unit": orig_unit,   # for display in Prompt B
            "source": info.get("source", "unknown"),
        }

    # Step 6: branch on mode
    if mode == "capacity_check":
        solved: dict = {}
        post_solve_derived: dict = {}
    else:
        sympy_expr_str = extraction.get("sympy_expr", "")
        unknown_name = extraction.get("unknown_symbol", "")

        if not sympy_expr_str:
            raise CalculationError("sympy_expr is required for mode '%s'" % mode)
        if not unknown_name:
            raise CalculationError("unknown_symbol is required for mode '%s'" % mode)

        expr = safe_sympify(sympy_expr_str, whitelist, allowed_builtins)
        check_free_symbols(expr, whitelist, set(allowed_builtins))

        unknown_sym = sympy.Symbol(unknown_name)
        if unknown_sym not in expr.free_symbols:
            raise CalculationError(
                f"unknown_symbol '{unknown_name}' is not a free symbol in sympy_expr"
            )

        # Substitute known values
        subs = {sympy.Symbol(k): v["value"] for k, v in inputs_used.items()}
        substituted = expr.subs(subs)

        roots = sympy.solve(substituted, unknown_sym)
        chosen_val = _select_root(roots, unknown_name)

        declared_unit = llm_symbols.get(unknown_name, {}).get("unit", "dimensionless")
        output_unit = infer_output_unit(declared_unit, unit_dimension_map)
        solved = {unknown_name: {"value": chosen_val, "unit": output_unit}}

        # Step 7: post-solve derived
        post_solve_derived = _eval_post_solve_derived(
            element_config, extraction, inputs_used, solved,
            whitelist, allowed_builtins, unit_dimension_map,
        )

    # Step 8: postprocessors
    requested = extraction.get("postprocessors") or []
    if not requested:
        requested = mode_cfg.get("postprocessors", [])

    context_base = {
        "solved": solved,
        "post_solve_derived": post_solve_derived,
        "inputs_used": inputs_used,
        "element_config": element_config,
        "config": config,
        "extraction": extraction,
    }

    postprocessor_results: dict = {}
    prior_results: dict = {}

    for name in requested:
        if name not in REGISTRY:
            logger.warning("Postprocessor '%s' not in registry — skipped", name)
            res = {"status": "skipped", "reason": f"'{name}' not in registry"}
            postprocessor_results[name] = res
            prior_results[name] = res
            continue

        entry = REGISTRY[name]
        missing_fields = [f for f in entry["required_config_fields"] if f not in element_config]
        if missing_fields:
            res = {"status": "skipped", "reason": f"element_config missing: {missing_fields}"}
            postprocessor_results[name] = res
            prior_results[name] = res
            continue

        context = {**context_base, "prior_results": dict(prior_results)}
        try:
            res = entry["callable"](context)
        except Exception as e:
            logger.error("Postprocessor '%s' raised: %s", name, e)
            res = {"status": "error", "reason": str(e)}

        postprocessor_results[name] = res
        prior_results[name] = res

    return {
        "solved": solved,
        "post_solve_derived": post_solve_derived,
        "postprocessor_results": postprocessor_results,
        "inputs_used": inputs_used,
        "code_reference": extraction.get("code_reference", ""),
        "source_chunk": extraction.get("source_chunk", ""),
    }


def _select_root(roots, sym_name: str) -> float:
    """Real → >0 → smallest → else error."""
    if not roots:
        raise CalculationError(f"No solution found for '{sym_name}'")

    real_roots: list[float] = []
    for r in roots:
        try:
            c = complex(r)
            if abs(c.imag) < 1e-10:
                real_roots.append(float(c.real))
        except Exception:
            pass

    if not real_roots:
        raise CalculationError(f"No real root found for '{sym_name}'")

    positive = [v for v in real_roots if v > 0]
    if positive:
        return min(positive)

    raise CalculationError(f"No positive real root found for '{sym_name}' (roots: {real_roots})")


def _eval_post_solve_derived(
    element_config: dict,
    extraction: dict,
    inputs_used: dict,
    solved: dict,
    whitelist: set,
    allowed_builtins: list,
    unit_dimension_map: dict,
) -> dict:
    """Evaluate post_solve_derived. Config formulas are locked; LLM formulas only fill gaps."""
    config_psd: dict = element_config.get("post_solve_derived", {})
    llm_psd: dict = extraction.get("derived_formulas", {})
    llm_symbols: dict = extraction.get("symbols", {})

    all_vals: dict = {}
    for src in (inputs_used, solved):
        for k, v in src.items():
            all_vals[k] = v["value"]

    result: dict = {}

    def _eval_formula(sym_name: str, formula: str) -> None:
        expr = safe_sympify(formula, whitelist, allowed_builtins)
        val = float(expr.subs({sympy.Symbol(k): v for k, v in all_vals.items()}))
        declared = llm_symbols.get(sym_name, {}).get("unit", "dimensionless")
        unit = infer_output_unit(declared, unit_dimension_map)
        result[sym_name] = {"value": val, "unit": unit}
        all_vals[sym_name] = val

    for sym_name, formula in config_psd.items():
        try:
            _eval_formula(sym_name, formula)
        except Exception as e:
            logger.warning("post_solve_derived '%s' (config) failed: %s", sym_name, e)

    for sym_name, formula in llm_psd.items():
        if sym_name in config_psd:
            logger.warning(
                "LLM attempted to redefine locked formula '%s' — dropped", sym_name
            )
            continue
        try:
            _eval_formula(sym_name, formula)
        except Exception as e:
            logger.warning("post_solve_derived '%s' (LLM) failed: %s", sym_name, e)

    return result
