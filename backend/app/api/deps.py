import uuid

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.core.security import decode_access_token
from app.database import get_db
from app.models.user import User

_bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    """Authenticate a request using an HS256 Bearer access token and return the active User."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            code="NOT_AUTHENTICATED",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(credentials.credentials)

    try:
        user_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token subject.",
            code="INVALID_TOKEN",
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.scalar(select(User).where(User.id == user_id))
    if user is None or not user.is_active:
        raise AppException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User not found or inactive.",
            code="INACTIVE_OR_MISSING_USER",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return user
