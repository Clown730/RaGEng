"""Build a cleaned ACI 318M notation dictionary from OCR text."""

from __future__ import annotations

import json
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "resources" / "ACI318M25_Notation_Extract.txt"
TARGET = ROOT / "resources" / "aci318m25_symbol_dictionary.json"


MOJIBAKE = {
    "Î±": "α",
    "Î²": "β",
    "Î³": "γ",
    "Î´": "δ",
    "Îµ": "ε",
    "Î»": "λ",
    "Î¼": "μ",
    "Ï": "φ",
    "Î©": "Ω",
    "â€²": "′",
    "â€“": "-",
    "â€”": "-",
    "Â©": "©",
}

GREEK_CANONICAL = {
    "α": "alpha",
    "β": "beta",
    "γ": "gamma",
    "δ": "delta",
    "ε": "epsilon",
    "λ": "lambda",
    "μ": "mu",
    "φ": "phi",
    "Ω": "Omega",
    "ℓ": "ell",
    "√": "sqrt",
}

NOISE_PATTERNS = (
    "American Concrete Institute",
    "Copyright American Concrete Institute",
    "Provided by Accuris",
    "No reproduction or networking",
    "CODE COMMENTARY",
    "CCOODDEE",
    "PART 1:",
    "--``",
    ".mreT",
    ".toN",
)

MANUAL_ENTRIES = [
    {
        "display": "f'_c",
        "canonical": "fc",
        "raw_symbols": ["f'_c", "f’c", "f′c", "f c ′_ _", "f_{c}'", "f'_{c}"],
        "meaning": "specified compressive strength of concrete",
        "unit": "MPa",
        "source": "manual cleanup from OCR notation extract",
        "confidence": "manual",
    },
    {
        "display": "sqrt(f'_c)",
        "canonical": "sqrt_fc",
        "raw_symbols": ["√ f'_c", "sqrt(f'_c)", "\\sqrt{f'_c}", "√ f c ′"],
        "meaning": "square root of specified compressive strength of concrete",
        "unit": "MPa",
        "source": "manual cleanup from OCR notation extract",
        "confidence": "manual",
    },
    {
        "display": "f_y",
        "canonical": "fy",
        "raw_symbols": ["f_y", "fy", "f = ... y", "f_{y}"],
        "meaning": "specified yield strength for nonprestressed reinforcement",
        "unit": "MPa",
        "source": "manual cleanup from OCR notation extract",
        "confidence": "manual",
    },
    {
        "display": "A_g",
        "canonical": "Ag",
        "raw_symbols": ["A_g", "Ag", "A_{g}"],
        "meaning": "gross area of concrete section",
        "unit": "mm2",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "A_st",
        "canonical": "Ast",
        "raw_symbols": ["A_st", "Ast", "A_{st}"],
        "meaning": "total area of longitudinal reinforcement",
        "unit": "mm2",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "A_s",
        "canonical": "As",
        "raw_symbols": ["A_s", "As", "A_{s}"],
        "meaning": "area of nonprestressed longitudinal tension reinforcement",
        "unit": "mm2",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "A_{s,min}",
        "canonical": "As_min",
        "raw_symbols": ["A_{s,min}", "A_s,min", "As_min", "A_{s\\min}"],
        "meaning": "minimum area of flexural reinforcement",
        "unit": "mm2",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "b_w",
        "canonical": "bw",
        "raw_symbols": ["b_w", "bw", "b_{w}"],
        "meaning": "web width or diameter of circular section",
        "unit": "mm",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "b_f",
        "canonical": "bf",
        "raw_symbols": ["b_f", "bf", "b_{f}"],
        "meaning": "effective flange width",
        "unit": "mm",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "β_1",
        "canonical": "beta_1",
        "raw_symbols": ["β_1", "\\beta_1", "beta_1", "β_{1}"],
        "meaning": "factor relating depth of equivalent rectangular compressive stress block to depth of neutral axis",
        "unit": "dimensionless",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "ρ",
        "canonical": "rho",
        "raw_symbols": ["ρ", "\\rho", "rho"],
        "meaning": "ratio of reinforcement area to gross concrete area or effective concrete area, depending on context",
        "unit": "dimensionless",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "λ",
        "canonical": "lambda",
        "raw_symbols": ["λ", "\\lambda", "lambda"],
        "meaning": "modification factor reflecting reduced mechanical properties of lightweight concrete",
        "unit": "dimensionless",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "E_c",
        "canonical": "Ec",
        "raw_symbols": ["E_c", "Ec", "E_{c}"],
        "meaning": "modulus of elasticity of concrete",
        "unit": "MPa",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "E_s",
        "canonical": "Es",
        "raw_symbols": ["E_s", "Es", "E_{s}"],
        "meaning": "modulus of elasticity of reinforcement and structural steel, excluding prestressing reinforcement",
        "unit": "MPa",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "P_u",
        "canonical": "Pu",
        "raw_symbols": ["P_u", "Pu", "P_{u}"],
        "meaning": "factored axial force; positive for compression and negative for tension",
        "unit": "N",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "P_n",
        "canonical": "Pn",
        "raw_symbols": ["P_n", "Pn", "P_{n}"],
        "meaning": "nominal axial compressive strength of member",
        "unit": "N",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "P_o",
        "canonical": "Po",
        "raw_symbols": ["P_o", "Po", "P_{o}"],
        "meaning": "nominal axial strength at zero eccentricity",
        "unit": "N",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "M_u",
        "canonical": "Mu",
        "raw_symbols": ["M_u", "Mu", "M_{u}"],
        "meaning": "factored moment at section",
        "unit": "N*mm",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "M_n",
        "canonical": "Mn",
        "raw_symbols": ["M_n", "Mn", "M_{n}"],
        "meaning": "nominal flexural strength at section",
        "unit": "N*mm",
        "source": "common ACI notation",
        "confidence": "manual",
    },
    {
        "display": "φ",
        "canonical": "phi",
        "raw_symbols": ["φ", "\\phi", "ϕ", "phi"],
        "meaning": "strength reduction factor",
        "unit": "dimensionless",
        "source": "common ACI notation",
        "confidence": "manual",
    },
]


def fix_text(text: str) -> str:
    for bad, good in MOJIBAKE.items():
        text = text.replace(bad, good)
    text = text.replace("−", "-").replace("’", "′")
    return text


def is_noise(line: str) -> bool:
    clean = line.strip()
    if not clean:
        return True
    if clean in {"&", "2", "__"}:
        return True
    return any(pattern in clean for pattern in NOISE_PATTERNS)


def is_subscript_candidate(line: str) -> bool:
    clean = line.strip()
    if not clean or "=" in clean:
        return False
    if len(clean) > 8:
        return False
    return bool(re.fullmatch(r"[A-Za-z0-9α-ωΑ-ΩℓΩ]+", clean))


def has_unit(text: str) -> str:
    match = re.search(r"\b(mm2|mm4|mm|MPa|N|kN|mm-N|N-mm|degrees?|rad|psi)\b", text)
    return match.group(1) if match else ""


def split_entries(lines: list[str]) -> list[dict]:
    entries: list[dict] = []
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if is_noise(line) or "=" not in line:
            i += 1
            continue

        lhs, rhs = line.split("=", 1)
        lhs = re.sub(r"\s+", " ", lhs.strip())
        rhs_parts = [rhs.strip()]
        start_line = i + 1
        subscript = ""
        j = i + 1

        if j < len(lines) and is_subscript_candidate(lines[j]):
            subscript = lines[j].strip()
            j += 1

        while j < len(lines):
            nxt = lines[j].strip()
            if is_noise(nxt):
                j += 1
                continue
            if "=" in nxt:
                break
            rhs_parts.append(nxt)
            j += 1

        meaning = " ".join(part for part in rhs_parts if part)
        meaning = meaning.replace("rein- forcement", "reinforcement")
        meaning = re.sub(r"\s+", " ", meaning).strip()
        meaning = meaning.replace(" ,", ",")

        display = make_display(lhs, subscript)
        canonical = make_canonical(display)

        if canonical and meaning:
            entries.append(
                {
                    "display": display,
                    "canonical": canonical,
                    "raw_symbols": sorted({lhs, display}),
                    "meaning": meaning,
                    "unit": has_unit(meaning),
                    "source": f"{SOURCE.name}:L{start_line}",
                    "confidence": "ocr_heuristic",
                }
            )

        i = max(j, i + 1)

    return entries


def make_display(lhs: str, subscript: str) -> str:
    lhs = lhs.strip()
    lhs = re.sub(r"\s+", "", lhs)
    lhs = lhs.replace("′_", "′").replace("__", "")
    if subscript:
        return f"{lhs}_{subscript}"
    return lhs


def make_canonical(display: str) -> str:
    display = display.strip()
    display = display.replace("′", "prime")
    display = display.replace("'", "prime")
    for glyph, name in GREEK_CANONICAL.items():
        display = display.replace(glyph, name)
    display = re.sub(r"sqrt_?", "sqrt_", display)
    display = re.sub(r"[^A-Za-z0-9_]+", "_", display)
    display = re.sub(r"_+", "_", display).strip("_")
    if not display:
        return ""
    if display[0].isdigit():
        display = f"sym_{display}"
    return display[:40]


def merge_entries(entries: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    for entry in MANUAL_ENTRIES + entries:
        key = entry["canonical"]
        if key not in merged:
            merged[key] = entry
            continue
        existing = merged[key]
        existing["raw_symbols"] = sorted(
            set(existing.get("raw_symbols", [])) | set(entry.get("raw_symbols", []))
        )
        if existing.get("confidence") != "manual" and entry.get("meaning"):
            existing["meaning"] = entry["meaning"]
            existing["unit"] = entry.get("unit", existing.get("unit", ""))
            existing["source"] = entry.get("source", existing.get("source", ""))
    return sorted(merged.values(), key=lambda item: item["canonical"].lower())


def main() -> None:
    text = fix_text(SOURCE.read_text(encoding="utf-8", errors="replace"))
    lines = text.splitlines()
    entries = merge_entries(split_entries(lines))
    payload = {
        "schema_version": 1,
        "name": "ACI 318M-25 notation dictionary",
        "source_file": str(SOURCE.relative_to(ROOT)).replace("\\", "/"),
        "notes": [
            "Manual entries cover high-value calculator symbols.",
            "ocr_heuristic entries are generated from OCR text and should be reviewed before safety-critical use.",
            "canonical names are ASCII-safe for SymPy/calculator expressions.",
        ],
        "symbols": entries,
    }
    TARGET.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"Wrote {len(entries)} symbols to {TARGET}")


if __name__ == "__main__":
    main()
