"""Postprocessor: compute demand/capacity utilization ratio."""
import sympy
import logging
from ..parsing import safe_sympify
from ..units import infer_output_unit

logger = logging.getLogger(__name__)


def run(context: dict) -> dict:
    solved = context.get("solved", {})
    psd = context.get("post_solve_derived", {})
    inputs_used = context["inputs_used"]
    config = context["config"]
    extraction = context.get("extraction", {})

    capacity_expr_str = extraction.get("capacity_expr", "")
    demand_symbol = extraction.get("demand_symbol", "")

    if not capacity_expr_str or not demand_symbol:
        return {"status": "skipped", "reason": "capacity_expr or demand_symbol not provided"}

    allowed_builtins = config["allowed_sympy_builtins"]

    # Merge all numeric values available
    all_vals: dict = {}
    for src in (inputs_used, solved, psd):
        for k, v in src.items():
            all_vals[k] = v["value"]

    all_symbol_names = set(all_vals.keys())

    try:
        expr = safe_sympify(capacity_expr_str, all_symbol_names, allowed_builtins)
        capacity_val = float(
            expr.subs({sympy.Symbol(k): v for k, v in all_vals.items()})
        )
    except Exception as e:
        return {"status": "error", "reason": f"capacity_expr evaluation failed: {e}"}

    if abs(capacity_val) < 1e-12:
        return {"status": "error", "reason": "Capacity evaluates to zero"}

    demand_info = inputs_used.get(demand_symbol)
    if demand_info is None:
        return {"status": "error", "reason": f"demand_symbol '{demand_symbol}' not in inputs_used"}

    demand_val = demand_info["value"]
    unit = demand_info["unit"]

    ratio = demand_val / capacity_val
    return {
        "status": "ok",
        "capacity": {"value": capacity_val, "unit": unit},
        "demand": {"value": demand_val, "unit": unit},
        "utilization_ratio": ratio,
        "result": "PASS" if ratio <= 1.0 else "FAIL",
    }
