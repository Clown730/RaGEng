import importlib
import sys
from types import SimpleNamespace

from fastapi import FastAPI
from fastapi.testclient import TestClient


def import_real_api_module(module_name: str):
    sys.modules.pop(module_name, None)

    package_name, _, child_name = module_name.rpartition(".")
    package = sys.modules.get(package_name)
    if package is not None and hasattr(package, child_name):
        delattr(package, child_name)

    return importlib.import_module(module_name)


def build_client(monkeypatch, tmp_path):
    monkeypatch.setenv("LIGHTRAG_AUTH_DB_PATH", str(tmp_path / "auth.sqlite"))
    monkeypatch.setenv("BOOTSTRAP_ADMIN_USERNAME", "admin")
    monkeypatch.setenv("BOOTSTRAP_ADMIN_PASSWORD", "admin_pass")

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

    auth_module = import_real_api_module("lightrag.api.auth")
    import_real_api_module("lightrag.api.utils_api")
    routes_module = import_real_api_module("lightrag.api.routers.auth_routes")

    app = FastAPI()
    app.include_router(routes_module.create_auth_routes())
    return TestClient(app), auth_module


def test_login_refresh_sessions_and_logout(monkeypatch, tmp_path):
    client, _auth_module = build_client(monkeypatch, tmp_path)

    login = client.post(
        "/login",
        data={"username": "admin", "password": "admin_pass"},
    )

    assert login.status_code == 200
    login_body = login.json()
    assert login_body["access_token"]
    assert login_body["refresh_token"]
    assert login_body["role"] == "admin"

    headers = {"Authorization": f"Bearer {login_body['access_token']}"}
    me = client.get("/me", headers=headers)
    assert me.status_code == 200
    assert me.json()["username"] == "admin"
    assert me.json()["role"] == "admin"

    refresh = client.post(
        "/refresh", json={"refresh_token": login_body["refresh_token"]}
    )
    assert refresh.status_code == 200
    refresh_body = refresh.json()
    assert refresh_body["access_token"]
    assert refresh_body["refresh_token"] != login_body["refresh_token"]

    replay = client.post(
        "/refresh", json={"refresh_token": login_body["refresh_token"]}
    )
    assert replay.status_code == 401

    login_again = client.post(
        "/login",
        data={"username": "admin", "password": "admin_pass"},
    ).json()
    headers = {"Authorization": f"Bearer {login_again['access_token']}"}
    sessions = client.get("/sessions", headers=headers)
    assert sessions.status_code == 200
    assert sessions.json()["sessions"]

    logout = client.post(
        "/logout",
        json={"refresh_token": login_again["refresh_token"]},
        headers=headers,
    )
    assert logout.status_code == 200
    assert logout.json()["revoked"] == 1


def test_admin_can_create_user(monkeypatch, tmp_path):
    client, _auth_module = build_client(monkeypatch, tmp_path)
    login_body = client.post(
        "/login",
        data={"username": "admin", "password": "admin_pass"},
    ).json()

    created = client.post(
        "/admin/users",
        json={"username": "engineer", "password": "eng_pass", "role": "engineer"},
        headers={"Authorization": f"Bearer {login_body['access_token']}"},
    )
    assert created.status_code == 201
    assert created.json()["role"] == "engineer"

    user_login = client.post(
        "/login",
        data={"username": "engineer", "password": "eng_pass"},
    )
    assert user_login.status_code == 200
    assert user_login.json()["role"] == "engineer"


def test_admin_create_user_rejects_unknown_role(monkeypatch, tmp_path):
    client, _auth_module = build_client(monkeypatch, tmp_path)
    login_body = client.post(
        "/login",
        data={"username": "admin", "password": "admin_pass"},
    ).json()

    created = client.post(
        "/admin/users",
        json={"username": "typo", "password": "pass", "role": "enginerr"},
        headers={"Authorization": f"Bearer {login_body['access_token']}"},
    )

    assert created.status_code == 422
