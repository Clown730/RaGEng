import importlib


def test_build_user_role_llm_funcs_uses_only_configured_roles(monkeypatch):
    user_roles = importlib.import_module("lightrag.api.user_roles")
    monkeypatch.setenv("USERROLE_ENGINEER_LLM_MODEL", "engineer-model")

    calls = []

    def builder(role, meta):
        calls.append((role, meta))

        async def role_func(*_args, **_kwargs):
            return role

        return role_func

    funcs = user_roles.build_user_role_llm_funcs(builder)

    assert sorted(funcs) == ["engineer"]
    assert calls == [("engineer", {"model": "engineer-model"})]


def test_resolve_user_role_parser_engine(monkeypatch):
    user_roles = importlib.import_module("lightrag.api.user_roles")
    monkeypatch.setenv("USERROLE_ADMIN_PARSER", "docling")

    assert user_roles.resolve_user_role_parser_engine({"role": "admin"}) == "docling"
    assert user_roles.resolve_user_role_parser_engine({"role": "guest"}) is None
