"""Single-user notification orchestration service (Twilio SMS & WhatsApp)."""

from __future__ import annotations

import logging
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from zoneinfo import ZoneInfo

from config.settings import settings
from schemas.notification_schema import NotificationPreferencesSchema
from services.due_date_service import DueDateCandidate, DueDateService
from services.email_service import EmailService
from services.sms_service import SMSService
from services.twilio_sms_service import TwilioSMSService
from services.whatsapp_service import WhatsAppService
from storage.notification_repository import NotificationRepository
from storage.repository import TransactionRepository

logger = logging.getLogger("smart_subscription_detection.notifications")


def _currency_symbol(currency: str) -> str:
    return {
        "INR": "₹",
        "USD": "$",
        "EUR": "€",
        "GBP": "£",
    }.get((currency or "INR").upper(), f"{(currency or 'INR').upper()} ")


def _format_amount(amount: float, currency: str) -> str:
    sym = _currency_symbol(currency)
    if float(amount).is_integer():
        return f"{sym}{int(amount)}"
    return f"{sym}{amount:.2f}"


def _format_human_date(d: date) -> str:
    return d.strftime("%d %b %Y")


def format_sms_message(candidate: DueDateCandidate, days_remaining: int) -> str:
    amt = _format_amount(candidate.expected_amount, candidate.currency)
    due_str = _format_human_date(candidate.expected_due_date)
    if days_remaining == 0:
        timing = "It is expected today."
    elif days_remaining == 1:
        timing = "You have 1 day remaining."
    else:
        timing = f"You have {days_remaining} days remaining."
    return (
        f"Subscription Reminder: Your {candidate.merchant.title()} payment of {amt} "
        f"is expected on {due_str}. {timing}"
    )


def format_whatsapp_message(candidate: DueDateCandidate, days_remaining: int) -> str:
    amt = _format_amount(candidate.expected_amount, candidate.currency)
    due_str = _format_human_date(candidate.expected_due_date)
    if days_remaining == 0:
        when = "today"
    elif days_remaining == 1:
        when = "tomorrow"
    else:
        when = f"in {days_remaining} days"
    return (
        f"Hello! Your {candidate.merchant.title()} subscription payment of {amt} "
        f"is expected {when} ({due_str}). Check your dashboard to review your recurring payments."
    )


def format_email_forecast(
    candidates: List[DueDateCandidate],
    *,
    reference_date: date,
    timezone_name: str,
    skipped_unreliable_count: int,
) -> str:
    lines = [
        "Hello,",
        "",
        f"Here is your subscription forecast as of {_format_human_date(reference_date)} ({timezone_name}):",
        "",
    ]

    if not candidates:
        lines.append("There are no reliable upcoming subscription predictions available right now.")
    else:
        for index, candidate in enumerate(candidates, start=1):
            days_remaining = (candidate.expected_due_date - reference_date).days
            if days_remaining == 0:
                due_timing = "due today"
            elif days_remaining == 1:
                due_timing = "due tomorrow"
            else:
                due_timing = f"due in {days_remaining} days"

            confidence = (
                f"{candidate.confidence_score:.1f}%"
                if candidate.confidence_score is not None
                else "Unavailable"
            )
            source = (
                "Module 4 prediction service"
                if candidate.prediction_source == "module4_api"
                else "Module 2 detected transaction history"
            )
            lines.extend(
                [
                    f"{index}. {candidate.merchant.title()}",
                    f"   Category: {candidate.category}",
                    f"   Predicted next payment: {_format_human_date(candidate.expected_due_date)} ({due_timing})",
                    f"   Predicted amount: {_format_amount(candidate.expected_amount, candidate.currency)}",
                    f"   Amount type: {candidate.amount_type}",
                    f"   Frequency: {candidate.frequency}",
                    f"   Confidence score: {confidence}",
                    f"   Prediction source: {source}",
                    "",
                ]
            )

    lines.extend(
        [
            f"Reliable upcoming subscriptions: {len(candidates)}",
            f"Unreliable or incomplete predictions excluded: {skipped_unreliable_count}",
            "",
            "Dates and amounts are estimates based on available transaction history and predictions; they are not guaranteed charges.",
            "Open your RecurLens dashboard to review your subscriptions.",
        ]
    )
    return "\n".join(lines)


class NotificationService:
    """Coordinates single-user preferences, reminder checks, dedup, and alerts."""

    def __init__(
        self,
        notif_repo: NotificationRepository,
        tx_repo: TransactionRepository,
        *,
        due_date_service: Optional[DueDateService] = None,
        sms_service: Optional[TwilioSMSService | SMSService] = None,
        whatsapp_service: Optional[WhatsAppService] = None,
        email_service: Optional[EmailService] = None,
    ) -> None:
        self.notif_repo = notif_repo
        self.tx_repo = tx_repo
        self.due_date_service = due_date_service or DueDateService()
        self.sms_service = sms_service or SMSService()
        self.whatsapp_service = whatsapp_service or WhatsAppService()
        self.email_service = email_service or EmailService()

    def get_preferences(self) -> NotificationPreferencesSchema:
        raw = self.notif_repo.get_preferences()
        return NotificationPreferencesSchema(**raw)

    def save_preferences(
        self, prefs: NotificationPreferencesSchema
    ) -> NotificationPreferencesSchema:
        data = prefs.model_dump()
        # Default WhatsApp number to mobile number when user leaves WhatsApp blank
        if not data.get("whatsapp_number") and data.get("mobile_number"):
            data["whatsapp_number"] = data["mobile_number"]
        saved = self.notif_repo.save_preferences(data)
        return NotificationPreferencesSchema(**saved)

    def twilio_status_flags(self) -> Dict[str, bool]:
        return {
            "credentials_configured": bool(
                self.whatsapp_service.account_sid and self.whatsapp_service.auth_token
            ),
            "sms_configured": self.sms_service.is_configured,
            "whatsapp_configured": self.whatsapp_service.is_configured,
            "email_configured": self.email_service.is_configured,
        }

    def get_history(self, limit: int = 200) -> List[Dict[str, Any]]:
        return self.notif_repo.get_history(limit=limit)

    def get_upcoming_reminders(
        self,
        *,
        reference_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        prefs = self.get_preferences()
        tz_name = prefs.timezone or settings.notification_timezone
        tz = ZoneInfo(tz_name)
        ref = reference_date or datetime.now(tz).date()

        resolution = self.due_date_service.resolve_upcoming(
            self.tx_repo, reference_date=ref, timezone_name=tz_name
        )
        active_days = prefs.active_reminder_days()

        reminders: List[Dict[str, Any]] = []
        for cand in resolution.candidates:
            days_until = (cand.expected_due_date - ref).days
            scheduled: List[Dict[str, Any]] = []
            for d_before in sorted(active_days, reverse=True):
                rem_date = cand.expected_due_date - timedelta(days=d_before)
                if rem_date >= ref:
                    scheduled.append(
                        {
                            "days_before": d_before,
                            "reminder_date": rem_date.isoformat(),
                            "status": "scheduled",
                            "due_today": rem_date == ref,
                        }
                    )
            reminders.append(
                {
                    "merchant": cand.merchant,
                    "category": cand.category,
                    "frequency": cand.frequency,
                    "expected_due_date": cand.expected_due_date.isoformat(),
                    "expected_amount": cand.expected_amount,
                    "currency": cand.currency,
                    "days_until_due": days_until,
                    "amount_type": cand.amount_type,
                    "confidence_score": cand.confidence_score,
                    "prediction_source": cand.prediction_source,
                    "scheduled_reminders": scheduled,
                    "is_due_for_reminder_today": days_until in active_days,
                }
            )

        return {
            "reference_date": ref.isoformat(),
            "timezone": tz_name,
            "prediction_source": resolution.prediction_source,
            "total_upcoming": len(reminders),
            "reminders": reminders,
            "skipped_unreliable_count": resolution.skipped_unreliable_count,
        }

    def send_test_notification(self, channel: str) -> Dict[str, Any]:
        """Send a test alert to the user's saved contact with an email forecast digest."""
        prefs = self.get_preferences()
        tz_name = prefs.timezone or settings.notification_timezone
        now_local = datetime.now(ZoneInfo(tz_name))
        channel_key = channel.strip().lower()

        if channel_key == "sms":
            recipient = prefs.mobile_number
            body = (
                "RecurLens Test SMS: Your subscription due-date alerts are connected. "
                "Estimated reminders will appear here."
            )
            if not recipient:
                raise ValueError(
                    "Save your mobile number in Notification Settings before sending a test SMS."
                )
            result = self.sms_service.send_sms(recipient, body)
        elif channel_key == "whatsapp":
            recipient = prefs.whatsapp_number or prefs.mobile_number
            body = (
                "Hello! This is a test WhatsApp alert from RecurLens. "
                "Check your dashboard to manage upcoming recurring payment reminders."
            )
            if not recipient:
                raise ValueError(
                    "Save your WhatsApp number in Notification Settings before sending a test message."
                )
            result = self.whatsapp_service.send_whatsapp(recipient, body)
        elif channel_key == "email":
            recipient = prefs.email
            resolution = self.due_date_service.resolve_upcoming(
                self.tx_repo,
                reference_date=now_local.date(),
                timezone_name=tz_name,
            )
            body = format_email_forecast(
                resolution.candidates,
                reference_date=resolution.reference_date,
                timezone_name=resolution.timezone,
                skipped_unreliable_count=resolution.skipped_unreliable_count,
            )
            if not recipient:
                raise ValueError(
                    "Save your email address in Notification Settings before sending a test email."
                )
            result = self.email_service.send_email(
                recipient,
                f"RecurLens Subscription Forecast ({len(resolution.candidates)} upcoming)",
                body,
            )
        else:
            raise ValueError("Unsupported channel. Use 'sms', 'whatsapp', or 'email'.")

        record = {
            "id": str(uuid.uuid4()),
            "merchant": "TEST ALERT",
            "channel": channel_key,
            "recipient": recipient,
            "expected_due_date": None,
            "reminder_days_before": None,
            "reminder_date": now_local.date().isoformat(),
            "expected_amount": None,
            "currency": "INR",
            "frequency": None,
            "message_body": body,
            "status": result.status,
            "provider_status": result.provider_status,
            "provider_sid": result.provider_sid,
            "error_message": result.error_message,
            "is_test": True,
            "source": "manual_test",
            "created_at": now_local.isoformat(),
        }
        self.notif_repo.append_record(record)
        return record

    def _active_channels(self, prefs: NotificationPreferencesSchema) -> List[Tuple[str, Optional[str]]]:
        channels: List[Tuple[str, Optional[str]]] = []
        if prefs.sms_enabled:
            channels.append(("sms", prefs.mobile_number))
        if prefs.whatsapp_enabled:
            channels.append(("whatsapp", prefs.whatsapp_number or prefs.mobile_number))
        if prefs.email_enabled:
            channels.append(("email", prefs.email))
        return channels

    def check_and_send_reminders(
        self,
        *,
        reference_date: Optional[date] = None,
        dry_run: bool = False,
    ) -> Dict[str, Any]:
        """Evaluate upcoming due dates and send due reminders with duplicate protection."""
        prefs = self.get_preferences()
        tz_name = prefs.timezone or settings.notification_timezone
        now_local = datetime.now(ZoneInfo(tz_name))
        ref = reference_date or now_local.date()
        ref_str = ref.isoformat()

        resolution = self.due_date_service.resolve_upcoming(
            self.tx_repo, reference_date=ref, timezone_name=tz_name
        )
        warnings = list(resolution.warnings)
        records: List[Dict[str, Any]] = []

        if not prefs.enabled:
            warnings.append("All notifications are currently disabled in user preferences.")
            return self._summarize_check(ref_str, tz_name, len(resolution.candidates), records, warnings)

        active_days = set(prefs.active_reminder_days())
        if not active_days:
            warnings.append("No reminder timings (3 days, 1 day, due date) are enabled.")
            return self._summarize_check(ref_str, tz_name, len(resolution.candidates), records, warnings)

        email_enabled = prefs.email_enabled
        channels = [
            (channel, recipient)
            for channel, recipient in self._active_channels(prefs)
            if channel != "email"
        ]
        if not channels and not email_enabled:
            warnings.append("All notification channels (SMS, WhatsApp, Email) are disabled.")
            return self._summarize_check(ref_str, tz_name, len(resolution.candidates), records, warnings)

        email_due_today = email_enabled and any(
            (candidate.expected_due_date - ref).days in active_days
            for candidate in resolution.candidates
        )
        if email_due_today:
            digest_merchant = "UPCOMING SUBSCRIPTIONS"
            digest_body = format_email_forecast(
                resolution.candidates,
                reference_date=ref,
                timezone_name=tz_name,
                skipped_unreliable_count=resolution.skipped_unreliable_count,
            )
            digest_subject = (
                f"RecurLens Subscription Forecast ({len(resolution.candidates)} upcoming)"
            )

            if self.notif_repo.has_duplicate(
                merchant=digest_merchant,
                channel="email",
                reminder_date=ref_str,
            ):
                digest_status = "skipped"
                digest_error = "Subscription forecast email already sent for this date."
                digest_result = None
            elif dry_run:
                digest_status = "scheduled"
                digest_error = None
                digest_result = None
            elif not prefs.email:
                digest_status = "skipped"
                digest_error = "No email address configured."
                digest_result = None
            else:
                digest_result = self.email_service.send_email(
                    prefs.email,
                    digest_subject,
                    digest_body,
                )
                digest_status = digest_result.status
                digest_error = digest_result.error_message

            digest_record = {
                "id": str(uuid.uuid4()),
                "merchant": digest_merchant,
                "channel": "email",
                "recipient": prefs.email or "",
                "expected_due_date": None,
                "reminder_days_before": None,
                "reminder_date": ref_str,
                "expected_amount": None,
                "currency": "INR",
                "frequency": None,
                "message_body": digest_body,
                "status": digest_status,
                "provider_status": (
                    digest_result.provider_status if digest_result is not None else None
                ),
                "provider_sid": digest_result.provider_sid if digest_result is not None else None,
                "error_message": digest_error,
                "is_test": False,
                "source": resolution.prediction_source,
                "created_at": now_local.isoformat(),
            }
            records.append(digest_record)
            if not dry_run and (
                digest_status != "skipped"
                or digest_error == "No email address configured."
            ):
                self.notif_repo.append_record(digest_record)

        for cand in resolution.candidates:
            days_until = (cand.expected_due_date - ref).days
            if days_until not in active_days:
                continue

            due_str = cand.expected_due_date.isoformat()
            for channel_key, recipient in channels:
                if channel_key == "sms":
                    body = format_sms_message(cand, days_until)
                else:
                    body = format_whatsapp_message(cand, days_until)

                # Duplicate protection: never send multiple messages for same merchant, channel & reminder date
                if self.notif_repo.has_duplicate(
                    merchant=cand.merchant,
                    channel=channel_key,
                    reminder_date=ref_str,
                    expected_due_date=due_str,
                ):
                    rec = self._build_record(
                        cand=cand,
                        channel=channel_key,
                        recipient=recipient or "",
                        reminder_date=ref_str,
                        days_before=days_until,
                        body=body,
                        status="skipped",
                        error_message="Duplicate alert prevented (already sent for this reminder date).",
                        created_at=now_local.isoformat(),
                    )
                    records.append(rec)
                    continue

                if dry_run:
                    rec = self._build_record(
                        cand=cand,
                        channel=channel_key,
                        recipient=recipient or "",
                        reminder_date=ref_str,
                        days_before=days_until,
                        body=body,
                        status="scheduled",
                        created_at=now_local.isoformat(),
                    )
                    records.append(rec)
                    continue

                if not recipient:
                    rec = self._build_record(
                        cand=cand,
                        channel=channel_key,
                        recipient="",
                        reminder_date=ref_str,
                        days_before=days_until,
                        body=body,
                        status="skipped",
                        error_message=f"No {channel_key} number configured.",
                        created_at=now_local.isoformat(),
                    )
                    self.notif_repo.append_record(rec)
                    records.append(rec)
                    continue

                if channel_key == "sms":
                    res = self.sms_service.send_sms(recipient, body)
                else:
                    res = self.whatsapp_service.send_whatsapp(recipient, body)

                rec = self._build_record(
                    cand=cand,
                    channel=channel_key,
                    recipient=recipient,
                    reminder_date=ref_str,
                    days_before=days_until,
                    body=body,
                    status=res.status,
                    provider_status=res.provider_status,
                    provider_sid=res.provider_sid,
                    error_message=res.error_message,
                    created_at=now_local.isoformat(),
                )
                self.notif_repo.append_record(rec)
                records.append(rec)

        return self._summarize_check(ref_str, tz_name, len(resolution.candidates), records, warnings)

    def _build_record(
        self,
        *,
        cand: DueDateCandidate,
        channel: str,
        recipient: str,
        reminder_date: str,
        days_before: int,
        body: str,
        status: str,
        created_at: str,
        provider_status: Optional[str] = None,
        provider_sid: Optional[str] = None,
        error_message: Optional[str] = None,
    ) -> Dict[str, Any]:
        return {
            "id": str(uuid.uuid4()),
            "merchant": cand.merchant,
            "channel": channel,
            "recipient": recipient,
            "expected_due_date": cand.expected_due_date.isoformat(),
            "reminder_days_before": days_before,
            "reminder_date": reminder_date,
            "expected_amount": cand.expected_amount,
            "currency": cand.currency,
            "frequency": cand.frequency,
            "message_body": body,
            "status": status,
            "provider_status": provider_status,
            "provider_sid": provider_sid,
            "error_message": error_message,
            "is_test": False,
            "source": cand.prediction_source,
            "created_at": created_at,
        }

    def _summarize_check(
        self,
        ref_str: str,
        tz_name: str,
        checked_count: int,
        records: List[Dict[str, Any]],
        warnings: List[str],
    ) -> Dict[str, Any]:
        return {
            "reference_date": ref_str,
            "timezone": tz_name,
            "checked_subscriptions": checked_count,
            "sent_count": sum(1 for r in records if r["status"] == "sent"),
            "delivered_count": sum(1 for r in records if r["status"] == "delivered"),
            "failed_count": sum(1 for r in records if r["status"] == "failed"),
            "skipped_count": sum(1 for r in records if r["status"] == "skipped"),
            "scheduled_count": sum(1 for r in records if r["status"] == "scheduled"),
            "records": records,
            "warnings": warnings,
        }
