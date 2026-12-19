"""Multi-provider SMS messaging service (Fast2SMS, TextBelt, or Twilio)."""

from __future__ import annotations

import logging
import re
from typing import Any, Callable, Optional

import httpx

from config.settings import settings
from services.twilio_sms_service import DeliveryResult, TwilioSMSService

logger = logging.getLogger("smart_subscription_detection.sms")


def _indian_10_digit(phone: str) -> str:
    digits = re.sub(r"\D", "", phone)
    if len(digits) == 12 and digits.startswith("91"):
        return digits[2:]
    if len(digits) >= 10:
        return digits[-10:]
    return digits


class SMSService:
    """Sends SMS via Fast2SMS, TextBelt, or Twilio based on SMS_PROVIDER / env."""

    def __init__(
        self,
        provider: Optional[str] = None,
        fast2sms_api_key: Optional[str] = None,
        textbelt_api_key: Optional[str] = None,
        twilio_service: Optional[TwilioSMSService] = None,
        http_post: Optional[Callable[..., Any]] = None,
    ) -> None:
        self._provider = provider
        self._fast2sms_api_key = fast2sms_api_key
        self._textbelt_api_key = textbelt_api_key
        self._twilio_service = twilio_service or TwilioSMSService()
        self._http_post = http_post or httpx.post

    @property
    def fast2sms_api_key(self) -> str:
        return (
            self._fast2sms_api_key
            if self._fast2sms_api_key is not None
            else settings.fast2sms_api_key
        )

    @property
    def textbelt_api_key(self) -> str:
        return (
            self._textbelt_api_key
            if self._textbelt_api_key is not None
            else settings.textbelt_api_key
        )

    @property
    def active_provider(self) -> str:
        configured = (self._provider if self._provider is not None else settings.sms_provider).lower()
        if configured in {"fast2sms", "textbelt", "twilio"}:
            return configured
        if self.fast2sms_api_key:
            return "fast2sms"
        if self.textbelt_api_key:
            return "textbelt"
        if self._twilio_service.is_configured:
            return "twilio"
        return "none"

    @property
    def is_configured(self) -> bool:
        prov = self.active_provider
        if prov == "fast2sms":
            return bool(self.fast2sms_api_key)
        if prov == "textbelt":
            return bool(self.textbelt_api_key)
        if prov == "twilio":
            return self._twilio_service.is_configured
        return False

    def send_sms(self, to_number: str, body: str) -> DeliveryResult:
        if not to_number or not to_number.strip():
            return DeliveryResult(
                status="skipped",
                error_message="Recipient mobile number is not configured.",
            )

        prov = self.active_provider
        if prov == "fast2sms":
            return self._send_fast2sms(to_number.strip(), body)
        if prov == "textbelt":
            return self._send_textbelt(to_number.strip(), body)
        if prov == "twilio":
            return self._twilio_service.send_sms(to_number, body)

        return DeliveryResult(
            status="skipped",
            error_message=(
                "SMS sender is not configured. Set FAST2SMS_API_KEY or TEXTBELT_API_KEY "
                "(or Twilio credentials) in backend .env."
            ),
        )

    def _send_fast2sms(self, to_number: str, body: str) -> DeliveryResult:
        if not self.fast2sms_api_key:
            return DeliveryResult(
                status="skipped",
                error_message="FAST2SMS_API_KEY is not configured in backend .env.",
            )
        try:
            resp = self._http_post(
                "https://www.fast2sms.com/dev/bulkV2",
                headers={"authorization": self.fast2sms_api_key},
                json={
                    "route": "q",
                    "message": body,
                    "language": "english",
                    "flash": 0,
                    "numbers": _indian_10_digit(to_number),
                },
                timeout=15.0,
            )
            data = resp.json()
            if resp.status_code == 200 and data.get("return") is True:
                req_id = data.get("request_id")
                return DeliveryResult(
                    status="sent",
                    provider_status="fast2sms_accepted",
                    provider_sid=str(req_id) if req_id else None,
                )
            err = data.get("message") or resp.text or f"HTTP {resp.status_code}"
            return DeliveryResult(status="failed", error_message=str(err)[:300])
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            logger.warning("Fast2SMS failed: %s", type(exc).__name__)
            return DeliveryResult(status="failed", error_message=err_msg[:300])

    def _send_textbelt(self, to_number: str, body: str) -> DeliveryResult:
        if not self.textbelt_api_key:
            return DeliveryResult(
                status="skipped",
                error_message="TEXTBELT_API_KEY is not configured in backend .env.",
            )
        try:
            resp = self._http_post(
                "https://textbelt.com/text",
                data={
                    "phone": to_number,
                    "message": body,
                    "key": self.textbelt_api_key,
                },
                timeout=15.0,
            )
            data = resp.json()
            if data.get("success") is True:
                text_id = data.get("textId")
                return DeliveryResult(
                    status="sent",
                    provider_status="textbelt_accepted",
                    provider_sid=str(text_id) if text_id else None,
                )
            err = data.get("error") or resp.text or f"HTTP {resp.status_code}"
            return DeliveryResult(status="failed", error_message=str(err)[:300])
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            logger.warning("TextBelt SMS failed: %s", type(exc).__name__)
            return DeliveryResult(status="failed", error_message=err_msg[:300])
