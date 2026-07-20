"""pint-based unit parsing, normalization, and output-unit inference."""
import pint

ureg = pint.UnitRegistry()
_Q = ureg.Quantity

# Common engineering shorthands that pint doesn't accept as-is
_UNIT_ALIASES: dict[str, str] = {
    "mm2":    "mm**2",
    "mm3":    "mm**3",
    "cm2":    "cm**2",
    "cm3":    "cm**3",
    "m2":     "m**2",
    "m3":     "m**3",
    "kNm":    "kN*m",
    "kN/mm2": "kN/mm**2",
    "N/mm2":  "N/mm**2",
}


def _canon(unit_str: str) -> str:
    """Translate engineering shorthands to pint-compatible strings."""
    return _UNIT_ALIASES.get(unit_str.strip(), unit_str.strip())


def validate_unit(unit_str: str) -> bool:
    if unit_str in ("dimensionless", "", "1"):
        return True
    try:
        ureg.parse_expression(_canon(unit_str))
        return True
    except Exception:
        return False


def normalize_value(value: float, unit_str: str, unit_dimension_map: dict) -> tuple:
    """Convert (value, unit_str) to (float_in_canonical_unit, canonical_unit_str)."""
    if unit_str in ("dimensionless", "", "1"):
        return float(value), "dimensionless"
    qty = _Q(float(value), _canon(unit_str))
    canonical = _find_canonical_unit(qty, unit_dimension_map)
    if canonical == "dimensionless":
        return float(value), "dimensionless"
    return float(qty.to(_canon(canonical)).magnitude), canonical


def infer_output_unit(declared_unit_str: str, unit_dimension_map: dict) -> str:
    """Map a declared unit string to the canonical unit for that dimension."""
    if not declared_unit_str or declared_unit_str in ("dimensionless", "1"):
        return "dimensionless"
    try:
        qty = _Q(1.0, _canon(declared_unit_str))
        return _find_canonical_unit(qty, unit_dimension_map)
    except Exception:
        return declared_unit_str


def _find_canonical_unit(qty: pint.Quantity, unit_dimension_map: dict) -> str:
    for dimension, canonical_unit in unit_dimension_map.items():
        if dimension == "dimensionless":
            try:
                if qty.dimensionless:
                    return "dimensionless"
            except Exception:
                pass
            continue
        try:
            canonical_qty = _Q(1.0, _canon(canonical_unit))
            if qty.dimensionality == canonical_qty.dimensionality:
                return canonical_unit  # return the config string (e.g. "mm2"), not the pint form
        except Exception:
            continue
    # No match — return the raw unit string
    return str(qty.units)
