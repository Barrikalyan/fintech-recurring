from datetime import datetime, timedelta, timezone
import json
import uuid

from fastapi.testclient import TestClient
import jwt
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import Settings, settings
from app.core.security import create_access_token, hash_refresh_token
from app.models import AuditLog, RefreshToken, User
from app.main import app, create_app


def test_app_refuses_short_jwt_secret() -> None:
    with pytest.raises(ValidationError):
        Settings(
            jwt_secret="too-short-secret",
            database_url="postgresql://u:p@localhost/db",
        )


def test_app_refuses_wildcard_cors_origin() -> None:
    with pytest.raises(ValidationError):
        Settings(
            jwt_secret="a" * 40,
            cors_origins="*",
            database_url="postgresql://u:p@localhost/db",
        )


def test_register_success_and_argon2_storage(
    override_get_db: None,
    db_session: Session,
) -> None:
    client = TestClient(app)
    raw_password = "StrongPassword123!"
    res = client.post(
        "/auth/register",
        json={
            "name": "Aarav Sharma",
            "email": "Aarav.Sharma@Example.COM",
            "password": raw_password,
        },
    )
    assert res.status_code == 201
    body = res.json()
    assert body["name"] == "Aarav Sharma"
    assert body["email"] == "aarav.sharma@example.com"
    assert "password_hash" not in body
    assert "password" not in body

    stored_user = db_session.scalar(
        select(User).where(func.lower(User.email) == "aarav.sharma@example.com")
    )
    assert stored_user is not None
    assert stored_user.password_hash.startswith("$argon2")
    assert stored_user.password_hash != raw_password

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.user_id == stored_user.id,
            AuditLog.action == "REGISTER",
        )
    )
    assert audit is not None
    serialized_details = json.dumps(audit.details or {})
    assert raw_password not in serialized_details
    assert "aarav.sharma@example.com" not in serialized_details


def test_register_duplicate_email_case_insensitive_returns_409(
    override_get_db: None,
) -> None:
    client = TestClient(app)
    first = client.post(
        "/auth/register",
        json={"name": "User One", "email": "dup.auth@example.com", "password": "Password123!"},
    )
    assert first.status_code == 201

    second = client.post(
        "/auth/register",
        json={"name": "User Two", "email": "DUP.AUTH@Example.com", "password": "Password123!"},
    )
    assert second.status_code == 409
    assert second.json()["code"] == "EMAIL_ALREADY_EXISTS"


@pytest.mark.parametrize(
    "payload",
    [
        {"name": "Valid", "email": "weak@example.com", "password": "short"},
        {"name": "Valid", "email": "not-an-email", "password": "ValidPassword123!"},
        {"name": "   ", "email": "blank@example.com", "password": "ValidPassword123!"},
    ],
)
def test_register_invalid_input_returns_422(
    override_get_db: None,
    payload: dict[str, str],
) -> None:
    client = TestClient(app)
    res = client.post("/auth/register", json=payload)
    assert res.status_code == 422
    assert res.json()["code"] == "VALIDATION_ERROR"


def test_login_success_sets_httponly_cookie_and_hashes_refresh_token(
    override_get_db: None,
    db_session: Session,
) -> None:
    client = TestClient(app)
    password = "LoginSecret123!"
    reg = client.post(
        "/auth/register",
        json={"name": "Login User", "email": "login.user@example.com", "password": password},
    )
    assert reg.status_code == 201

    res = client.post(
        "/auth/login",
        json={"email": "login.user@example.com", "password": password},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["token_type"] == "bearer"
    assert "access_token" in body
    assert "refresh_token" not in body
    assert body["user"]["email"] == "login.user@example.com"

    set_cookie_header = res.headers.get("set-cookie", "")
    assert "refresh_token=" in set_cookie_header
    assert "HttpOnly" in set_cookie_header
    assert "Path=/auth" in set_cookie_header

    raw_cookie = res.cookies.get("refresh_token")
    assert raw_cookie is not None

    token_row = db_session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_cookie))
    )
    assert token_row is not None
    assert token_row.token_hash != raw_cookie
    assert len(token_row.token_hash) == 64

    audit = db_session.scalar(
        select(AuditLog).where(
            AuditLog.user_id == token_row.user_id,
            AuditLog.action == "LOGIN_SUCCESS",
        )
    )
    assert audit is not None


def test_login_wrong_password_unknown_email_and_inactive_identical_401(
    override_get_db: None,
    db_session: Session,
) -> None:
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"name": "Active User", "email": "active.user@example.com", "password": "Password123!"},
    )
    client.post(
        "/auth/register",
        json={"name": "Inactive User", "email": "inactive.user@example.com", "password": "Password123!"},
    )
    inactive = db_session.scalar(select(User).where(User.email == "inactive.user@example.com"))
    assert inactive is not None
    inactive.is_active = False
    db_session.commit()

    unknown_res = client.post(
        "/auth/login",
        json={"email": "nobody@example.com", "password": "Password123!"},
    )
    wrong_pw_res = client.post(
        "/auth/login",
        json={"email": "active.user@example.com", "password": "WrongPassword!"},
    )
    inactive_res = client.post(
        "/auth/login",
        json={"email": "inactive.user@example.com", "password": "Password123!"},
    )

    assert unknown_res.status_code == 401
    assert wrong_pw_res.status_code == 401
    assert inactive_res.status_code == 401
    assert unknown_res.json() == wrong_pw_res.json() == inactive_res.json()

    failed_audits = db_session.scalars(
        select(AuditLog).where(AuditLog.action == "LOGIN_FAILED")
    ).all()
    assert len(failed_audits) >= 3
    for entry in failed_audits:
        dumped = json.dumps(entry.details or {})
        assert "WrongPassword!" not in dumped
        assert "nobody@example.com" not in dumped


def test_auth_me_valid_expired_tampered_wrong_type_and_missing_tokens(
    override_get_db: None,
) -> None:
    client = TestClient(app)
    reg = client.post(
        "/auth/register",
        json={"name": "Me User", "email": "me.user@example.com", "password": "Password123!"},
    )
    user_id = reg.json()["id"]

    login_res = client.post(
        "/auth/login",
        json={"email": "me.user@example.com", "password": "Password123!"},
    )
    valid_token = login_res.json()["access_token"]

    # Valid token
    ok_res = client.get("/auth/me", headers={"Authorization": f"Bearer {valid_token}"})
    assert ok_res.status_code == 200
    assert ok_res.json()["email"] == "me.user@example.com"

    # Missing token
    missing_res = client.get("/auth/me")
    assert missing_res.status_code == 401
    assert "Bearer" in missing_res.headers.get("www-authenticate", "")

    # Expired token
    expired_token, _ = create_access_token(user_id, expires_minutes=-5)
    expired_res = client.get("/auth/me", headers={"Authorization": f"Bearer {expired_token}"})
    assert expired_res.status_code == 401
    assert "Bearer" in expired_res.headers.get("www-authenticate", "")

    # Tampered token
    tampered_token = valid_token[:-4] + "xxxx"
    tampered_res = client.get("/auth/me", headers={"Authorization": f"Bearer {tampered_token}"})
    assert tampered_res.status_code == 401

    # Wrong token type (type != "access")
    now = datetime.now(timezone.utc)
    wrong_type_token = jwt.encode(
        {
            "sub": user_id,
            "type": "refresh",
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(minutes=10)).timestamp()),
            "jti": str(uuid.uuid4()),
        },
        settings.jwt_secret,
        algorithm="HS256",
    )
    wrong_type_res = client.get("/auth/me", headers={"Authorization": f"Bearer {wrong_type_token}"})
    assert wrong_type_res.status_code == 401
    assert wrong_type_res.json()["code"] == "INVALID_TOKEN_TYPE"


def test_refresh_rotation_and_reuse_detection_revokes_all_tokens(
    override_get_db: None,
    db_session: Session,
) -> None:
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"name": "Rotate User", "email": "rotate@example.com", "password": "Password123!"},
    )
    login_res = client.post(
        "/auth/login",
        json={"email": "rotate@example.com", "password": "Password123!"},
    )
    old_cookie = login_res.cookies.get("refresh_token")
    assert old_cookie is not None

    # Rotate once -> succeeds
    refresh_res = client.post("/auth/refresh", cookies={"refresh_token": old_cookie})
    assert refresh_res.status_code == 200
    assert "access_token" in refresh_res.json()
    new_cookie = refresh_res.cookies.get("refresh_token")
    assert new_cookie is not None and new_cookie != old_cookie

    # Replay the old rotated token -> 401 TOKEN_REUSE_DETECTED, and revokes ALL tokens
    reuse_res = client.post("/auth/refresh", cookies={"refresh_token": old_cookie})
    assert reuse_res.status_code == 401
    assert reuse_res.json()["code"] == "TOKEN_REUSE_DETECTED"

    # The newly rotated token must also now be revoked!
    post_reuse_res = client.post("/auth/refresh", cookies={"refresh_token": new_cookie})
    assert post_reuse_res.status_code == 401

    reuse_audit = db_session.scalar(
        select(AuditLog).where(AuditLog.action == "TOKEN_REUSE_DETECTED")
    )
    assert reuse_audit is not None


def test_logout_revokes_token_clears_cookie_and_is_idempotent(
    override_get_db: None,
    db_session: Session,
) -> None:
    client = TestClient(app)
    client.post(
        "/auth/register",
        json={"name": "Logout User", "email": "logout@example.com", "password": "Password123!"},
    )
    login_res = client.post(
        "/auth/login",
        json={"email": "logout@example.com", "password": "Password123!"},
    )
    raw_cookie = login_res.cookies.get("refresh_token")
    assert raw_cookie is not None

    logout_res = client.post("/auth/logout", cookies={"refresh_token": raw_cookie})
    assert logout_res.status_code == 204
    assert "Max-Age=0" in logout_res.headers.get("set-cookie", "") or "expires=" in logout_res.headers.get("set-cookie", "").lower()

    token_row = db_session.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == hash_refresh_token(raw_cookie))
    )
    assert token_row is not None
    assert token_row.revoked_at is not None

    # Idempotent repeat logout
    second_logout = client.post("/auth/logout", cookies={"refresh_token": raw_cookie})
    assert second_logout.status_code == 204

    logout_audit = db_session.scalar(select(AuditLog).where(AuditLog.action == "LOGOUT"))
    assert logout_audit is not None
