"""Twilio WhatsApp messaging service using the official Twilio Python SDK."""

from __future__ import annotations

import json
import logging
from typing import Any, Callable, Optional

from config.settings import settings
from services.twilio_sms_service import DeliveryResult, map_twilio_status

logger = logging.getLogger("smart_subscription_detection.whatsapp")


def _format_whatsapp_address(number: str) -> str:
    cleaned = number.strip()
    if cleaned.lower().startswith("whatsapp:"):
        return f"whatsapp:{cleaned[9:].strip()}"
    return f"whatsapp:{cleaned}"


class WhatsAppService:
    """Sends opt-in WhatsApp alerts via Twilio WhatsApp Business/Sandbox API."""

    def __init__(
        self,
        account_sid: Optional[str] = None,
        auth_token: Optional[str] = None,
        from_whatsapp: Optional[str] = None,
        content_sid: Optional[str] = None,
        client_factory: Optional[Callable[[str, str], Any]] = None,
    ) -> None:
        self._account_sid = account_sid
        self._auth_token = auth_token
        self._from_whatsapp = from_whatsapp
        self._content_sid = content_sid
        self._client_factory = client_factory

    @property
    def account_sid(self) -> str:
        return self._account_sid if self._account_sid is not None else settings.twilio_account_sid

    @property
    def auth_token(self) -> str:
        return self._auth_token if self._auth_token is not None else settings.twilio_auth_token

    @property
    def from_whatsapp(self) -> str:
        raw = (
            self._from_whatsapp
            if self._from_whatsapp is not None
            else settings.twilio_whatsapp_number
        )
        return _format_whatsapp_address(raw) if raw else ""

    @property
    def content_sid(self) -> str:
        return (
            self._content_sid
            if self._content_sid is not None
            else settings.twilio_whatsapp_content_sid
        )

    @property
    def is_configured(self) -> bool:
        return bool(self.account_sid and self.auth_token and self.from_whatsapp)

    def _get_client(self) -> Any:
        if self._client_factory is not None:
            return self._client_factory(self.account_sid, self.auth_token)
        from twilio.rest import Client

        return Client(self.account_sid, self.auth_token)

    def send_whatsapp(self, to_number: str, body: str) -> DeliveryResult:
        if not to_number or not to_number.strip():
            return DeliveryResult(
                status="skipped",
                error_message="Recipient WhatsApp number is not configured.",
            )

        if not self.is_configured:
            return DeliveryResult(
                status="skipped",
                error_message=(
                    "Twilio WhatsApp sender is not configured. Set TWILIO_ACCOUNT_SID, "
                    "TWILIO_AUTH_TOKEN, and TWILIO_WHATSAPP_NUMBER in backend .env."
                ),
            )

        formatted_to = _format_whatsapp_address(to_number)
        if self.from_whatsapp.lower() == formatted_to.lower():
            return DeliveryResult(
                status="failed",
                error_message=(
                    "TWILIO_WHATSAPP_NUMBER cannot be the same as the recipient number. "
                    "Set TWILIO_WHATSAPP_NUMBER in backend .env to Twilio's Sandbox sender "
                    "(whatsapp:+14155238886) or your Twilio WhatsApp sender."
                ),
            )

        try:
            client = self._get_client()
            create_kwargs: dict[str, Any] = {
                "from_": self.from_whatsapp,
                "to": formatted_to,
            }
            if self.content_sid:
                create_kwargs["content_sid"] = self.content_sid
                create_kwargs["content_variables"] = json.dumps({"1": body})
            else:
                create_kwargs["body"] = body
            msg = client.messages.create(**create_kwargs)
            raw_status = getattr(msg, "status", None)
            sid = getattr(msg, "sid", None)
            mapped = map_twilio_status(raw_status)
            logger.info(
                "Twilio WhatsApp submitted: status=%s provider_status=%s",
                mapped,
                raw_status,
            )
            return DeliveryResult(
                status=mapped,
                provider_status=str(raw_status) if raw_status else None,
                provider_sid=str(sid) if sid else None,
            )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            logger.warning("Twilio WhatsApp failed: %s", type(exc).__name__)
            return DeliveryResult(
                status="failed",
                error_message=err_msg[:300],
            )
