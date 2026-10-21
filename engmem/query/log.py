"""Remember questions the engine answered weakly, so they can be reviewed in
bulk (by you or your engineer) instead of one at a time. Local file only."""

from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path


def log_question(path: Path, record: dict) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        record = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), **record}
        with path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass  # the log must never break an answer


def review(path: Path) -> str:
    if not path.exists():
        return "No weak questions logged yet."
    rows = [json.loads(x) for x in path.read_text(encoding="utf-8").splitlines() if x]
    out = [f"{len(rows)} weak question(s) logged in {path}"]
    words = Counter(w for r in rows for w in r.get("unknown_words", []))
    if words:
        out.append(
            "\nWords the code does not use (add a mapping in resources/engmem_synonyms.json if one exists):"
        )
        out += [f"  {w}  x{n}" for w, n in words.most_common(20)]
    kinds = Counter(r["problem"] for r in rows)
    out.append("\nBy problem: " + ", ".join(f"{k} {n}" for k, n in kinds.most_common()))
    out.append("\nLatest:")
    for r in rows[-15:]:
        out.append(f"  [{r['problem']}] {r['question']}  -> {r.get('entry') or '-'}")
    return "\n".join(out)
