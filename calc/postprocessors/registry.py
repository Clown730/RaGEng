"""Registry: maps postprocessor name → {callable, required_config_fields}."""
from .utilization import run as run_utilization
from .candidate_size_loop import run as run_candidate_size_loop
from .rebar_selection import run as run_rebar_selection

REGISTRY: dict = {
    "utilization": {
        "callable": run_utilization,
        "required_config_fields": [],
    },
    "candidate_size_loop": {
        "callable": run_candidate_size_loop,
        "required_config_fields": ["candidate_params", "candidate_geometry", "selection_rule"],
    },
    "rebar_selection": {
        "callable": run_rebar_selection,
        "required_config_fields": ["rebar_target_symbol", "rebar_ratio_output"],
    },
}
