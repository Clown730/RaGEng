from __future__ import annotations

import os
from typing import Any

from fastapi import APIRouter, Depends, Header, HTTPException, status
from fastapi.security import OAuth2PasswordRequestForm
from pydantic import BaseModel, Field, field_validator
from sqlite3 import IntegrityError

from lightrag._version import __api_version__ as api_version_display
from lightrag._version import __version__ as core_version
from lightrag.api.auth import auth_handler
from lightrag.api.passwords import hash_password
from lightrag.api.user_roles import DEFAULT_USER_ROLES
from lightrag.api.utils_api import get_combined_auth_dependency


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1)
    password: str = Field(min_length=1)
    role: str = "guest"

    @field_validator("role")
    @classmethod
    def validate_role(cls, value: str) -> str:
        role = value.strip().lower()
        if role not in DEFAULT_USER_ROLES:
            allowed = ", ".join(DEFAULT_USER_ROLES)
            raise ValueError(f"role must be one of: {allowed}")
        return role


class RefreshRequest(BaseModel):
    refresh_token: str
    device_label: str = ""


class LogoutRequest(BaseModel):
    refresh_token: str | None = None
    all_sessions: bool = False


def _version_payload() -> dict[str, Any]:
    return {
        "core_version": core_version,
        "api_version": api_version_display,
        "webui_title": os.getenv("WEBUI_TITLE"),
        "webui_description": os.getenv("WEBUI_DESCRIPTION"),
    }


def _require_admin(token_info: dict[str, Any] | None) -> dict[str, Any]:
    if not token_info or token_info.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return token_info


def create_auth_routes(api_key: str | None = None) -> APIRouter:
    router = APIRouter()
    auth = get_combined_auth_dependency(api_key)

    @router.post("/admin/users", status_code=status.HTTP_201_CREATED)
    async def create_user(
        request: CreateUserRequest,
        token_info: dict[str, Any] = Depends(auth),
    ):
        admin = _require_admin(token_info)
        admin_user = auth_handler.get_user(admin["username"])
        if admin_user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Admin user not found",
            )
        try:
            user = auth_handler.users.create_user(
                request.username,
                hash_password(request.password),
                role=request.role,
                created_by_admin_id=admin_user.id,
            )
            auth_handler._refresh_auth_configured_cache()
        except IntegrityError as exc:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Username already exists",
            ) from exc
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail=str(exc)
            ) from exc
        return {"id": user.id, "username": user.username, "role": user.role}

    @router.post("/login")
    async def login(form_data: OAuth2PasswordRequestForm = Depends()):
        if not auth_handler.is_auth_configured():
            guest_token = auth_handler.create_token(
                username="guest", role="guest", metadata={"auth_mode": "disabled"}
            )
            return {
                "access_token": guest_token,
                "token_type": "bearer",
                "auth_mode": "disabled",
                "message": "Authentication is disabled. Using guest access.",
                **_version_payload(),
            }

        username = form_data.username
        if not auth_handler.verify_password(username, form_data.password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect credentials",
            )
        user = auth_handler.get_user(username)
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Incorrect credentials",
            )

        access_token = auth_handler.create_token(
            username=username,
            role=user.role,
            metadata={"auth_mode": "enabled", "user_id": user.id},
        )
        refresh_token, session_id = auth_handler.create_refresh_token(user.id)
        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "session_id": session_id,
            "token_type": "bearer",
            "auth_mode": "enabled",
            "role": user.role,
            **_version_payload(),
        }

    @router.post("/refresh")
    async def refresh(request: RefreshRequest):
        access, refresh_token, session_id, _username, role = (
            auth_handler.rotate_refresh_token(
                request.refresh_token, request.device_label
            )
        )
        return {
            "access_token": access,
            "refresh_token": refresh_token,
            "session_id": session_id,
            "token_type": "bearer",
            "auth_mode": "enabled",
            "role": role,
            **_version_payload(),
        }

    @router.post("/logout")
    async def logout(
        request: LogoutRequest,
        authorization: str | None = Header(default=None),
    ):
        revoked = 0
        if request.all_sessions:
            token_info = None
            if authorization and authorization.lower().startswith("bearer "):
                token_info = auth_handler.validate_token(authorization[7:].strip())
            if not token_info:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="No credentials provided. Please login.",
                )
            user = auth_handler.get_user(token_info["username"])
            if user is not None:
                revoked = auth_handler.users.revoke_user_tokens(user.id)
        elif request.refresh_token:
            revoked = 1 if auth_handler.users.revoke_refresh_token(
                request.refresh_token
            ) else 0
        return {"revoked": revoked}

    @router.get("/me")
    async def me(token_info: dict[str, Any] = Depends(auth)):
        return {
            "username": token_info["username"],
            "role": token_info.get("role", "user"),
            "metadata": token_info.get("metadata", {}),
        }

    @router.get("/sessions")
    async def sessions(token_info: dict[str, Any] = Depends(auth)):
        user = auth_handler.get_user(token_info["username"])
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
            )
        return {"sessions": auth_handler.users.list_sessions(user.id)}

    @router.delete("/sessions/{session_id}")
    async def revoke_session(
        session_id: int, token_info: dict[str, Any] = Depends(auth)
    ):
        user = auth_handler.get_user(token_info["username"])
        if user is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found"
            )
        revoked = auth_handler.users.revoke_refresh_token_by_id(session_id, user.id)
        if not revoked:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="Session not found"
            )
        return {"revoked": True}

    return router
