"""Multi-user Notification Center service (PostgreSQL-backed with In-App, SMTP, and Twilio)."""

from datetime import date, datetime, timedelta
from decimal import Decimal
from email.message import EmailMessage
import logging
import smtplib
from typing import Any
from uuid import UUID
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.config import settings
from app.models.notification import NotificationLog, NotificationPreference
from app.models.user import User
from app.schemas.notification import NotificationPreferencesUpdate
from app.services.prediction_service import get_user_upcoming_predictions

_logger = logging.getLogger(__name__)


def channel_status_flags() -> dict[str, bool]:
    return {
        "in_app_available": True,
        "email_configured": settings.has_smtp_configured,
        "sms_configured": settings.has_twilio_sms_configured,
        "whatsapp_configured": settings.has_twilio_whatsapp_configured,
    }


def get_or_create_notification_preferences(
    db: Session,
    user: User,
) -> NotificationPreference:
    row = db.scalar(
        select(NotificationPreference).where(NotificationPreference.user_id == user.id)
    )
    if row is None:
        row = NotificationPreference(
            user_id=user.id,
            enabled=True,
            email=user.email,
            in_app_enabled=True,
            email_enabled=True,
            sms_enabled=False,
            whatsapp_enabled=False,
            remind_3_days_before=True,
            remind_1_day_before=True,
            remind_on_due_date=True,
            timezone="Asia/Kolkata",
        )
        db.add(row)
        db.commit()
        db.refresh(row)
    return row


def update_notification_preferences(
    db: Session,
    user: User,
    payload: NotificationPreferencesUpdate,
) -> NotificationPreference:
    row = get_or_create_notification_preferences(db, user)
    row.enabled = payload.enabled
    row.email = payload.email or user.email
    row.mobile_number = payload.mobile_number
    row.whatsapp_number = payload.whatsapp_number or payload.mobile_number
    row.in_app_enabled = payload.in_app_enabled
    row.email_enabled = payload.email_enabled
    row.sms_enabled = payload.sms_enabled
    row.whatsapp_enabled = payload.whatsapp_enabled
    row.remind_3_days_before = payload.remind_3_days_before
    row.remind_1_day_before = payload.remind_1_day_before
    row.remind_on_due_date = payload.remind_on_due_date
    row.timezone = payload.timezone.strip() or "Asia/Kolkata"
    db.commit()
    db.refresh(row)
    return row


def _active_reminder_days(prefs: NotificationPreference) -> list[int]:
    days: list[int] = []
    if prefs.remind_3_days_before:
        days.append(3)
    if prefs.remind_1_day_before:
        days.append(1)
    if prefs.remind_on_due_date:
        days.append(0)
    return days


def _build_reminder_message(
    merchant: str,
    amount: Decimal,
    due_date: date,
    days_before: int,
) -> str:
    if days_before == 0:
        timing = f"today ({due_date.isoformat()})"
    elif days_before == 1:
        timing = f"tomorrow ({due_date.isoformat()})"
    else:
        timing = f"in {days_before} days ({due_date.isoformat()})"
    return f"Upcoming renewal: {merchant} of ₹{amount:.2f} is due {timing}."


def _send_via_smtp(to_email: str, subject: str, body: str) -> tuple[str, str | None]:
    if not to_email:
        return "skipped", "Recipient email address is not configured."
    if not settings.has_smtp_configured:
        return (
            "skipped",
            "SMTP sender not configured in backend .env (set SMTP_USERNAME & SMTP_PASSWORD).",
        )

    msg = EmailMessage()
    msg["Subject"] = subject
    msg["From"] = settings.smtp_from_email or settings.smtp_username
    msg["To"] = to_email
    msg.set_content(body)
    try:
        if settings.smtp_port == 465:
            with smtplib.SMTP_SSL(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        else:
            with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as server:
                if settings.smtp_use_tls:
                    server.starttls()
                server.login(settings.smtp_username, settings.smtp_password)
                server.send_message(msg)
        return "sent", None
    except Exception as exc:
        _logger.warning("SMTP dispatch failed (%s).", type(exc).__name__)
        return "failed", f"SMTP error: {type(exc).__name__}"


def _send_via_twilio(channel: str, recipient: str | None, body: str) -> tuple[str, str | None]:
    if not recipient:
        return "skipped", f"Recipient number for {channel.upper()} is not configured."
    if channel == "sms" and not settings.has_twilio_sms_configured:
        return "skipped", "Twilio SMS is not configured in backend .env."
    if channel == "whatsapp" and not settings.has_twilio_whatsapp_configured:
        return "skipped", "Twilio WhatsApp is not configured in backend .env."

    try:
        from twilio.rest import Client

        client = Client(settings.twilio_account_sid, settings.twilio_auth_token)
        if channel == "whatsapp":
            from_num = settings.twilio_whatsapp_number
            from_arg = from_num if from_num.startswith("whatsapp:") else f"whatsapp:{from_num}"
            to_arg = recipient if recipient.startswith("whatsapp:") else f"whatsapp:{recipient}"
        else:
            from_arg = settings.twilio_phone_number
            to_arg = recipient

        client.messages.create(body=body, from_=from_arg, to=to_arg)
        return "sent", None
    except Exception as exc:
        _logger.warning("Twilio dispatch failed (%s).", type(exc).__name__)
        return "failed", f"Twilio error: {type(exc).__name__}"


def _dispatch_to_channel(
    prefs: NotificationPreference,
    user: User,
    channel: str,
    subject: str,
    body: str,
) -> tuple[str, str, str | None]:
    """Return (recipient, status, error_message)."""
    if channel == "in_app":
        return user.email, "delivered", None
    if channel == "email":
        target_email = (prefs.email or user.email).strip()
        status, err = _send_via_smtp(target_email, subject, body)
        return target_email, status, err
    if channel == "sms":
        status, err = _send_via_twilio("sms", prefs.mobile_number, body)
        return prefs.mobile_number or "unconfigured", status, err
    if channel == "whatsapp":
        target = prefs.whatsapp_number or prefs.mobile_number
        status, err = _send_via_twilio("whatsapp", target, body)
        return target or "unconfigured", status, err
    return "unknown", "failed", f"Unsupported channel {channel}."


def get_upcoming_reminders_preview(
    db: Session,
    user: User,
    *,
    reference_date: date | None = None,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    prefs = get_or_create_notification_preferences(db, user)
    tz_name = prefs.timezone or "Asia/Kolkata"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
        tz_name = "Asia/Kolkata"

    ref_date = reference_date or datetime.now(tz).date()
    preds = get_user_upcoming_predictions(
        db,
        user.id,
        days_ahead=30,
        include_insufficient=False,
        upload_id=upload_id,
        reference_date=ref_date,
        tz_name=tz_name,
    )

    active_days = _active_reminder_days(prefs)
    reminders: list[dict[str, Any]] = []

    for p in preds["predictions"]:
        due_str = p.get("predicted_due_date")
        if not due_str:
            continue
        due_dt = date.fromisoformat(due_str)
        days_until = (due_dt - ref_date).days
        if days_until < 0:
            continue
        amt = Decimal(str(p["expected_amount"]))
        for offset in active_days:
            rem_dt = due_dt - timedelta(days=offset)
            if rem_dt < ref_date:
                continue
            if (rem_dt - ref_date).days > 30:
                continue
            reminders.append(
                {
                    "merchant": p["merchant"],
                    "category": p["category"],
                    "frequency": p["frequency"],
                    "expected_due_date": due_dt.isoformat(),
                    "expected_amount": amt,
                    "days_until_due": days_until,
                    "reminder_days_before": offset,
                    "reminder_date": rem_dt.isoformat(),
                    "message_preview": _build_reminder_message(
                        p["merchant"], amt, due_dt, offset
                    ),
                }
            )

    reminders.sort(key=lambda r: (r["reminder_date"], r["expected_due_date"], r["merchant"]))
    return {
        "reference_date": ref_date.isoformat(),
        "timezone": tz_name,
        "total_upcoming": len(reminders),
        "reminders": reminders,
    }


def send_test_notification(
    db: Session,
    user: User,
    channel: str,
) -> NotificationLog:
    prefs = get_or_create_notification_preferences(db, user)
    today = datetime.now(ZoneInfo(prefs.timezone or "Asia/Kolkata")).date()
    body = (
        "Test alert from Smart Fintech E-Mandate Agent: your upcoming renewal reminder "
        f"channel ({channel.upper()}) is configured and active."
    )
    recipient, status, err = _dispatch_to_channel(
        prefs,
        user,
        channel,
        "Smart Fintech Agent — Test Subscription Alert",
        body,
    )
    record = NotificationLog(
        user_id=user.id,
        merchant="SYSTEM TEST",
        channel=channel,
        recipient=recipient,
        expected_due_date=None,
        reminder_days_before=None,
        reminder_date=today,
        expected_amount=None,
        frequency=None,
        message_body=body,
        status=status,
        is_read=(channel != "in_app"),
        error_message=err,
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def check_and_send_reminders(
    db: Session,
    user: User,
    *,
    reference_date: date | None = None,
    dry_run: bool = False,
    upload_id: UUID | None = None,
) -> dict[str, Any]:
    prefs = get_or_create_notification_preferences(db, user)
    tz_name = prefs.timezone or "Asia/Kolkata"
    try:
        tz = ZoneInfo(tz_name)
    except Exception:
        tz = ZoneInfo("Asia/Kolkata")
        tz_name = "Asia/Kolkata"

    ref_date = reference_date or datetime.now(tz).date()
    preds = get_user_upcoming_predictions(
        db,
        user.id,
        days_ahead=30,
        include_insufficient=False,
        upload_id=upload_id,
        reference_date=ref_date,
        tz_name=tz_name,
    )

    warnings: list[str] = []
    if not prefs.enabled:
        warnings.append("Notifications are currently paused in your preferences.")
        return {
            "reference_date": ref_date.isoformat(),
            "timezone": tz_name,
            "checked_subscriptions": len(preds["predictions"]),
            "sent_count": 0,
            "delivered_count": 0,
            "failed_count": 0,
            "skipped_count": 0,
            "scheduled_count": 0,
            "records": [],
            "warnings": warnings,
        }

    enabled_channels: list[str] = []
    if prefs.in_app_enabled:
        enabled_channels.append("in_app")
    if prefs.email_enabled:
        enabled_channels.append("email")
    if prefs.sms_enabled:
        enabled_channels.append("sms")
    if prefs.whatsapp_enabled:
        enabled_channels.append("whatsapp")

    if not enabled_channels:
        warnings.append("Enable at least one channel (In-App, Email, SMS, or WhatsApp) to dispatch reminders.")

    active_days = _active_reminder_days(prefs)
    created_records: list[NotificationLog] = []
    counts = {"sent": 0, "delivered": 0, "failed": 0, "skipped": 0, "scheduled": 0}

    for p in preds["predictions"]:
        due_str = p.get("predicted_due_date")
        if not due_str:
            continue
        due_dt = date.fromisoformat(due_str)
        days_until = (due_dt - ref_date).days
        if days_until not in active_days:
            continue

        amt = Decimal(str(p["expected_amount"]))
        body = _build_reminder_message(p["merchant"], amt, due_dt, days_until)
        subject = f"Reminder: {p['merchant']} renewal (₹{amt:.2f}) due {due_dt.isoformat()}"

        for ch in enabled_channels:
            already = db.scalar(
                select(NotificationLog.id).where(
                    NotificationLog.user_id == user.id,
                    NotificationLog.merchant == p["merchant"],
                    NotificationLog.channel == ch,
                    NotificationLog.reminder_date == ref_date,
                    NotificationLog.reminder_days_before == days_until,
                )
            )
            if already is not None:
                continue

            if dry_run:
                rec = NotificationLog(
                    id=uuid.uuid4(),
                    user_id=user.id,
                    merchant=p["merchant"],
                    channel=ch,
                    recipient=(prefs.email or user.email) if ch in ("in_app", "email") else (prefs.mobile_number or "unconfigured"),
                    expected_due_date=due_dt,
                    reminder_days_before=days_until,
                    reminder_date=ref_date,
                    expected_amount=amt,
                    frequency=p["frequency"],
                    message_body=body,
                    status="scheduled",
                    is_read=False,
                    error_message=None,
                    created_at=datetime.now(tz),
                )
                counts["scheduled"] += 1
                created_records.append(rec)
                continue

            recipient, status, err = _dispatch_to_channel(prefs, user, ch, subject, body)
            rec = NotificationLog(
                user_id=user.id,
                merchant=p["merchant"],
                channel=ch,
                recipient=recipient,
                expected_due_date=due_dt,
                reminder_days_before=days_until,
                reminder_date=ref_date,
                expected_amount=amt,
                frequency=p["frequency"],
                message_body=body,
                status=status,
                is_read=(ch != "in_app"),
                error_message=err,
            )
            db.add(rec)
            counts[status] = counts.get(status, 0) + 1
            created_records.append(rec)

    if not dry_run and created_records:
        db.commit()
        for r in created_records:
            db.refresh(r)

    return {
        "reference_date": ref_date.isoformat(),
        "timezone": tz_name,
        "checked_subscriptions": len(preds["predictions"]),
        "sent_count": counts["sent"],
        "delivered_count": counts["delivered"],
        "failed_count": counts["failed"],
        "skipped_count": counts["skipped"],
        "scheduled_count": counts["scheduled"],
        "records": created_records,
        "warnings": warnings,
    }


def list_notification_history(
    db: Session,
    user_id: UUID,
    limit: int = 100,
) -> tuple[list[NotificationLog], int, int]:
    total = int(
        db.scalar(
            select(func.count(NotificationLog.id)).where(NotificationLog.user_id == user_id)
        )
        or 0
    )
    unread_count = int(
        db.scalar(
            select(func.count(NotificationLog.id)).where(
                NotificationLog.user_id == user_id,
                NotificationLog.channel == "in_app",
                NotificationLog.is_read.is_(False),
            )
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(NotificationLog)
            .where(NotificationLog.user_id == user_id)
            .order_by(NotificationLog.created_at.desc(), NotificationLog.id.desc())
            .limit(limit)
        ).all()
    )
    return rows, total, unread_count


def mark_notification_read(
    db: Session,
    user_id: UUID,
    notification_id: UUID,
) -> NotificationLog | None:
    row = db.scalar(
        select(NotificationLog).where(
            NotificationLog.id == notification_id,
            NotificationLog.user_id == user_id,
        )
    )
    if row is None:
        return None
    row.is_read = True
    db.commit()
    db.refresh(row)
    return row


def mark_all_notifications_read(db: Session, user_id: UUID) -> int:
    res = db.execute(
        update(NotificationLog)
        .where(
            NotificationLog.user_id == user_id,
            NotificationLog.is_read.is_(False),
        )
        .values(is_read=True)
    )
    db.commit()
    return int(res.rowcount or 0)
