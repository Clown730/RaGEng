"""One-off: retag F052 report file_path strings from '[DHC Iconic Tower] ' back to '[DMC] '."""
import json
from pathlib import Path

STORAGE = Path("data/rag_storage")
OLD_TAG = "[DHC Iconic Tower] "
NEW_TAG = "[DMC] "
TARGET_PREFIX = "F052-9EG-RPT-STR-00001-SD-100"


def retag(value: str) -> str:
    if value.startswith(OLD_TAG) and TARGET_PREFIX in value:
        return NEW_TAG + value[len(OLD_TAG):]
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
