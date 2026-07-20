"""Postprocessor: select smallest rebar arrangement meeting target Ast at recommended size."""
import logging

logger = logging.getLogger(__name__)


def run(context: dict) -> dict:
    element_config = context["element_config"]
    config = context["config"]
    prior_results = context.get("prior_results", {})
    solved = context.get("solved", {})
    psd = context.get("post_solve_derived", {})

    rebar_target_symbol = element_config.get("rebar_target_symbol")
    rebar_ratio_output = element_config.get("rebar_ratio_output", {})

    if not rebar_target_symbol or not rebar_ratio_output:
        return {"status": "skipped", "reason": "rebar config fields absent"}

    csl = prior_results.get("candidate_size_loop", {})
    if csl.get("status") != "ok":
        return {"status": "skipped", "reason": "candidate_size_loop not successfully run"}

    recommended = csl.get("recommended", {})
    if not recommended:
        return {"status": "error", "reason": "No recommended candidate from candidate_size_loop"}

    def resolve(sym_name):
        """Resolution order: recommended.derived → recommended.geometry → solved/psd fallback."""
        v = recommended.get("derived", {}).get(sym_name)
        if v is not None:
            return v
        v = recommended.get("geometry", {}).get(sym_name)
        if v is not None:
            return v
        v = solved.get(sym_name) or psd.get(sym_name)
        return v

    target_info = resolve(rebar_target_symbol)
    if target_info is None:
        return {"status": "error", "reason": f"Cannot resolve target '{rebar_target_symbol}'"}

    target_val = target_info["value"]

    denom_sym = rebar_ratio_output.get("denominator")
    denom_info = resolve(denom_sym) if denom_sym else None
    denom_val = denom_info["value"] if denom_info else None

    bar_table = config.get("bar_table_mm2", {})
    rules = config.get("rebar_rules", {})
    count_min = rules.get("count_min", 4)
    count_max = rules.get("count_max", 12)
    count_even = rules.get("count_even", True)

    best = None
    for bar_name, bar_area in bar_table.items():
        count = count_min
        while count <= count_max:
            if count_even and count % 2 != 0:
                count += 1
                continue
            if bar_area * count >= target_val:
                ast_provided = bar_area * count
                if best is None or ast_provided < best["ast_provided"]:
                    best = {"bar": bar_name, "count": count, "ast_provided": ast_provided}
                break
            count += 1

    if best is None:
        return {
            "status": "error",
            "reason": f"No arrangement found for Ast_required={target_val:.1f} mm2 within count [{count_min}–{count_max}]",
        }

    ratio_name = rebar_ratio_output.get("name", "rho_actual")
    ratio_val = (best["ast_provided"] / denom_val) if (denom_val and denom_val > 0) else None

    result = {
        "status": "ok",
        "bar": best["bar"],
        "count": best["count"],
        "ast_provided_mm2": best["ast_provided"],
        "ast_required_mm2": target_val,
        "rebar_arrangement": f"{best['count']}x{best['bar']}",
    }
    if ratio_val is not None:
        result[ratio_name] = ratio_val
    return result
