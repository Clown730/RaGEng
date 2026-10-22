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

from engmem.projects.passages import Hit, split_digits
from lightrag.ai_call_trace import record_ai_call, stage

OLLAMA_URL = os.getenv("ENGMEM_OLLAMA_URL", "http://localhost:11434")
DEFAULT_MODEL = os.getenv("ENGMEM_READER_MODEL", "qwen3:8b")
COVERAGE = 0.6  # share of the question's words one quote must contain

PROMPTS = {
    "v1": """You answer a question about an engineering project using ONLY the numbered passages.
Rules:
- If the passages do not state the answer, set "found" to false and leave "answer" empty.
- Never use outside knowledge. Never guess a number.
- "quotes" must be copied exactly, word for word, from the passage you name.
Return JSON only: {{"found": true|false, "answer": "<one or two sentences>", "quotes": [{{"n": <passage number>, "text": "<exact quote>"}}]}}

Passages:
{passages}

Question: {question}
""",
    # v2 asks for the exact quantity the question names, every value with its
    # label, and accepts different wording ("considered", "limited to").
    "v2": """You answer a question about an engineering project using ONLY the numbered passages.
Rules:
- Answer the exact quantity the question names (for "basic wind speed" use the sentence that says "basic wind speed", not a nearby factor).
- If the passages give several values, list each one with its label.
- A value stated with different wording still counts ("considered", "adopted", "limited to", "will be provided").
- If the passages really do not state it, set "found" to false and leave "answer" empty. Never use outside knowledge. Never guess.
- Do not name a project, place or company that is not written in the quoted passage.
- "quotes" must be copied exactly, word for word, from the passage you name.
Return JSON only: {{"found": true|false, "answer": "<one or two sentences>", "quotes": [{{"n": <passage number>, "text": "<exact quote>"}}]}}

Passages:
{passages}

Question: {question}
""",
}


@dataclass
class ReaderResult:
    verdict: str  # verified | not_found | bad_quote | bad_number | weak_quote | bad_name | error
    answer: str = ""
    quotes: list[dict] = field(default_factory=list)
    seconds: float = 0.0
    detail: str = ""


def _norm(text: str) -> str:
    return re.sub(r"\s+", "", text.lower())


def _numbers(text: str) -> set[str]:
    return set(re.findall(r"\d+(?:\.\d+)?", text))


def _stems_present(text: str, stems: list[str]) -> int:
    body = split_digits(text).lower()
    return sum(1 for st in stems if re.search(rf"\b{re.escape(st)}", body))


def verify(
    parsed: dict,
    hits: list[Hit],
    terms: list[str] | None = None,
    question: str = "",
) -> ReaderResult:
    """The model's claim is accepted only when the source backs it.

    Checks, all by code: every quote is in the passage it names; every number
    in the answer is in a quote; a quote covers most of the question's key
    words (so a nearby but different quantity is rejected); and no capitalised
    name appears in the answer that is not in a quote or the question."""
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
    quoted_text = " ".join(str(q["text"]) for q in good)
    stray = _numbers(answer) - _numbers(quoted_text)
    if stray:
        return ReaderResult(
            "bad_number", answer, good, detail=f"not in quotes: {sorted(stray)}"
        )
    if terms:
        stems = [t.rstrip("s") for t in terms]
        weak = _weak_support(answer, good, stems)
        if weak:
            return ReaderResult("weak_quote", answer, good, detail=weak)
    allowed = _flat_words(quoted_text) | _flat_words(question)
    invented = [w for w in _names(answer) if not _known(w, allowed)]
    if invented:
        return ReaderResult(
            "bad_name", answer, good, detail=f"not in quotes: {invented[:4]}"
        )
    return ReaderResult("verified", answer, good)


def _known(word: str, allowed: set[str]) -> bool:
    """A name is known if it is in the source as written or as split into
    letters and digits ("V700" is "v" + "700" in the split text)."""
    parts = _flat_words(word)
    return word.lower() in allowed or all(p in allowed for p in parts)


def _sentences_of(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.;])\s+|\n", text) if x.strip()]


def _weak_support(answer: str, quotes: list[dict], stems: list[str]) -> str:
    """Empty when the answer is backed; otherwise why not. Each number in the
    answer must sit in a quoted sentence that holds most of the question's
    words, so "Wind Factor 51 m/s" cannot answer "basic wind speed" when
    "basic wind speed of 45 m/s" is in the same passage. Without numbers, one
    quote must hold most of the question's words."""
    sentences = [x for q in quotes for x in _sentences_of(str(q["text"]))]
    numbers = _numbers(answer)
    need = COVERAGE * len(stems)
    if not numbers:
        best = max(_stems_present(str(q["text"]), stems) for q in quotes)
        return "" if best >= need else f"no quote covers the question's words {stems}"
    for n in sorted(numbers):
        homes = [x for x in sentences if n in _numbers(x)]
        if homes and max(_stems_present(x, stems) for x in homes) < need:
            return (
                f"the sentence holding {n} does not cover the question's words {stems}"
            )
    return ""


def _flat_words(text: str) -> set[str]:
    return {w.lower() for w in re.findall(r"[A-Za-z0-9]+", split_digits(text))}


def _names(answer: str) -> list[str]:
    """Capitalised or all-caps words after the first one: names, places, codes."""
    words = re.findall(r"[A-Za-z][A-Za-z0-9]+", answer)[1:]
    return [w for w in words if w[0].isupper() and len(w) >= 2]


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
    question: str,
    hits: list[Hit],
    model: str = DEFAULT_MODEL,
    timeout: float = 120,
    terms: list[str] | None = None,
    prompt: str = "v1",
) -> ReaderResult:
    if not hits:
        return ReaderResult("not_found", detail="no passages")
    passages = "\n".join(f"[{i}] {h.text}" for i, h in enumerate(hits, 1))
    t0 = time.perf_counter()
    try:
        with stage("read"):
            reply = _call(
                model,
                PROMPTS[prompt].format(passages=passages, question=question),
                timeout,
            )
            record_ai_call("engmem_reader")  # counted only when the model replied
        text = reply["message"]["content"]
        text = re.sub(r"<think>.*?</think>", "", text, flags=re.S).strip()
        result = verify(json.loads(text), hits, terms, question)
    except (OSError, ValueError, KeyError) as e:
        result = ReaderResult("error", detail=f"{type(e).__name__}: {e}")
    result.seconds = time.perf_counter() - t0
    return result
