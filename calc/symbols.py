"""Symbol name validation, whitelist construction, and free-symbol enforcement."""
import re

# Replace trailing prime(s) with 'p' suffix so sympy accepts names like f_c' -> f_cp
_PRIME_RE = re.compile(r"([A-Za-z][A-Za-z0-9_]*)(''+)")


def sanitize_name(name: str) -> str:
    """Convert prime notation (f_c') to Python-safe name (f_cp, f_cpp)."""
    m = re.fullmatch(r"([A-Za-z][A-Za-z0-9_]*)('*)", name)
    if m and m.group(2):
        return m.group(1) + "p" * len(m.group(2))
    return name


def _sub_expr(expr_str: str, old_to_new: dict) -> str:
    """Replace symbol names in an expression string, longest first to avoid partial hits."""
    for old, new in sorted(old_to_new.items(), key=lambda kv: -len(kv[0])):
        # Only replace whole-word occurrences (surrounded by non-alnum/_/prime)
        expr_str = re.sub(r"(?<![A-Za-z0-9_'])" + re.escape(old) + r"(?![A-Za-z0-9_'])", new, expr_str)
    return expr_str


def sanitize_extraction(extraction: dict) -> dict:
    """
    Sanitize prime notation in all symbol names throughout the extraction dict.
    Mutates in place and returns the same dict.
    """
    renames: dict[str, str] = {}
    # Build rename map from symbols dict
    for name in list(extraction.get("symbols", {}).keys()):
        clean = sanitize_name(name)
        if clean != name:
            renames[name] = clean

    if not renames:
        return extraction

    # Rename keys in symbols, known, assumptions
    for field in ("symbols", "known", "assumptions"):
        d = extraction.get(field, {})
        for old, new in renames.items():
            if old in d:
                d[new] = d.pop(old)

    # Substitute in expression strings
    for field in ("sympy_expr", "capacity_expr", "unknown_symbol", "demand_symbol"):
        val = extraction.get(field, "")
        if val:
            extraction[field] = _sub_expr(val, renames)

    return extraction


def validate_name(name: str, regex: str) -> bool:
    return bool(re.match(regex, name))


def build_whitelist(
    llm_symbols: dict,
    element_config: dict,
    allowed_builtins: list,
) -> set:
    """Return the set of names reachable in sympify namespace."""
    builtins = set(allowed_builtins)
    if element_config.get("allowed_dynamic_symbols", False):
        return set(llm_symbols.keys()) | builtins
    return set(element_config.get("allowed_symbols", [])) | builtins


def check_free_symbols(expr, whitelist: set, builtins: set) -> None:
    """Raise ValueError if expr contains free symbols outside the whitelist."""
    for sym in expr.free_symbols:
        name = str(sym)
        if name not in whitelist and name not in builtins:
            raise ValueError(f"Symbol '{name}' not in allowed whitelist")
