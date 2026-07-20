"""Postprocessor: iterate candidate sizes, pick recommended per selection rule."""
import sympy
import logging
from ..parsing import safe_sympify
from ..units import normalize_value, infer_output_unit
from ..symbols import build_whitelist

logger = logging.getLogger(__name__)

# Registry of selection rule functions keyed by name (for startup validation)
_SELECTION_RULES: dict = {}


def _register(name):
    def _dec(fn):
        _SELECTION_RULES[name] = fn
        return fn
    return _dec


@_register("first_passing_in_config_order")
def _first_passing(candidates: list) -> dict:
    for c in candidates:
        if c.get("result") == "PASS":
            return c
    # None passed — return last (largest) candidate
    return candidates[-1] if candidates else {}


def run(context: dict) -> dict:
    element_config = context["element_config"]
    config = context["config"]
    inputs_used = context["inputs_used"]
    solved = context.get("solved", {})
    extraction = context.get("extraction", {})

    unit_dimension_map = config["unit_dimension_map"]
    allowed_builtins = config["allowed_sympy_builtins"]

    candidate_list = element_config["candidate_params"]
    candidate_geometry = element_config["candidate_geometry"]
    candidate_param_units = element_config.get("candidate_param_units", {})
    psd_formulas = element_config.get("post_solve_derived", {})
    capacity_expr_str = extraction.get("capacity_expr", "")
    demand_symbol = extraction.get("demand_symbol", "")
    selection_rule = element_config["selection_rule"]

    whitelist = build_whitelist(
        extraction.get("symbols", {}), element_config, allowed_builtins
    )

    # Base values: inputs + main solved (not PSD — recomputed per candidate)
    base_vals: dict = {}
    base_units: dict = {}
    for k, v in inputs_used.items():
        base_vals[k] = v["value"]
        base_units[k] = v["unit"]
    for k, v in solved.items():
        base_vals[k] = v["value"]
        base_units[k] = v["unit"]

    demand_val = base_vals.get(demand_symbol, 0.0)
    demand_unit = base_units.get(demand_symbol, "dimensionless")

    all_results = []
    for cand in candidate_list:
        try:
            result = _eval_candidate(
                cand, candidate_geometry, candidate_param_units, psd_formulas,
                capacity_expr_str, base_vals, demand_val, demand_unit,
                whitelist, allowed_builtins, unit_dimension_map, extraction,
            )
        except Exception as e:
            logger.warning("Candidate %s failed: %s", cand, e)
            result = {"params": cand, "status": "error", "reason": str(e)}
        all_results.append(result)

    rule_fn = _SELECTION_RULES.get(selection_rule)
    if rule_fn is None:
        return {"status": "error", "reason": f"Unknown selection_rule '{selection_rule}'"}

    recommended = rule_fn(all_results)
    return {
        "status": "ok",
        "all_candidates": all_results,
        "recommended": recommended,
        "selection_rule": selection_rule,
    }


def _eval_candidate(
    params, candidate_geometry, candidate_param_units, psd_formulas,
    capacity_expr_str, base_vals, demand_val, demand_unit,
    whitelist, allowed_builtins, unit_dimension_map, extraction,
) -> dict:
    llm_symbols = extraction.get("symbols", {})

    # Step 1: Normalize candidate params
    cand_vals = dict(base_vals)
    for sym_name, raw_val in params.items():
        unit_str = candidate_param_units.get(sym_name, "mm")
        norm_val, _ = normalize_value(raw_val, unit_str, unit_dimension_map)
        cand_vals[sym_name] = norm_val

    # Step 2: Evaluate candidate_geometry
    geom_result: dict = {}
    for out_sym, formula in candidate_geometry.items():
        expr = safe_sympify(formula, whitelist, allowed_builtins)
        val = float(expr.subs({sympy.Symbol(k): v for k, v in cand_vals.items()}))
        declared = llm_symbols.get(out_sym, {}).get("unit", "dimensionless")
        unit = infer_output_unit(declared, unit_dimension_map)
        geom_result[out_sym] = {"value": val, "unit": unit}
        cand_vals[out_sym] = val

    # Step 3: Re-evaluate post_solve_derived at this candidate
    derived_result: dict = {}
    for sym_name, formula in psd_formulas.items():
        expr = safe_sympify(formula, whitelist, allowed_builtins)
        val = float(expr.subs({sympy.Symbol(k): v for k, v in cand_vals.items()}))
        declared = llm_symbols.get(sym_name, {}).get("unit", "dimensionless")
        unit = infer_output_unit(declared, unit_dimension_map)
        derived_result[sym_name] = {"value": val, "unit": unit}
        cand_vals[sym_name] = val

    # Step 4+5: Evaluate capacity_expr and utilization
    if not capacity_expr_str:
        return {
            "params": params,
            "geometry": geom_result,
            "derived": derived_result,
            "capacity": None,
            "utilization": None,
            "result": "no_capacity",
        }

    expr = safe_sympify(capacity_expr_str, whitelist, allowed_builtins)
    capacity_val = float(expr.subs({sympy.Symbol(k): v for k, v in cand_vals.items()}))

    if abs(capacity_val) < 1e-12:
        return {
            "params": params,
            "geometry": geom_result,
            "derived": derived_result,
            "capacity": {"value": capacity_val, "unit": demand_unit},
            "utilization": None,
            "result": "error",
        }

    utilization = demand_val / capacity_val
    return {
        "params": params,
        "geometry": geom_result,
        "derived": derived_result,
        "capacity": {"value": capacity_val, "unit": demand_unit},
        "utilization": utilization,
        "result": "PASS" if utilization <= 1.0 else "FAIL",
    }
