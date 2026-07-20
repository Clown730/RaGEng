"""Load calc_config.json and run all startup validation. Fail-fast on any violation."""
import json
import re
import logging
from pathlib import Path

logger = logging.getLogger(__name__)

_cached_config: dict | None = None
_DEFAULT_CONFIG_PATH = Path(__file__).parent.parent / "calc_config.json"


def load_config(path=None) -> dict:
    global _cached_config
    if _cached_config is not None:
        return _cached_config

    config_path = Path(path) if path else _DEFAULT_CONFIG_PATH
    with open(config_path, "r", encoding="utf-8") as f:
        config = json.load(f)

    _validate(config)
    _cached_config = config
    logger.info("calc_config loaded and validated from %s", config_path)
    return config


def get_config() -> dict:
    if _cached_config is None:
        raise RuntimeError("Config not loaded — call load_config() first.")
    return _cached_config


# ── Validation ────────────────────────────────────────────────────────────────

def _validate(config: dict) -> None:
    _check_builtins(config)
    _check_unit_dimension_map(config)
    _check_postprocessors_registry(config)
    _check_selection_rules(config)
    _check_element_configs(config)


def _check_builtins(config: dict) -> None:
    import sympy
    for name in config.get("allowed_sympy_builtins", []):
        if not hasattr(sympy, name):
            raise ValueError(f"allowed_sympy_builtins: '{name}' is not a sympy attribute")


def _check_unit_dimension_map(config: dict) -> None:
    from .units import validate_unit
    for dimension, canonical in config.get("unit_dimension_map", {}).items():
        if dimension == "dimensionless":
            continue
        if not validate_unit(canonical):
            raise ValueError(f"unit_dimension_map['{dimension}']: '{canonical}' is not a valid pint unit")


def _check_postprocessors_registry(config: dict) -> None:
    from .postprocessors.registry import REGISTRY

    # Collect every postprocessor name referenced in the config
    referenced: set = set()
    for mode_cfg in config.get("calculation_modes", {}).values():
        referenced.update(mode_cfg.get("postprocessors", []))
    for elem_cfg in config.get("element_configs", {}).values():
        referenced.update(elem_cfg.get("postprocessors", []))

    for name in referenced:
        if name not in REGISTRY:
            raise ValueError(f"Postprocessor '{name}' referenced in config but not in registry")
        entry = REGISTRY[name]
        if "callable" not in entry:
            raise ValueError(f"Postprocessor '{name}' has no 'callable' in registry")
        if "required_config_fields" not in entry:
            raise ValueError(f"Postprocessor '{name}' has no 'required_config_fields' in registry")

    # Also validate the config's own postprocessors section for consistency
    for name in config.get("postprocessors", {}):
        if name not in REGISTRY:
            raise ValueError(f"config.postprocessors['{name}'] not found in code registry")


def _check_selection_rules(config: dict) -> None:
    from .postprocessors.candidate_size_loop import _SELECTION_RULES
    declared = config.get("selection_rules", {})
    for elem_name, elem_cfg in config.get("element_configs", {}).items():
        rule = elem_cfg.get("selection_rule")
        if not rule:
            continue
        if rule not in declared:
            raise ValueError(f"element_configs['{elem_name}']: selection_rule '{rule}' not in config.selection_rules")
        if rule not in _SELECTION_RULES:
            raise ValueError(f"element_configs['{elem_name}']: selection_rule '{rule}' has no dispatch function")


def _check_element_configs(config: dict) -> None:
    from .units import validate_unit
    from .parsing import safe_sympify

    symbol_regex = config.get("symbol_name_regex", "^[A-Za-z][A-Za-z0-9_]{0,19}$")
    allowed_builtins = config.get("allowed_sympy_builtins", [])

    for elem_name, elem_cfg in config.get("element_configs", {}).items():
        if elem_cfg.get("allowed_dynamic_symbols", False):
            continue  # Generic — no strict validation

        allowed_symbols: set = set(elem_cfg.get("allowed_symbols", []))
        derived_symbols: set = set(elem_cfg.get("derived_symbols", []))
        post_solve_derived: dict = elem_cfg.get("post_solve_derived", {})
        candidate_geometry: dict = elem_cfg.get("candidate_geometry", {})
        candidate_params: list = elem_cfg.get("candidate_params", [])
        candidate_param_units: dict = elem_cfg.get("candidate_param_units", {})
        unknown_symbol: str = elem_cfg.get("unknown_symbol", "")

        # Symbol name format
        for sym in allowed_symbols:
            if not re.match(symbol_regex, sym):
                raise ValueError(f"element_configs['{elem_name}']: symbol '{sym}' violates symbol_name_regex")

        # Every derived_symbol must appear in post_solve_derived or candidate_geometry
        for sym in derived_symbols:
            if sym not in post_solve_derived and sym not in candidate_geometry:
                raise ValueError(
                    f"element_configs['{elem_name}']: derived_symbol '{sym}' not in post_solve_derived or candidate_geometry"
                )

        # Formula output symbols must be in allowed_symbols
        for sym in list(post_solve_derived.keys()) + list(candidate_geometry.keys()):
            if sym not in allowed_symbols:
                raise ValueError(
                    f"element_configs['{elem_name}']: formula output '{sym}' not in allowed_symbols"
                )

        # Collect candidate_params keys
        cand_param_keys: set = set()
        for cand in candidate_params:
            for k in cand:
                cand_param_keys.add(k)
                if k not in allowed_symbols:
                    raise ValueError(
                        f"element_configs['{elem_name}']: candidate_params key '{k}' not in allowed_symbols"
                    )

        # Issue B: every free symbol in candidate_geometry (excl builtins + output sym) must be a candidate_param key
        builtins_set = set(allowed_builtins)
        for out_sym, formula in candidate_geometry.items():
            expr = safe_sympify(formula, allowed_symbols | builtins_set, allowed_builtins)
            for free_sym in expr.free_symbols:
                name = str(free_sym)
                if name in builtins_set or name == out_sym:
                    continue
                if name not in cand_param_keys:
                    raise ValueError(
                        f"element_configs['{elem_name}']: candidate_geometry['{out_sym}'] "
                        f"has symbol '{name}' that is not a candidate_params key (Issue B)"
                    )

        # Issue C: explicit candidate_param_units must be valid pint units
        for sym_name, unit_str in candidate_param_units.items():
            if not validate_unit(unit_str):
                raise ValueError(
                    f"element_configs['{elem_name}']: candidate_param_units['{sym_name}'] = '{unit_str}' is not a valid pint unit"
                )

        # candidate_geometry output symbol must equal unknown_symbol
        if candidate_geometry and unknown_symbol:
            for out_sym in candidate_geometry:
                if out_sym != unknown_symbol:
                    raise ValueError(
                        f"element_configs['{elem_name}']: candidate_geometry output '{out_sym}' != unknown_symbol '{unknown_symbol}'"
                    )

        # rebar fields must be in allowed_symbols
        rebar_target = elem_cfg.get("rebar_target_symbol")
        if rebar_target and rebar_target not in allowed_symbols:
            raise ValueError(
                f"element_configs['{elem_name}']: rebar_target_symbol '{rebar_target}' not in allowed_symbols"
            )

        rebar_ratio = elem_cfg.get("rebar_ratio_output", {})
        for field in ("denominator",):  # numerator is a postprocessor output label, not a sympy symbol
            val = rebar_ratio.get(field)
            if val and val not in allowed_symbols:
                raise ValueError(
                    f"element_configs['{elem_name}']: rebar_ratio_output.{field} '{val}' not in allowed_symbols"
                )
