"""Pydantic schemas for single-user Twilio SMS & WhatsApp subscription alerts."""

from __future__ import annotations

import re
from typing import Dict, List, Literal, Optional

from pydantic import BaseModel, Field, field_validator


NotificationChannel = Literal["sms", "whatsapp", "email"]
NotificationStatus = Literal["scheduled", "sent", "delivered", "failed", "skipped"]

_PHONE_CLEAN_RE = re.compile(r"[^\d+]")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def normalize_phone_number(value: Optional[str]) -> Optional[str]:
    """Normalize Indian/international mobile numbers to E.164 format."""
    if value is None:
        return None
    raw = value.strip()
    if not raw:
        return None
    if raw.lower().startswith("whatsapp:"):
        raw = raw[9:].strip()
    cleaned = _PHONE_CLEAN_RE.sub("", raw)
    if re.fullmatch(r"\d{10}", cleaned):
        cleaned = f"+91{cleaned}"
    elif re.fullmatch(r"91\d{10}", cleaned):
        cleaned = f"+{cleaned}"
    elif not cleaned.startswith("+") and re.fullmatch(r"[1-9]\d{7,14}", cleaned):
        cleaned = f"+{cleaned}"
    if not _E164_RE.match(cleaned):
        raise ValueError(
            "Enter a valid mobile number (e.g. +919876543210 or 10-digit Indian mobile number)."
        )
    return cleaned


class NotificationPreferencesSchema(BaseModel):
    """Single-user notification preferences persisted in local JSON."""

    enabled: bool = True
    mobile_number: Optional[str] = Field(
        default=None,
        description="Mobile number for SMS alerts (E.164 or 10-digit Indian number).",
    )
    whatsapp_number: Optional[str] = Field(
        default=None,
        description="WhatsApp number (defaults to mobile_number when omitted or blank).",
    )
    email: Optional[str] = Field(
        default=None,
        description="Email address for SMTP alerts.",
    )
    sms_enabled: bool = True
    whatsapp_enabled: bool = True
    email_enabled: bool = False
    remind_3_days_before: bool = True
    remind_1_day_before: bool = True
    remind_on_due_date: bool = True
    timezone: str = "Asia/Kolkata"
    updated_at: Optional[str] = None

    @field_validator("mobile_number", "whatsapp_number", mode="before")
    @classmethod
    def _validate_phone(cls, v: Optional[str]) -> Optional[str]:
        return normalize_phone_number(v)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Enter a valid email address (e.g. name@example.com).")
        return cleaned

    def active_reminder_days(self) -> List[int]:
        days: List[int] = []
        if self.remind_3_days_before:
            days.append(3)
        if self.remind_1_day_before:
            days.append(1)
        if self.remind_on_due_date:
            days.append(0)
        return days


class NotificationPreferencesResponse(BaseModel):
    preferences: NotificationPreferencesSchema
    twilio_status: Dict[str, bool] = Field(
        default_factory=dict,
        description="Boolean flags indicating whether server-side Twilio credentials/senders are configured (never exposes secrets).",
    )
    scheduler_running: bool = False
    next_check_at: Optional[str] = None


class NotificationRecordSchema(BaseModel):
    id: str
    merchant: str
    channel: NotificationChannel
    recipient: str
    expected_due_date: Optional[str] = None
    reminder_days_before: Optional[int] = None
    reminder_date: str
    expected_amount: Optional[float] = None
    currency: str = "INR"
    frequency: Optional[str] = None
    message_body: str
    status: NotificationStatus
    provider_status: Optional[str] = None
    provider_sid: Optional[str] = None
    error_message: Optional[str] = None
    is_test: bool = False
    source: Optional[str] = None
    created_at: str


class NotificationHistoryResponse(BaseModel):
    total: int
    records: List[NotificationRecordSchema] = Field(default_factory=list)


class UpcomingReminderSchema(BaseModel):
    merchant: str
    category: str = "Unknown"
    frequency: str
    expected_due_date: str
    expected_amount: float
    currency: str = "INR"
    days_until_due: int
    amount_type: str = "estimated"
    confidence_score: Optional[float] = None
    prediction_source: str = "module2"
    scheduled_reminders: List[Dict[str, object]] = Field(default_factory=list)
    is_due_for_reminder_today: bool = False


class UpcomingRemindersResponse(BaseModel):
    reference_date: str
    timezone: str = "Asia/Kolkata"
    prediction_source: str
    total_upcoming: int
    reminders: List[UpcomingReminderSchema] = Field(default_factory=list)
    skipped_unreliable_count: int = 0


class TestNotificationRequest(BaseModel):
    channel: NotificationChannel = Field(
        ..., description="Channel to test: 'sms', 'whatsapp', or 'email'."
    )


class TestNotificationResponse(BaseModel):
    record: NotificationRecordSchema


class CheckRemindersRequest(BaseModel):
    reference_date: Optional[str] = Field(
        default=None,
        description="Optional ISO YYYY-MM-DD date override for testing reminder triggers.",
    )
    dry_run: bool = Field(
        default=False,
        description="When true, records/returns planned reminders without calling Twilio.",
    )


class CheckRemindersResponse(BaseModel):
    reference_date: str
    timezone: str
    checked_subscriptions: int
    sent_count: int
    delivered_count: int
    failed_count: int
    skipped_count: int
    scheduled_count: int
    records: List[NotificationRecordSchema] = Field(default_factory=list)
    warnings: List[str] = Field(default_factory=list)
