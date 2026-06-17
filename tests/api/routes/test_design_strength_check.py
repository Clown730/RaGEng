import sys

from fastapi import FastAPI
from fastapi.testclient import TestClient


class FakeRag:
    def __init__(self):
        self.aquery_llm_calls = []
        self.design_prompts = []
        self.role_llm_funcs = {"query": self._design_check}

    async def aquery_llm(self, query, param):
        self.aquery_llm_calls.append((query, param))
        return {
            "status": "success",
            "message": "ok",
            "data": {
                "chunks": [
                    {
                        "content": "Design strength shall satisfy phi Mn >= Mu.",
                        "file_path": "ACI 318M-25-140-150.pdf",
                        "chunk_id": "chunk-1",
                        "reference_id": "1",
                    }
                ],
                "entities": [],
                "relationships": [],
                "references": [
                    {
                        "reference_id": "1",
                        "file_path": "ACI 318M-25-140-150.pdf",
                    }
                ],
            },
            "metadata": {},
            "llm_response": {
                "content": "Initial answer",
                "response_iterator": None,
                "is_streaming": False,
            },
        }

    async def _design_check(self, prompt, **kwargs):
        self.design_prompts.append((prompt, kwargs))
        return "CHECKED: phi Mn >= Mu is INSUFFICIENT DATA."


def _import_query_routes():
    original_argv = sys.argv.copy()
    try:
        sys.argv = ["lightrag-server"]
        from lightrag.api.routers import query_routes
    finally:
        sys.argv = original_argv
    return query_routes


def _client(fake_rag):
    query_routes = _import_query_routes()
    app = FastAPI()
    app.include_router(query_routes.create_query_routes(fake_rag))
    return TestClient(app)


def test_normalize_math_symbols_converts_latex_delimiters_and_symbols():
    query_routes = _import_query_routes()
    text = "$$\\phi S_n \\ge U $$ and $\\phi M_n \\ge M_u $"

    assert query_routes._normalize_math_symbols(text) == (
        "`\u03c6 S_n \u2265 U` and `\u03c6 M_n \u2265 M_u`"
    )


def test_query_runs_design_strength_second_pass_when_enabled():
    fake_rag = FakeRag()
    client = _client(fake_rag)

    response = client.post(
        "/query",
        json={
            "query": "Check the design strength equation phi Mn >= Mu",
            "design_strength_check": True,
        },
    )

    assert response.status_code == 200
    assert response.json()["response"] == "CHECKED: phi Mn >= Mu is INSUFFICIENT DATA."
    assert len(fake_rag.aquery_llm_calls) == 1
    assert len(fake_rag.design_prompts) == 1
    assert "retrieved_data" in fake_rag.design_prompts[0][0]
    assert fake_rag.design_prompts[0][1]["stream"] is False


def test_query_can_disable_design_strength_second_pass():
    fake_rag = FakeRag()
    client = _client(fake_rag)

    response = client.post(
        "/query",
        json={
            "query": "Check the design strength equation phi Mn >= Mu",
            "design_strength_check": False,
        },
    )

    assert response.status_code == 200
    assert response.json()["response"] == "Initial answer"
    assert fake_rag.design_prompts == []


def test_general_design_strength_conditions_question_does_not_auto_check():
    fake_rag = FakeRag()
    client = _client(fake_rag)

    response = client.post(
        "/query",
        json={
            "query": "What conditions must design strength satisfy for design strength",
        },
    )

    assert response.status_code == 200
    assert response.json()["response"] == "Initial answer"
    assert fake_rag.design_prompts == []


def test_stream_design_strength_check_returns_single_ndjson_response():
    fake_rag = FakeRag()
    client = _client(fake_rag)

    response = client.post(
        "/query/stream",
        json={
            "query": "For ACI, check whether phi Mn >= Mu shall pass",
            "stream": True,
        },
    )

    assert response.status_code == 200
    lines = [line for line in response.text.splitlines() if line]
    assert len(lines) == 1
    assert "CHECKED: phi Mn >= Mu is INSUFFICIENT DATA." in lines[0]
    assert fake_rag.aquery_llm_calls[0][1].stream is False
