"""Per-request stage timing and AI-call counting.

Phase 0 measurement: shows where query and ingestion time goes and how many
model calls each request makes, before anything is optimized. Everything is a
no-op when no trace is active, except the process-wide call counter.

Usage::

    with start_trace("query"):
        with stage("keywords"):
            ...  # model calls made here are counted against the stage

Model calls are counted where they are *submitted* (in the caller's task), so
the count follows the request even though the priority queue runs the call
in a worker task.
"""

from __future__ import annotations

import time
from collections import Counter
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from functools import wraps
from typing import Any, Callable, Iterator

from lightrag.utils import logger


@dataclass
class StageTiming:
    name: str
    seconds: float
    ai_calls: int


@dataclass
class Trace:
    name: str
    started: float = field(default_factory=time.perf_counter)
    stages: list[StageTiming] = field(default_factory=list)
    ai_calls: Counter[str] = field(default_factory=Counter)
    total_seconds: float | None = None

    @property
    def ai_call_total(self) -> int:
        return sum(self.ai_calls.values())

    def as_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "total_seconds": self.total_seconds,
            "stages": [
                {"name": s.name, "seconds": s.seconds, "ai_calls": s.ai_calls}
                for s in self.stages
            ],
            "ai_calls": dict(self.ai_calls),
        }

    def summary(self) -> str:
        total = self.total_seconds
        if total is None:
            total = time.perf_counter() - self.started
        parts = [f"[trace] {self.name} {total:.2f}s"]
        for s in self.stages:
            parts.append(f"{s.name} {s.seconds:.2f}s ({s.ai_calls} AI)")
        calls = ", ".join(f"{k}={v}" for k, v in sorted(self.ai_calls.items()))
        parts.append(
            f"AI calls: {self.ai_call_total}" + (f" [{calls}]" if calls else "")
        )
        return " | ".join(parts)


_current: ContextVar[Trace | None] = ContextVar("lightrag_ai_call_trace", default=None)
_process_calls: Counter[str] = Counter()


def current_trace() -> Trace | None:
    return _current.get()


@contextmanager
def start_trace(name: str, *, log: bool = True) -> Iterator[Trace]:
    trace = Trace(name)
    token = _current.set(trace)
    try:
        yield trace
    finally:
        trace.total_seconds = time.perf_counter() - trace.started
        _current.reset(token)
        if log:
            logger.info(trace.summary())


@contextmanager
def stage(name: str) -> Iterator[None]:
    trace = _current.get()
    if trace is None:
        yield
        return
    calls_before = trace.ai_call_total
    t0 = time.perf_counter()
    try:
        yield
    finally:
        trace.stages.append(
            StageTiming(
                name, time.perf_counter() - t0, trace.ai_call_total - calls_before
            )
        )


def record_ai_call(role: str) -> None:
    _process_calls[role] += 1
    trace = _current.get()
    if trace is not None:
        trace.ai_calls[role] += 1


def process_ai_call_counts() -> dict[str, int]:
    """Model calls submitted since process start, by role."""
    return dict(_process_calls)


def ai_call_delta(before: dict[str, int]) -> dict[str, int]:
    """Calls per role made since ``before`` (a ``process_ai_call_counts()`` snapshot)."""
    now = process_ai_call_counts()
    return {k: v - before.get(k, 0) for k, v in now.items() if v - before.get(k, 0)}


def count_ai_calls(role: str, func: Callable[..., Any]) -> Callable[..., Any]:
    """Wrap an async model function so each call is counted under ``role``.

    ``functools.wraps`` copies the wrapped function's ``__dict__``, so helper
    attributes set by ``priority_limit_async_func_call`` (``shutdown``,
    ``get_queue_stats``...) stay reachable on the wrapper.
    """

    @wraps(func)
    async def counted(*args: Any, **kwargs: Any) -> Any:
        record_ai_call(role)
        return await func(*args, **kwargs)

    return counted
