"""The engineering memory inside /query, /query/stream and /engmem/*."""

import json
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from engmem.codes.build import build_code_document
from engmem.projects.build import build_projects
from engmem.projects.store import ProjectStore
from engmem.service import EngmemService
from engmem.store.db import CodeStore
from tests.api.routes.test_user_role_query_routing import (
    import_real_api_module,
    load_query_routes,
)

pytestmark = pytest.mark.offline

ROOT = Path(__file__).resolve().parents[3]
DBR = ROOT / "resources" / "DBR"
ACI = [
    ROOT / "resources" / "ACI 318M-25-140-150.pdf",
    ROOT / "resources" / "test" / "ACI 318M-25-150-160.pdf",
]


@pytest.fixture(scope="module")
def engmem_db(tmp_path_factory):
    if not DBR.exists() or not all(p.exists() for p in ACI):
        pytest.skip("sample DBRs / ACI pages not present")
    db = tmp_path_factory.mktemp("engmem") / "engmem.sqlite"
    projects = ProjectStore(db)
    build_projects(projects, DBR)
    projects.close()
    codes = CodeStore(db)
    build_code_document(codes, "ACI318M-25", "ACI 318M", "2025", ACI)
    codes.close()
    return db


class FakeRag:
    def __init__(self):
        self.user_role_llm_funcs = {}
        self.calls = []

    async def get_docs_by_status(self, _status):
        return {}  # the old project-list shortcut finds nothing, so LightRAG answers

    async def aquery_llm(self, query, param, system_prompt=None, query_llm_func=None):
        self.calls.append(query)
        return {
            "data": {"references": [], "chunks": []},
            "metadata": {},
            "llm_response": {"content": "from lightrag", "is_streaming": False},
        }


@pytest.fixture
def client(monkeypatch, tmp_path, engmem_db):
    query_routes = load_query_routes(monkeypatch, tmp_path)
    engmem_routes = import_real_api_module("lightrag.api.routers.engmem_routes")

    async def fake_auth():
        return {"username": "eng", "role": "engineer", "metadata": {}}

    for module in (query_routes, engmem_routes):
        monkeypatch.setattr(
            module, "get_combined_auth_dependency", lambda _api_key=None: fake_auth
        )
    rag = FakeRag()
    service = EngmemService(engmem_db, enabled=True)
    app = FastAPI()
    app.include_router(query_routes.create_query_routes(rag, engmem=service))
    app.include_router(engmem_routes.create_engmem_routes(service))
    c = TestClient(app)
    c.rag, c.service = rag, service
    return c


def ask(client, q, conv="c1", **extra):
    r = client.post("/query", json={"query": q, "conversation_id": conv, **extra})
    assert r.status_code == 200
    return r.json()


def test_project_question_is_answered_without_lightrag(client):
    body = ask(client, "list all projects")
    assert (
        body["metadata"]["answered_by"] == "engmem"
        and body["metadata"]["ai_calls"] == 0
    )
    assert "Citizen School" in body["response"] and client.rag.calls == []


def test_follow_up_uses_the_same_conversation(client):
    ask(client, "Show me school projects we have done in Dubai", conv="thread-a")
    body = ask(client, "Which of those had piles?", conv="thread-a")
    assert "Indicated only" in body["response"] and "Citizen School" in body["response"]
    other = ask(client, "Which of those had piles?", conv="thread-b")
    assert "no earlier list" in other["response"]


def test_code_question_goes_to_the_clause_library(client):
    body = ask(client, "minimum flexural reinforcement for beams")
    assert body["metadata"]["intent"] == "code"
    assert "9.6.1.3" in body["response"] and "Complete" in body["response"]


def test_unplaced_question_and_bypass_fall_back_to_lightrag(client):
    assert ask(client, "tell me a joke")["response"] == "from lightrag"
    assert (
        ask(client, "list all projects", mode="bypass")["response"] == "from lightrag"
    )
    assert client.rag.calls == ["tell me a joke", "list all projects"]


def test_engmem_error_never_breaks_query(client, monkeypatch):
    def boom(*_a, **_k):
        raise RuntimeError("db locked")

    monkeypatch.setattr(client.service, "answer", boom)
    assert ask(client, "list all projects")["response"] == "from lightrag"


def test_stream_returns_one_message(client):
    r = client.post(
        "/query/stream", json={"query": "Does DMC have piles?", "conversation_id": "s"}
    )
    assert r.status_code == 200
    lines = [json.loads(line) for line in r.text.splitlines() if line.strip()]
    assert len(lines) == 1 and "Yes - confirmed" in lines[0]["response"]
    assert lines[0]["metadata"]["answered_by"] == "engmem"


def test_engmem_endpoints(client):
    status = client.get("/engmem/status").json()
    assert len(status["projects"]) == 5 and status["codes"] == ["ACI 318M (2025)"]
    assert (
        client.post("/engmem/chat", json={"question": "tell me a joke"}).json()[
            "handled"
        ]
        is False
    )
    handled = client.post(
        "/engmem/chat", json={"question": "list all projects", "conversation_id": "x"}
    ).json()
    assert handled["handled"] is True
    assert (
        client.post("/engmem/reset", json={"conversation_id": "x"}).json()["reset"]
        is True
    )


def test_fallback_off_never_reaches_lightrag(client):
    client.service.fallback_allowed = False
    body = ask(client, "tell me a joke")
    assert "switched off" in body["response"]
    assert body["metadata"]["answered_by"] == "engmem"
    assert ask(client, "list all projects", mode="bypass")["response"].startswith(
        "I could not place"
    )
    assert client.rag.calls == []
    assert "Citizen School" in ask(client, "list all projects")["response"]


def test_relative_db_path_is_taken_from_repo_root(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    service = EngmemService("data/engmem/engmem.sqlite", enabled=True)
    assert service.db_path.is_absolute()
    assert not str(service.db_path).startswith(str(tmp_path))


def test_missing_database_says_why(tmp_path):
    service = EngmemService(tmp_path / "none.sqlite", enabled=True)
    assert service.answer("list all projects", "c") is None
    assert "database not found" in service.last_miss
