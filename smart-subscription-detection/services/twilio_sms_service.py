"""Twilio SMS messaging service using the official Twilio Python SDK."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Callable, Optional

from config.settings import settings

logger = logging.getLogger("smart_subscription_detection.twilio_sms")


@dataclass(frozen=True)
class DeliveryResult:
    """Normalized provider send outcome (never claims delivered without confirmation)."""

    status: str  # sent | delivered | failed | skipped
    provider_status: Optional[str] = None
    provider_sid: Optional[str] = None
    error_message: Optional[str] = None


def map_twilio_status(raw_status: Optional[str]) -> str:
    """Map Twilio message status faithfully without fabricating delivery."""
    normalized = (raw_status or "").strip().lower()
    if normalized == "delivered":
        return "delivered"
    if normalized in {"failed", "undelivered", "canceled"}:
        return "failed"
    return "sent"


class TwilioSMSService:
    """Sends SMS notifications via Twilio REST API."""

    def __init__(
        self,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        from_number: Optional[str] = None,
        client_factory: Optional[Callable[[str, str], Any]] = None,
    ) -> None:
        self._account_sid = account_sid
        self._auth_token = auth_token
        self._from_number = from_number
        self._client_factory = client_factory

    @property
    def account_sid(self) -> str:
        return self._account_sid if self._account_sid is not None else settings.twilio_account_sid

    @property
    def auth_token(self) -> str:
        return self._auth_token if self._auth_token is not None else settings.twilio_auth_token

    @property
    def from_number(self) -> str:
        return self._from_number if self._from_number is not None else settings.twilio_phone_number

    @property
    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token and self.from_number)

    def _get_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory(self.account_sid, self.auth_token)
        from twilio.rest import Client

        return Client(self.account_sid, self.auth_token)

    def send_sms(self, to_number: str, body: str) -> DeliveryResult:
        if not to_number or not to_number.strip():
            return DeliveryResult(
                status="skipped",
                error_message="Recipient mobile number is not configured.",
            )

        if not self.is_configured:
            return DeliveryResult(
                status="skipped",
                error_message=(
                    "Twilio SMS sender is not configured. Set TWILIO_ACCOUNT_SID, "
                    "TWILIO_AUTH_TOKEN, and TWILIO_PHONE_NUMBER in backend .env."
                ),
            )

        if self.from_number.strip() == to_number.strip():
            return DeliveryResult(
                status="failed",
                error_message=(
                    "TWILIO_PHONE_NUMBER cannot be the same as the recipient number. "
                    "Set TWILIO_PHONE_NUMBER in backend .env to your Twilio-issued sender number."
                ),
            )

        try:
            client = self._get_client()
            msg = client.messages.create(
                body=body,
                from_=self.from_number,
                to=to_number.strip(),
            )
            raw_status = getattr(msg, "status", None)
            sid = getattr(msg, "sid", None)
            mapped = map_twilio_status(raw_status)
            logger.info("Twilio SMS submitted: status=%s provider_status=%s", mapped, raw_status)
            return DeliveryResult(
                status=mapped,
                provider_status=str(raw_status) if raw_status else None,
                provider_sid=str(sid) if sid else None,
            )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            logger.warning("Twilio SMS failed: %s", type(exc).__name__)
            return DeliveryResult(
                status="failed",
                error_message=err_msg[:300],
            )
