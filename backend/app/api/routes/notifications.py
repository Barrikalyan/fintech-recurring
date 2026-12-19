from datetime import date
from uuid import UUID

from fastapi import APIRouter, Body, Depends, Query, status
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.exceptions import AppException
from app.database import get_db
from app.models.user import User
from app.schemas.notification import (
    CheckRemindersRequest,
    CheckRemindersResponse,
    NotificationHistoryResponse,
    NotificationPreferencesRead,
    NotificationPreferencesResponse,
    NotificationPreferencesUpdate,
    NotificationRecordRead,
    TestNotificationRequest,
    TestNotificationResponse,
    UpcomingRemindersResponse,
)
from app.services.notification_service import (
    channel_status_flags,
    check_and_send_reminders,
    get_or_create_notification_preferences,
    get_upcoming_reminders_preview,
    list_notification_history,
    mark_all_notifications_read,
    mark_notification_read,
    send_test_notification,
    update_notification_preferences,
)

router = APIRouter(prefix="/notifications", tags=["notifications"])


@router.get("/preferences", response_model=NotificationPreferencesResponse)
def get_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPreferencesResponse:
    """Return the authenticated user's notification preferences and server channel readiness."""
    prefs = get_or_create_notification_preferences(db, current_user)
    return NotificationPreferencesResponse(
        preferences=NotificationPreferencesRead.model_validate(prefs),
        channel_status=channel_status_flags(),
    )


@router.put("/preferences", response_model=NotificationPreferencesResponse)
def save_preferences(
    payload: NotificationPreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationPreferencesResponse:
    """Update reminder cadence and channel preferences in PostgreSQL."""
    saved = update_notification_preferences(db, current_user, payload)
    return NotificationPreferencesResponse(
        preferences=NotificationPreferencesRead.model_validate(saved),
        channel_status=channel_status_flags(),
    )


@router.get("/upcoming", response_model=UpcomingRemindersResponse)
def get_upcoming_reminders(
    reference_date: date | None = Query(default=None),
    upload_id: UUID | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UpcomingRemindersResponse:
    """Preview upcoming 3-day, 1-day, and due-date subscription reminders."""
    res = get_upcoming_reminders_preview(
        db,
        current_user,
        reference_date=reference_date,
        upload_id=upload_id,
    )
    return UpcomingRemindersResponse(**res)


@router.get("/history", response_model=NotificationHistoryResponse)
def get_history(
    limit: int = Query(default=100, ge=1, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationHistoryResponse:
    """Return notification dispatch logs and unread in-app alert count."""
    rows, total, unread_count = list_notification_history(db, current_user.id, limit=limit)
    return NotificationHistoryResponse(
        total=total,
        unread_count=unread_count,
        records=[NotificationRecordRead.model_validate(r) for r in rows],
    )


@router.post("/test", response_model=TestNotificationResponse)
def trigger_test_notification(
    payload: TestNotificationRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> TestNotificationResponse:
    """Send a test reminder strictly to the current user's configured channel."""
    record = send_test_notification(db, current_user, payload.channel)
    return TestNotificationResponse(record=NotificationRecordRead.model_validate(record))


@router.post("/check", response_model=CheckRemindersResponse)
def trigger_reminder_check(
    payload: CheckRemindersRequest | None = Body(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> CheckRemindersResponse:
    """Check due subscriptions today (or reference_date) and dispatch/preview reminders."""
    req = payload or CheckRemindersRequest()
    res = check_and_send_reminders(
        db,
        current_user,
        reference_date=req.reference_date,
        dry_run=req.dry_run,
        upload_id=req.upload_id,
    )
    return CheckRemindersResponse(
        reference_date=res["reference_date"],
        timezone=res["timezone"],
        checked_subscriptions=res["checked_subscriptions"],
        sent_count=res["sent_count"],
        delivered_count=res["delivered_count"],
        failed_count=res["failed_count"],
        skipped_count=res["skipped_count"],
        scheduled_count=res["scheduled_count"],
        records=[NotificationRecordRead.model_validate(r) for r in res["records"]],
        warnings=res["warnings"],
    )


@router.patch("/{notification_id}/read", response_model=NotificationRecordRead)
def mark_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> NotificationRecordRead:
    """Mark one notification log item as read (scoped to current user)."""
    row = mark_notification_read(db, current_user.id, notification_id)
    if row is None:
        raise AppException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Notification not found.",
            code="NOTIFICATION_NOT_FOUND",
        )
    return NotificationRecordRead.model_validate(row)


@router.post("/mark-all-read")
def mark_all_read(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> dict[str, int]:
    """Mark all unread notification items for the current user as read."""
    updated = mark_all_notifications_read(db, current_user.id)
    return {"updated_count": updated}
