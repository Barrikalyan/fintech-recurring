from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.user import User
from app.services.mandate_service import (
    assess_merchant_mandate,
    list_user_mandate_signals,
)

router = APIRouter(prefix="/mandates", tags=["mandates"])


@router.get("/signals")
def get_mandate_signals(
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return honest payment-rail mandate signals for the user's recurring subscriptions."""
    return list_user_mandate_signals(db, current_user.id, upload_id=upload_id)


@router.get("/signals/merchant")
def get_merchant_mandate_signal(
    merchant: str = Query(..., min_length=1, max_length=255),
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Return payment-rail mandate signal for a single merchant scoped to the current user."""
    return assess_merchant_mandate(db, current_user.id, merchant=merchant, upload_id=upload_id)
