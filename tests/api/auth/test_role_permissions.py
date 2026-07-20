import importlib
import sys
from types import SimpleNamespace

import pytest
from fastapi import Depends, FastAPI, HTTPException
from fastapi.testclient import TestClient


def import_real_api_module(module_name: str):
    sys.modules.pop(module_name, None)

    package_name, _, child_name = module_name.rpartition(".")
    package = sys.modules.get(package_name)
    if package is not None and hasattr(package, child_name):
        delattr(package, child_name)

    return importlib.import_module(module_name)


def import_utils_api(monkeypatch, tmp_path):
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

    import_real_api_module("lightrag.api.auth")
    return import_real_api_module("lightrag.api.utils_api")


def test_write_roles_allow_admin_and_engineer(monkeypatch, tmp_path):
    utils_api = import_utils_api(monkeypatch, tmp_path)
    monkeypatch.setattr(utils_api.auth_handler, "is_auth_configured", lambda: True)

    assert utils_api.require_roles(
        {"role": "admin"}, utils_api.WRITE_USER_ROLES, "Write access"
    )
    assert utils_api.require_roles(
        {"role": "engineer"}, utils_api.WRITE_USER_ROLES, "Write access"
    )


def test_write_roles_reject_guest(monkeypatch, tmp_path):
    utils_api = import_utils_api(monkeypatch, tmp_path)
    monkeypatch.setattr(utils_api.auth_handler, "is_auth_configured", lambda: True)

    with pytest.raises(HTTPException) as exc_info:
        utils_api.require_roles(
            {"role": "guest"}, utils_api.WRITE_USER_ROLES, "Write access"
        )

    assert exc_info.value.status_code == 403
    assert "admin" in exc_info.value.detail
    assert "engineer" in exc_info.value.detail


def test_role_check_preserves_api_key_or_no_auth_access(monkeypatch, tmp_path):
    utils_api = import_utils_api(monkeypatch, tmp_path)
    monkeypatch.setattr(utils_api.auth_handler, "is_auth_configured", lambda: True)
    assert utils_api.require_roles(None, utils_api.WRITE_USER_ROLES, "Write access") is None

    monkeypatch.setattr(utils_api.auth_handler, "is_auth_configured", lambda: False)
    assert utils_api.require_roles(
        {"role": "guest"}, utils_api.WRITE_USER_ROLES, "Write access"
    )


def test_role_auth_dependency_rejects_guest_token(monkeypatch, tmp_path):
    utils_api = import_utils_api(monkeypatch, tmp_path)

    app = FastAPI()
    write_auth = utils_api.get_role_auth_dependency(
        None, utils_api.WRITE_USER_ROLES, "Write access"
    )

    @app.get("/write", dependencies=[Depends(write_auth)])
    async def write_route():
        return {"ok": True}

    engineer_token = utils_api.auth_handler.create_token(
        "engineer", role="engineer", metadata={"auth_mode": "password"}
    )
    guest_token = utils_api.auth_handler.create_token(
        "guest", role="guest", metadata={"auth_mode": "password"}
    )
    client = TestClient(app)

    engineer = client.get("/write", headers={"Authorization": f"Bearer {engineer_token}"})
    guest = client.get("/write", headers={"Authorization": f"Bearer {guest_token}"})

    assert engineer.status_code == 200
    assert guest.status_code == 403
