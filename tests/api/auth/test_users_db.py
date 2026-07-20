from lightrag.api.db.users_db import UsersRepo
from lightrag.api.passwords import hash_password


def test_refresh_token_rotation_rejects_reuse(tmp_path):
    repo = UsersRepo(str(tmp_path / "auth.sqlite"))
    user = repo.create_user("admin", hash_password("secret"), role="admin")
    refresh, first = repo.create_refresh_token(user.id)

    new_refresh, second, rotated_user = repo.rotate_refresh_token(refresh)

    assert second.id != first.id
    assert new_refresh != refresh
    assert rotated_user.username == "admin"

    try:
        repo.rotate_refresh_token(refresh)
    except ValueError as exc:
        assert str(exc) == "refresh_token_reuse_detected"
    else:
        raise AssertionError("expected refresh token reuse detection")

    sessions = repo.list_sessions(user.id)
    assert all(session["revoked_at"] is not None for session in sessions)


def test_legacy_accounts_migrate_once(tmp_path):
    repo = UsersRepo(str(tmp_path / "auth.sqlite"))

    assert repo.migrate_legacy_accounts({"admin": "plain"}) == 1
    assert repo.migrate_legacy_accounts({"admin": "plain"}) == 0

    user = repo.get_user_by_username("admin")
    assert user is not None
    assert user.role == "user"
