"""Offline tests for per-request stage timing and AI-call counting."""

import asyncio

import numpy as np
import pytest

from lightrag import LightRAG
from lightrag.ai_call_trace import (
    ai_call_delta,
    count_ai_calls,
    current_trace,
    process_ai_call_counts,
    record_ai_call,
    stage,
    start_trace,
)
from lightrag.utils import EmbeddingFunc, Tokenizer, priority_limit_async_func_call

pytestmark = pytest.mark.offline


class _SimpleTokenizerImpl:
    def encode(self, content: str) -> list[int]:
        return [ord(ch) for ch in content]

    def decode(self, tokens: list[int]) -> str:
        return "".join(chr(t) for t in tokens)


async def _mock_embedding(texts: list[str]) -> np.ndarray:
    return np.random.rand(len(texts), 16)


async def _base_llm(*args, **kwargs) -> str:
    return "base"


def test_stage_records_time_and_calls_per_stage():
    with start_trace("query", log=False) as trace:
        with stage("keywords"):
            record_ai_call("keyword")
        with stage("retrieval"):
            pass
        with stage("answer"):
            record_ai_call("query")
            record_ai_call("query")

    assert [s.name for s in trace.stages] == ["keywords", "retrieval", "answer"]
    assert [s.ai_calls for s in trace.stages] == [1, 0, 2]
    assert dict(trace.ai_calls) == {"keyword": 1, "query": 2}
    assert trace.total_seconds is not None and trace.total_seconds >= 0
    assert "AI calls: 3" in trace.summary()
    assert current_trace() is None


def test_without_trace_only_process_counter_moves():
    before = process_ai_call_counts()
    with stage("ignored"):
        record_ai_call("extract")
    assert current_trace() is None
    assert ai_call_delta(before) == {"extract": 1}


def test_count_ai_calls_keeps_wrapper_attributes():
    async def fn():
        return "ok"

    async def shutdown(graceful=True):
        return None

    fn.shutdown = shutdown
    counted = count_ai_calls("query", fn)
    assert counted.shutdown is shutdown

    with start_trace("t", log=False) as trace:
        assert asyncio.run(counted()) == "ok"
    assert trace.ai_calls["query"] == 1


@pytest.mark.asyncio
async def test_call_through_priority_queue_counts_in_caller_trace():
    async def raw(prompt):
        return prompt

    queued = priority_limit_async_func_call(1, queue_name="trace-test")(raw)
    counted = count_ai_calls("extract", queued)
    try:
        with start_trace("t", log=False) as trace:
            assert await counted("x") == "x"
        assert trace.ai_calls["extract"] == 1
    finally:
        await queued.shutdown(graceful=True)


@pytest.mark.asyncio
async def test_lightrag_role_funcs_are_counted(tmp_path):
    rag = LightRAG(
        working_dir=str(tmp_path / "trace"),
        workspace="trace",
        llm_model_func=_base_llm,
        embedding_func=EmbeddingFunc(
            embedding_dim=16, max_token_size=4096, func=_mock_embedding
        ),
        tokenizer=Tokenizer("mock-tokenizer", _SimpleTokenizerImpl()),
    )
    with start_trace("q", log=False) as trace:
        assert await rag.role_llm_funcs["keyword"]("p") == "base"
        assert await rag.role_llm_funcs["query"]("p") == "base"
    assert dict(trace.ai_calls) == {"keyword": 1, "query": 1}
    # Queue status helpers still resolve through the counting wrapper.
    status = await rag.get_llm_queue_status()
    assert "query" in status
