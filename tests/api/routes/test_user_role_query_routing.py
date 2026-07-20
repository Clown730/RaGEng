import importlib
import sys
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient


async def engineer_llm(*_args, **_kwargs):
    return "engineer"


class FakeRag:
    def __init__(self):
        self.user_role_llm_funcs = {"engineer": engineer_llm}
        self.calls = []

    async def aquery_llm(self, query, param, system_prompt=None, query_llm_func=None):
        self.calls.append(
            {
                "query": query,
                "param": param,
                "system_prompt": system_prompt,
                "query_llm_func": query_llm_func,
            }
        )
        return {
            "status": "success",
            "message": "ok",
            "data": {"references": [], "chunks": []},
            "metadata": {},
            "llm_response": {
                "content": "role routed",
                "response_iterator": None,
                "is_streaming": False,
            },
        }


def import_real_api_module(module_name: str):
    sys.modules.pop(module_name, None)

    package_name, _, child_name = module_name.rpartition(".")
    package = sys.modules.get(package_name)
    if package is not None and hasattr(package, child_name):
        delattr(package, child_name)

    return importlib.import_module(module_name)


def load_query_routes(monkeypatch, tmp_path):
    monkeypatch.setenv("LIGHTRAG_AUTH_DB_PATH", str(tmp_path / "auth.sqlite"))
    config = import_real_api_module("lightrag.api.config")
    monkeypatch.setattr(
        config,
        "global_args",
        SimpleNamespace(
            token_secret="test-jwt-secret",
            jwt_algorithm="HS256",
            token_expire_hours=48,
            guest_token_expire_hours=24,
            auth_accounts="",
            working_dir=str(tmp_path),
            whitelist_paths="/health,/api/*",
            token_auto_renew=False,
            token_renew_threshold=0.5,
        ),
    )
    import_real_api_module("lightrag.api.auth")
    import_real_api_module("lightrag.api.utils_api")
    return import_real_api_module("lightrag.api.routers.query_routes")


def test_query_uses_authenticated_role_llm(monkeypatch, tmp_path):
    query_routes = load_query_routes(monkeypatch, tmp_path)

    async def fake_auth():
        return {"username": "eng", "role": "engineer", "metadata": {}}

    monkeypatch.setattr(
        query_routes,
        "get_combined_auth_dependency",
        lambda _api_key=None: fake_auth,
    )

    rag = FakeRag()
    app = FastAPI()
    app.include_router(query_routes.create_query_routes(rag))
    client = TestClient(app)

    response = client.post("/query", json={"query": "tell me about beams"})

    assert response.status_code == 200
    assert response.json()["response"] == "role routed"
    assert rag.calls[0]["query_llm_func"] is engineer_llm


def test_query_falls_back_without_role_override(monkeypatch, tmp_path):
    query_routes = load_query_routes(monkeypatch, tmp_path)

    async def fake_auth():
        return {"username": "guest", "role": "guest", "metadata": {}}

    monkeypatch.setattr(
        query_routes,
        "get_combined_auth_dependency",
        lambda _api_key=None: fake_auth,
    )

    rag = SimpleNamespace(user_role_llm_funcs={}, calls=[])

    async def aquery_llm(query, param, system_prompt=None, query_llm_func=None):
        rag.calls.append(query_llm_func)
        return {
            "data": {"references": [], "chunks": []},
            "llm_response": {"content": "default", "is_streaming": False},
        }

    rag.aquery_llm = aquery_llm

    app = FastAPI()
    app.include_router(query_routes.create_query_routes(rag))
    client = TestClient(app)

    response = client.post("/query", json={"query": "tell me about slabs"})

    assert response.status_code == 200
    assert rag.calls == [None]


def test_query_uses_parser_variant_rag(monkeypatch, tmp_path):
    query_routes = load_query_routes(monkeypatch, tmp_path)
    monkeypatch.setenv("USERROLE_ENGINEER_PARSER", "mineru")

    async def fake_auth():
        return {"username": "eng", "role": "engineer", "metadata": {}}

    monkeypatch.setattr(
        query_routes,
        "get_combined_auth_dependency",
        lambda _api_key=None: fake_auth,
    )

    primary = SimpleNamespace(user_role_llm_funcs={}, calls=[])
    variant = SimpleNamespace(calls=[])

    async def primary_aquery_llm(query, param):
        primary.calls.append(query)
        return {
            "data": {"references": [], "chunks": []},
            "llm_response": {"content": "primary", "is_streaming": False},
        }

    async def variant_aquery_llm(query, param):
        variant.calls.append(query)
        return {
            "data": {"references": [], "chunks": []},
            "llm_response": {"content": "variant", "is_streaming": False},
        }

    primary.aquery_llm = primary_aquery_llm
    variant.aquery_llm = variant_aquery_llm
    primary.parser_variant_rags = {"mineru": variant}

    app = FastAPI()
    app.include_router(query_routes.create_query_routes(primary))
    client = TestClient(app)

    response = client.post("/query", json={"query": "tell me about columns"})

    assert response.status_code == 200
    assert response.json()["response"] == "variant"
    assert primary.calls == []
    assert variant.calls == ["tell me about columns"]


def test_query_falls_back_when_preferred_variant_has_no_docs(monkeypatch, tmp_path):
    query_routes = load_query_routes(monkeypatch, tmp_path)
    monkeypatch.setenv("USERROLE_ENGINEER_PARSER", "mineru")

    async def fake_auth():
        return {"username": "eng", "role": "engineer", "metadata": {}}

    monkeypatch.setattr(
        query_routes,
        "get_combined_auth_dependency",
        lambda _api_key=None: fake_auth,
    )

    primary = SimpleNamespace(user_role_llm_funcs={}, calls=[], workspace="default")
    variant = SimpleNamespace(calls=[], workspace="default__parser_mineru")

    async def primary_get_docs_by_status(_status):
        return {"doc-1": object()}

    async def variant_get_docs_by_status(_status):
        return {}

    async def primary_aquery_llm(query, param):
        primary.calls.append(query)
        return {
            "data": {"references": [], "chunks": []},
            "metadata": {},
            "llm_response": {"content": "primary fallback", "is_streaming": False},
        }

    async def variant_aquery_llm(query, param):
        variant.calls.append(query)
        return {
            "data": {"references": [], "chunks": []},
            "metadata": {},
            "llm_response": {"content": "variant", "is_streaming": False},
        }

    primary.get_docs_by_status = primary_get_docs_by_status
    primary.aquery_llm = primary_aquery_llm
    primary.parser_variant_rags = {"mineru": variant}
    variant.get_docs_by_status = variant_get_docs_by_status
    variant.aquery_llm = variant_aquery_llm

    app = FastAPI()
    app.include_router(query_routes.create_query_routes(primary))
    client = TestClient(app)

    response = client.post("/query", json={"query": "tell me about columns"})

    assert response.status_code == 200
    body = response.json()
    assert body["response"] == "primary fallback"
    assert primary.calls == ["tell me about columns"]
    assert variant.calls == []
    parser_meta = body["metadata"]["parser_variant"]
    assert parser_meta["preferred_parser_engine"] == "mineru"
    assert parser_meta["selected_parser_engine"] == "legacy"
    assert parser_meta["fallback"] is True
    assert (
        parser_meta["fallback_reason"]
        == "preferred_variant_has_no_processed_docs"
    )
