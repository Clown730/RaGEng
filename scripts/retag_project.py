"""One-off: retag DMC/untagged DBR doc file_path strings to '[DHC Iconic Tower] ...' across all rag_storage JSON files."""
import json
import re
from pathlib import Path

STORAGE = Path("data/rag_storage")
OLD_TAG = "[DMC] "
NEW_TAG = "[DHC Iconic Tower] "
UNTAGGED_PREFIXES = ("APPENDIX A - DESIGN CRITERIA_FINAL 2",)


def retag(value: str) -> str:
    if value.startswith(OLD_TAG):
        return NEW_TAG + value[len(OLD_TAG):]
    for prefix in UNTAGGED_PREFIXES:
        if value.startswith(prefix) and not value.startswith("["):
            return NEW_TAG + value
    return value


def walk(obj):
    changed = 0
    if isinstance(obj, dict):
        for k, v in obj.items():
            if isinstance(v, str):
                new_v = retag(v)
                if new_v != v:
                    obj[k] = new_v
                    changed += 1
            else:
                changed += walk(v)
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            if isinstance(v, str):
                new_v = retag(v)
                if new_v != v:
                    obj[i] = new_v
                    changed += 1
            else:
                changed += walk(v)
    return changed


for f in STORAGE.glob("*.json"):
    data = json.loads(f.read_text(encoding="utf-8"))
    n = walk(data)
    if n:
        f.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{f.name}: {n} fields retagged")
