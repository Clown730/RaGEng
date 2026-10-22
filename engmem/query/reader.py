"""A small local model reads a few passages and answers from them. Optional.

Only used for open questions, on the top few passages, never on whole
documents. The model must copy its supporting quotes word for word; code then
checks that each quote is really in the passage it names and that every number
in the answer appears in a verified quote. If any check fails, the caller shows
the passages and not the answer. Ollama on this machine is the only endpoint.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field

from engmem.projects.passages import Hit
from lightrag.ai_call_trace import record_ai_call, stage

OLLAMA_URL = os.getenv("ENGMEM_OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.getenv("ENGMEM_READER_MODEL", "qwen3:8b")

PROMPT = """You answer a question about an engineering project using ONLY the numbered passages.
Rules:
- If the passages do not state the answer, set "found" to false and leave "answer" empty.
- Never use outside knowledge. Never guess a number.
- "quotes" must be copied exactly, word for word, from the passage you name.
Return JSON only: {{"found": true|false, "answer": "<one or two sentences>", "quotes": [{{"n": <passage number>, "text": "<exact quote>"}}]}}

Passages:
{passages}

Question: {question}
"""


@dataclass
class ReaderResult:
    verdict: str  # verified | not_found | bad_quote | bad_number | error
    answer: str = ""
    quotes: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    detail: str = ""


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def verify(parsed: dict, hits: list[Hit]) -> ReaderResult:
    """The model's claim is accepted only when the source backs it."""
    if not parsed.get("found"):
        return ReaderResult("not_found")
    quotes = parsed.get("quotes") or []
    answer = str(parsed.get("answer", "")).strip()
    if not answer or not quotes:
        return ReaderResult("bad_quote", answer, quotes, detail="no quotes given")
    good = []
    for q in quotes:
        try:
            passage = hits[int(q["n"]) - 1].text
        except (KeyError, ValueError, IndexError, TypeError):
            return ReaderResult("bad_quote", answer, quotes, detail=f"bad passage {q}")
        if _norm(str(q.get("text", ""))) not in _norm(passage):
            return ReaderResult(
                "bad_quote", answer, quotes, detail="quote not in passage"
            )
        good.append(q)
    quoted = set().union(*(_numbers(str(q["text"])) for q in good))
    stray = _numbers(answer) - quoted
    if stray:
        return ReaderResult(
            "bad_number", answer, good, detail=f"not in quotes: {sorted(stray)}"
        )
    return ReaderResult("verified", answer, good)


def _call(model: str, prompt: str, timeout: float) -> dict:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "format": "json",
        "think": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 400},
    }
    req = urllib.request.Request(
        f"{OLLAMA_URL}/api/chat",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 400:  # older Ollama does not know "think"
            body.pop("think")
            req = urllib.request.Request(
                f"{OLLAMA_URL}/api/chat",
                data=json.dumps(body).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        raise


def check(model: str = DEFAULT_MODEL, timeout: float = 5) -> str | None:
    """None when Ollama answers and has the model; otherwise what to fix."""
    try:
        with urllib.request.urlopen(f"{OLLAMA_URL}/api/tags", timeout=timeout) as r:
            names = {m["name"] for m in json.load(r).get("models", [])}
    except (OSError, ValueError, KeyError) as e:
        return (
            f"Ollama is not reachable at {OLLAMA_URL} ({type(e).__name__}). Start it, or set "
            "ENGMEM_OLLAMA_URL (for example http://127.0.0.1:11434)."
        )
    wanted = model if ":" in model else f"{model}:latest"
    if wanted not in names:
        return f"Ollama has no model '{model}'. Installed: {', '.join(sorted(names)) or 'none'}."
    return None


def read(
    question: str, hits: list[Hit], model: str = DEFAULT_MODEL, timeout: float = 120
) -> ReaderResult:
    if not hits:
        return ReaderResult("not_found", detail="no passages")
    passages = "\n".join(f"[{i}] {h.text}" for i, h in enumerate(hits, 1))
    t0 = time.perf_counter()
    try:
        with stage("read"):
            reply = _call(
                model, PROMPT.format(passages=passages, question=question), timeout
            )
            record_ai_call("engmem_reader")  # counted only when the model replied
        text = reply["message"]["content"]
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        result = verify(json.loads(text), hits)
    except (OSError, ValueError, KeyError) as e:
        result = ReaderResult("error", detail=f"{type(e).__name__}: {e}")
    result.seconds = time.perf_counter() - t0
    return result
