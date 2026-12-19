from datetime import date, datetime
from decimal import Decimal
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_serializer, field_validator

NotificationChannel = Literal["in_app", "email", "sms", "whatsapp"]
NotificationStatus = Literal["scheduled", "sent", "delivered", "failed", "skipped"]

_PHONE_CLEAN_RE = re.compile(r"[^\d+]")
_E164_RE = re.compile(r"^\+[1-9]\d{7,14}$")
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _fmt_dec(val: Decimal | None) -> str | None:
    if val is None:
        return None
    return f"{val.quantize(Decimal('0.01'))}"


def normalize_phone_number(value: str | None) -> str | None:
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


class NotificationPreferencesUpdate(BaseModel):
    enabled: bool = True
    email: str | None = Field(default=None, max_length=255)
    mobile_number: str | None = Field(default=None, max_length=32)
    whatsapp_number: str | None = Field(default=None, max_length=32)
    in_app_enabled: bool = True
    email_enabled: bool = True
    sms_enabled: bool = False
    whatsapp_enabled: bool = False
    remind_3_days_before: bool = True
    remind_1_day_before: bool = True
    remind_on_due_date: bool = True
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)

    @field_validator("mobile_number", "whatsapp_number", mode="before")
    @classmethod
    def _validate_phone(cls, v: str | None) -> str | None:
        return normalize_phone_number(v)

    @field_validator("email", mode="before")
    @classmethod
    def _validate_email(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.strip()
        if not cleaned:
            return None
        if not _EMAIL_RE.match(cleaned):
            raise ValueError("Enter a valid email address (e.g. name@example.com).")
        return cleaned.lower()


class NotificationPreferencesRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    enabled: bool
    email: str | None = None
    mobile_number: str | None = None
    whatsapp_number: str | None = None
    in_app_enabled: bool
    email_enabled: bool
    sms_enabled: bool
    whatsapp_enabled: bool
    remind_3_days_before: bool
    remind_1_day_before: bool
    remind_on_due_date: bool
    timezone: str
    updated_at: datetime | None = None


class NotificationPreferencesResponse(BaseModel):
    preferences: NotificationPreferencesRead
    channel_status: dict[str, bool] = Field(default_factory=dict)


class UpcomingReminderItem(BaseModel):
    merchant: str
    category: str
    frequency: str
    expected_due_date: str
    expected_amount: Decimal
    days_until_due: int
    reminder_days_before: int
    reminder_date: str
    message_preview: str

    @field_serializer("expected_amount")
    def serialize_amount(self, value: Decimal) -> str:
        return f"{value.quantize(Decimal('0.01'))}"


class UpcomingRemindersResponse(BaseModel):
    reference_date: str
    timezone: str
    total_upcoming: int
    reminders: list[UpcomingReminderItem]


class NotificationRecordRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    merchant: str
    channel: NotificationChannel
    recipient: str
    expected_due_date: date | None = None
    reminder_days_before: int | None = None
    reminder_date: date
    expected_amount: Decimal | None = None
    frequency: str | None = None
    message_body: str
    status: NotificationStatus
    is_read: bool
    error_message: str | None = None
    created_at: datetime

    @field_serializer("expected_amount")
    def serialize_amount(self, value: Decimal | None) -> str | None:
        return _fmt_dec(value)


class NotificationHistoryResponse(BaseModel):
    total: int
    unread_count: int
    records: list[NotificationRecordRead]


class TestNotificationRequest(BaseModel):
    channel: NotificationChannel = "in_app"


class TestNotificationResponse(BaseModel):
    record: NotificationRecordRead


class CheckRemindersRequest(BaseModel):
    reference_date: date | None = None
    dry_run: bool = False
    upload_id: UUID | None = None


class CheckRemindersResponse(BaseModel):
    reference_date: str
    timezone: str
    checked_subscriptions: int
    sent_count: int
    delivered_count: int
    failed_count: int
    skipped_count: int
    scheduled_count: int
    records: list[NotificationRecordRead]
    warnings: list[str] = Field(default_factory=list)
