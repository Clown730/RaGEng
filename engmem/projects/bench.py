"""Measure the open-question path on a question file: retrieval, optional reader.

Each question may name a project, the strings a correct passage/answer must
contain ("expect"), or say nothing should be found ("expect_none").
The result separates what a person would call right from what only looks right.
"""

from __future__ import annotations

import json
import re
import statistics
import time
from pathlib import Path

from engmem.projects import passages
from engmem.projects.store import ProjectStore
from engmem.query import reader
from lightrag.ai_call_trace import start_trace


def _flat(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _contains_all(text: str, expect: list[str]) -> bool:
    return all(_flat(e) in _flat(text) for e in expect)


def run(
    store: ProjectStore,
    questions: list[dict],
    *,
    use_reader: bool,
    model: str,
    k: int = 5,
    prompt: str = "v1",
) -> dict:
    rows = []
    for q in questions:
        project = q.get("project")
        pid = None
        drop: set[str] = set()
        if project:
            row = next(
                (p for p in store.projects() if p.name.lower() == project.lower()), None
            )
            if row:
                pid = row.project_id
                for alias in row.aliases:
                    drop.update(alias.replace("-", " ").split())
        with start_trace("bench", log=False) as trace:
            t0 = time.perf_counter()
            hits = passages.search(store.conn, q["q"], pid, k, drop)
            search_ms = (time.perf_counter() - t0) * 1000
            terms = passages.question_terms(q["q"], drop)
            result = (
                reader.read(q["q"], hits, model, terms=terms, prompt=prompt)
                if use_reader
                else None
            )
        expect = q.get("expect", [])
        none = bool(q.get("expect_none"))
        rank = next(
            (
                i
                for i, h in enumerate(hits, 1)
                if expect and _contains_all(h.text, expect)
            ),
            None,
        )
        retrieved = rank is not None
        row_out = {
            "q": q["q"],
            "project": project,
            "search_ms": round(search_ms, 1),
            "top": [f"{h.loc}: {h.text[:90]}" for h in hits[:2]],
            "retrieval_hit": retrieved if expect else None,
            "rank": rank,
            "ai_calls": trace.ai_call_total,
        }
        if result is not None:
            row_out.update(
                verdict=result.verdict,
                read_s=round(result.seconds, 1),
                answer=result.answer,
                quotes=[x.get("text", "") for x in result.quotes],
                detail=result.detail,
            )
            if none:
                row_out["correct"] = result.verdict == "not_found"
                row_out["wrong_answer"] = result.verdict == "verified"
            elif expect:
                row_out["correct"] = result.verdict == "verified" and _contains_all(
                    result.answer + " " + " ".join(x["text"] for x in result.quotes),
                    expect,
                )
                # Named project must be the project the quoted passage is from.
                want = q.get("expect_project")
                if want and result.verdict == "verified":
                    source = {hits[int(x["n"]) - 1].project_id for x in result.quotes}
                    ok = {p.project_id for p in store.projects() if p.name == want}
                    row_out["correct"] = row_out["correct"] and source <= ok
        rows.append(row_out)
    return {"rows": rows, "summary": summarize(rows, use_reader)}


def summarize(rows: list[dict], use_reader: bool) -> dict:
    asked = [r for r in rows if r["retrieval_hit"] is not None]
    summary = {
        "questions": len(rows),
        "retrieval_hit_in_top_k": f"{sum(r['retrieval_hit'] for r in asked)}/{len(asked)}",
        "retrieval_hit_at_1": f"{sum(1 for r in asked if r.get('rank') == 1)}/{len(asked)}",
        "search_ms_median": round(statistics.median(r["search_ms"] for r in rows), 1),
        "ai_calls_total": sum(r["ai_calls"] for r in rows),
    }
    if use_reader:
        graded = [r for r in rows if "correct" in r]
        times = [r["read_s"] for r in rows if "read_s" in r]
        summary.update(
            correct=f"{sum(r['correct'] for r in graded)}/{len(graded)}",
            wrong_answers=sum(1 for r in rows if r.get("wrong_answer")),
            verified_but_wrong=sum(
                1
                for r in rows
                if r.get("verdict") == "verified" and r.get("correct") is False
            ),
            false_not_found=sum(
                1
                for r in rows
                if r.get("verdict") == "not_found" and r.get("correct") is False
            ),
            verdicts={
                v: sum(1 for r in rows if r.get("verdict") == v)
                for v in sorted({r.get("verdict") for r in rows} - {None})
            },
            read_s_first=times[0] if times else None,
            read_s_median_after_first=round(statistics.median(times[1:]), 1)
            if len(times) > 1
            else None,
            read_s_max=max(times) if times else None,
        )
    return summary


def report(result: dict) -> str:
    out = []
    for r in result["rows"]:
        flag = ""
        if r.get("correct") is True:
            flag = "OK  "
        elif r.get("correct") is False:
            flag = "BAD "
        elif r["retrieval_hit"] is not None:
            flag = "hit " if r["retrieval_hit"] else "MISS"
        out.append(
            f"{flag} {r['search_ms']:>6.1f} ms  {r['q']}  [{r['project'] or 'all'}]"
        )
        if r["retrieval_hit"] is False or r.get("correct") is False:
            out += [f"        top: {t}" for t in r["top"]]
        if "verdict" in r:
            out.append(
                f"        reader: {r['verdict']} {r['read_s']}s  {r['answer'][:110]} {r['detail']}"
            )
    out.append("")
    out += [f"{k}: {v}" for k, v in result["summary"].items()]
    return "\n".join(out)


def load_questions(path: str | Path) -> list[dict]:
    return json.loads(Path(path).read_text(encoding="utf-8"))["questions"]
