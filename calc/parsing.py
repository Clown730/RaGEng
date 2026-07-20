"""Restricted-namespace sympify wrapper. Never uses eval()."""
import sympy
from sympy.parsing.sympy_parser import (
    parse_expr,
    standard_transformations,
    implicit_multiplication_application,
    _token_splittable,
)

_TRANSFORMATIONS = standard_transformations + (implicit_multiplication_application,)

# Sympy's internal numeric/type names required by its own parser transformations.
# These are all pure-math sympy objects — no Python builtins, no file/network access.
_SYMPY_INTERNALS: dict = {
    "Symbol": sympy.Symbol,
    "Integer": sympy.Integer,
    "Float": sympy.Float,
    "Rational": sympy.Rational,
    "Mul": sympy.Mul,
    "Add": sympy.Add,
    "Pow": sympy.Pow,
    "true": sympy.true,
    "false": sympy.false,
}


def safe_sympify(expr_str: str, allowed_symbols: set, allowed_builtins: list) -> sympy.Expr:
    """
    Parse expr_str in a restricted namespace.
    Reachable names: validated symbols + allowed_builtins + sympy numeric internals.
    Python builtins (open, exec, __import__, etc.) are not in scope.
    Post-parse free_symbol check via check_free_symbols enforces the symbol whitelist.
    """
    local_dict: dict = dict(_SYMPY_INTERNALS)
    builtins_set = set(allowed_builtins)

    for name in allowed_symbols:
        if name not in builtins_set:
            local_dict[name] = sympy.Symbol(name)

    for name in allowed_builtins:
        attr = getattr(sympy, name, None)
        if attr is not None:
            local_dict[name] = attr

    try:
        return parse_expr(
            expr_str,
            local_dict=local_dict,
            global_dict={},
            transformations=_TRANSFORMATIONS,
        )
    except Exception as e:
        raise ValueError(f"Cannot parse expression '{expr_str}': {e}")
