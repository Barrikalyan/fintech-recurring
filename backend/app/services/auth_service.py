from datetime import datetime, timedelta, timezone

from fastapi import status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.core.exceptions import AppException
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    hash_password,
    hash_refresh_token,
    password_needs_rehash,
    verify_dummy_password,
    verify_password,
)
from app.models.refresh_token import RefreshToken
from app.models.user import User
from app.services.audit_service import log_audit


def register_user(
    db: Session,
    *,
    name: str,
    email: str,
    password: str,
    ip: str | None = None,
) -> User:
    """Create a new active user with an Argon2id password hash and audit log."""
    normalized_email = email.strip().lower()

    existing = db.scalar(select(User).where(func.lower(User.email) == normalized_email))
    if existing is not None:
        raise AppException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
            code="EMAIL_ALREADY_EXISTS",
        )

    user = User(
        name=name.strip(),
        email=normalized_email,
        password_hash=hash_password(password),
        is_active=True,
    )
    db.add(user)

    try:
        db.flush()
    except IntegrityError as exc:
        db.rollback()
        raise AppException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
            code="EMAIL_ALREADY_EXISTS",
        ) from exc

    log_audit(
        db,
        action="REGISTER",
        user_id=user.id,
        entity_type="user",
        entity_id=str(user.id),
        ip=ip,
    )
    db.commit()
    db.refresh(user)
    return user


def authenticate_user(
    db: Session,
    *,
    email: str,
    password: str,
    ip: str | None = None,
) -> tuple[str, int, str, User]:
    """Authenticate a user with timing-equalized Argon2 verification and issue tokens."""
    normalized_email = email.strip().lower()
    user = db.scalar(select(User).where(func.lower(User.email) == normalized_email))

    if user is None:
        verify_dummy_password(password)
        log_audit(
            db,
            action="LOGIN_FAILED",
            user_id=None,
            entity_type="user",
            ip=ip,
            details={"reason": "invalid_credentials"},
        )
        db.commit()
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if not verify_password(password, user.password_hash):
        log_audit(
            db,
            action="LOGIN_FAILED",
            user_id=user.id,
            entity_type="user",
            entity_id=str(user.id),
            ip=ip,
            details={"reason": "invalid_credentials"},
        )
        db.commit()
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if not user.is_active:
        log_audit(
            db,
            action="LOGIN_FAILED",
            user_id=user.id,
            entity_type="user",
            entity_id=str(user.id),
            ip=ip,
            details={"reason": "inactive_user"},
        )
        db.commit()
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
            code="INVALID_CREDENTIALS",
        )

    if password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)

    now = datetime.now(timezone.utc)
    raw_refresh = generate_refresh_token()
    refresh_record = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(raw_refresh),
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(refresh_record)
    db.flush()

    access_token, expires_in = create_access_token(user.id)
    log_audit(
        db,
        action="LOGIN_SUCCESS",
        user_id=user.id,
        entity_type="user",
        entity_id=str(user.id),
        ip=ip,
    )
    db.commit()
    return access_token, expires_in, raw_refresh, user


def rotate_refresh_token(
    db: Session,
    *,
    raw_refresh_token: str | None,
    ip: str | None = None,
) -> tuple[str, int, str]:
    """Rotate a refresh token inside a row-locked transaction with reuse detection."""
    if not raw_refresh_token:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
            code="INVALID_REFRESH_TOKEN",
        )

    token_hash = hash_refresh_token(raw_refresh_token)
    token_row = db.scalar(
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )

    if token_row is None:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
            code="INVALID_REFRESH_TOKEN",
        )

    now = datetime.now(timezone.utc)

    if token_row.revoked_at is not None:
        # Reuse detected: revoke every active refresh token for this user and audit it
        db.execute(
            update(RefreshToken)
            .where(
                RefreshToken.user_id == token_row.user_id,
                RefreshToken.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        log_audit(
            db,
            action="TOKEN_REUSE_DETECTED",
            user_id=token_row.user_id,
            entity_type="refresh_token",
            entity_id=str(token_row.id),
            ip=ip,
            details={"revoked_all_active_tokens": True},
        )
        db.commit()
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected. All sessions have been revoked.",
            code="TOKEN_REUSE_DETECTED",
        )

    if token_row.expires_at <= now:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
            code="REFRESH_TOKEN_EXPIRED",
        )

    user = db.scalar(select(User).where(User.id == token_row.user_id))
    if user is None or not user.is_active:
        token_row.revoked_at = now
        db.commit()
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token.",
            code="INVALID_REFRESH_TOKEN",
        )

    new_raw_refresh = generate_refresh_token()
    new_token = RefreshToken(
        user_id=user.id,
        token_hash=hash_refresh_token(new_raw_refresh),
        expires_at=now + timedelta(days=settings.refresh_token_expire_days),
    )
    db.add(new_token)
    db.flush()

    token_row.revoked_at = now
    token_row.replaced_by = new_token.id

    access_token, expires_in = create_access_token(user.id)
    log_audit(
        db,
        action="TOKEN_REFRESH",
        user_id=user.id,
        entity_type="refresh_token",
        entity_id=str(new_token.id),
        ip=ip,
    )
    db.commit()
    return access_token, expires_in, new_raw_refresh


def revoke_refresh_token(
    db: Session,
    *,
    raw_refresh_token: str | None,
    ip: str | None = None,
) -> None:
    """Idempotently revoke the presented refresh token if active."""
    if not raw_refresh_token:
        return

    token_hash = hash_refresh_token(raw_refresh_token)
    token_row = db.scalar(
        select(RefreshToken).where(RefreshToken.token_hash == token_hash)
    )
    if token_row is None or token_row.revoked_at is not None:
        return

    token_row.revoked_at = datetime.now(timezone.utc)
    log_audit(
        db,
        action="LOGOUT",
        user_id=token_row.user_id,
        entity_type="refresh_token",
        entity_id=str(token_row.id),
        ip=ip,
    )
    db.commit()
