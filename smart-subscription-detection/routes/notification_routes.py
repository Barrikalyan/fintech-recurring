"""FastAPI routes for single-user Twilio SMS & WhatsApp subscription alerts."""

from __future__ import annotations

from datetime import date
from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from schemas.notification_schema import (
    CheckRemindersRequest,
    CheckRemindersResponse,
    NotificationHistoryResponse,
    NotificationPreferencesResponse,
    NotificationPreferencesSchema,
    NotificationRecordSchema,
    TestNotificationRequest,
    TestNotificationResponse,
    UpcomingReminderSchema,
    UpcomingRemindersResponse,
)
from services.notification_service import NotificationService
from services.reminder_scheduler import default_scheduler
from storage.notification_repository import (
    NotificationRepository,
    get_notification_repository,
)
from storage.repository import TransactionRepository, get_repository

router = APIRouter(prefix="/notifications", tags=["Notifications"])


def get_notification_service(
    notif_repo: NotificationRepository = Depends(get_notification_repository),
    tx_repo: TransactionRepository = Depends(get_repository),
) -> NotificationService:
    """FastAPI dependency provider for NotificationService (overridable in tests)."""
    return NotificationService(notif_repo=notif_repo, tx_repo=tx_repo)


@router.get(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Retrieve single-user notification preferences and Twilio status flags",
)
def get_preferences(
    service: NotificationService = Depends(get_notification_service),
) -> NotificationPreferencesResponse:
    return NotificationPreferencesResponse(
        preferences=service.get_preferences(),
        twilio_status=service.twilio_status_flags(),
        scheduler_running=default_scheduler.is_running,
        next_check_at=default_scheduler.next_run_iso,
    )


@router.put(
    "/preferences",
    response_model=NotificationPreferencesResponse,
    summary="Update single-user notification preferences (saved in local JSON)",
)
def update_preferences(
    payload: NotificationPreferencesSchema,
    service: NotificationService = Depends(get_notification_service),
) -> NotificationPreferencesResponse:
    saved = service.save_preferences(payload)
    return NotificationPreferencesResponse(
        preferences=saved,
        twilio_status=service.twilio_status_flags(),
        scheduler_running=default_scheduler.is_running,
        next_check_at=default_scheduler.next_run_iso,
    )


@router.get(
    "/history",
    response_model=NotificationHistoryResponse,
    summary="Retrieve sent, delivered, failed, skipped, and scheduled alert history",
)
def get_history(
    limit: int = Query(default=200, ge=1, le=1000),
    service: NotificationService = Depends(get_notification_service),
) -> NotificationHistoryResponse:
    records = service.get_history(limit=limit)
    return NotificationHistoryResponse(
        total=len(records),
        records=[NotificationRecordSchema(**r) for r in records],
    )


@router.get(
    "/upcoming",
    response_model=UpcomingRemindersResponse,
    summary="Preview upcoming subscription reminders based on expected payment dates",
)
def get_upcoming_reminders(
    reference_date: Optional[str] = Query(
        default=None, description="Optional ISO YYYY-MM-DD override."
    ),
    service: NotificationService = Depends(get_notification_service),
) -> UpcomingRemindersResponse:
    ref_date: Optional[date] = None
    if reference_date:
        try:
            ref_date = date.fromisoformat(reference_date.strip()[:10])
        except ValueError as exc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Invalid reference_date. Expected YYYY-MM-DD.",
            ) from exc

    res = service.get_upcoming_reminders(reference_date=ref_date)
    return UpcomingRemindersResponse(
        reference_date=res["reference_date"],
        timezone=res["timezone"],
        prediction_source=res["prediction_source"],
        total_upcoming=res["total_upcoming"],
        reminders=[UpcomingReminderSchema(**r) for r in res["reminders"]],
        skipped_unreliable_count=res["skipped_unreliable_count"],
    )


@router.post(
    "/test",
    response_model=TestNotificationResponse,
    summary="Send a test SMS or WhatsApp strictly to the configured user's own number",
)
def send_test_notification(
    payload: TestNotificationRequest,
    service: NotificationService = Depends(get_notification_service),
) -> TestNotificationResponse:
    try:
        record = service.send_test_notification(payload.channel)
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc
    return TestNotificationResponse(record=NotificationRecordSchema(**record))


@router.post(
    "/check",
    response_model=CheckRemindersResponse,
    summary="Run an immediate check for due reminders (3 days, 1 day, or due date)",
)
def check_reminders(
    payload: Optional[CheckRemindersRequest] = Body(default=None),
    service: NotificationService = Depends(get_notification_service),
) -> CheckRemindersResponse:
    ref_date: Optional[date] = None
    dry_run = False
    if payload:
        dry_run = bool(payload.dry_run)
        if payload.reference_date:
            try:
                ref_date = date.fromisoformat(payload.reference_date.strip()[:10])
            except ValueError as exc:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="Invalid reference_date. Expected YYYY-MM-DD.",
                ) from exc

    res = service.check_and_send_reminders(reference_date=ref_date, dry_run=dry_run)
    return CheckRemindersResponse(
        reference_date=res["reference_date"],
        timezone=res["timezone"],
        checked_subscriptions=res["checked_subscriptions"],
        sent_count=res["sent_count"],
        delivered_count=res["delivered_count"],
        failed_count=res["failed_count"],
        skipped_count=res["skipped_count"],
        scheduled_count=res["scheduled_count"],
        records=[NotificationRecordSchema(**r) for r in res["records"]],
        warnings=res["warnings"],
    )
