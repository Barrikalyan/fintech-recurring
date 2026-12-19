from datetime import datetime, timedelta, timezone
from functools import lru_cache
import hashlib
import hmac
import secrets
from typing import Any
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from fastapi import status
import jwt

from app.config import settings
from app.core.exceptions import AppException

_password_hasher = PasswordHasher()


@lru_cache
def _get_dummy_argon2_hash() -> str:
    """Lazily compute a dummy Argon2id hash to equalize unknown-email login timing."""
    return _password_hasher.hash("dummy-timing-protection-password")


def hash_password(plain_password: str) -> str:
    """Hash a plaintext password using Argon2id."""
    return _password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored Argon2id hash safely."""
    if not password_hash or password_hash.startswith("!"):
        return False
    try:
        return bool(_password_hasher.verify(password_hash, plain_password))
    except (VerifyMismatchError, InvalidHashError, VerificationError):
        return False


def verify_dummy_password(plain_password: str) -> None:
    """Run an Argon2 verification against a dummy hash when an email does not exist."""
    verify_password(plain_password, _get_dummy_argon2_hash())


def password_needs_rehash(password_hash: str) -> bool:
    """Return True if an existing Argon2 hash should be upgraded to current parameters."""
    try:
        return bool(_password_hasher.check_needs_rehash(password_hash))
    except InvalidHashError:
        return False


def create_access_token(
    user_id: uuid.UUID | str,
    *,
    secret: str | None = None,
    expires_minutes: int | None = None,
) -> tuple[str, int]:
    """Issue a signed HS256 JWT access token and return (token, expires_in_seconds)."""
    signing_secret = secret or settings.jwt_secret
    ttl_minutes = expires_minutes if expires_minutes is not None else settings.access_token_expire_minutes
    now = datetime.now(timezone.utc)
    exp = now + timedelta(minutes=ttl_minutes)

    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "access",
        "iat": int(now.timestamp()),
        "exp": int(exp.timestamp()),
        "jti": str(uuid.uuid4()),
    }
    token = jwt.encode(payload, signing_secret, algorithm="HS256")
    return token, ttl_minutes * 60


def decode_access_token(token: str, *, secret: str | None = None) -> dict[str, Any]:
    """Decode and validate an HS256 JWT access token."""
    signing_secret = secret or settings.jwt_secret
    try:
        payload = jwt.decode(
            token,
            signing_secret,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "type", "iat", "jti"]},
        )
    except jwt.PyJWTError as exc:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired access token.",
            code="INVALID_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    if payload.get("type") != "access":
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token type.",
            code="INVALID_TOKEN_TYPE",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return payload


def generate_refresh_token() -> str:
    """Generate a cryptographically random opaque refresh token."""
    return secrets.token_urlsafe(48)


def hash_refresh_token(raw_token: str) -> str:
    """Return the SHA-256 hex digest of an opaque refresh token."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def constant_time_equals(val_a: str, val_b: str) -> bool:
    """Compare two secret strings in constant time."""
    return hmac.compare_digest(val_a.encode("utf-8"), val_b.encode("utf-8"))
