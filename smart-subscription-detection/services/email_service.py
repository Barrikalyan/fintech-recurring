"""SMTP email notification service (Python smtplib equivalent of Nodemailer)."""

from __future__ import annotations

import logging
import smtplib
from email.message import EmailMessage
from typing import Callable, Optional

from config.settings import settings
from services.twilio_sms_service import DeliveryResult

logger = logging.getLogger("smart_subscription_detection.email")


class EmailService:
    """Sends subscription alert emails via SMTP (Gmail App Password, Outlook, etc.)."""

    def __init__(
        self,
        host: Optional[str] = None,
        port: Optional[int] = None,
        username: Optional[str] = None,
        password: Optional[str] = None,
        from_email: Optional[str] = None,
        use_tls: Optional[bool] = None,
        smtp_factory: Optional[Callable[[str, int], smtplib.SMTP]] = None,
    ) -> None:
        self._host = host
        self._port = port
        self._username = username
        self._password = password
        self._from_email = from_email
        self._use_tls = use_tls
        self._smtp_factory = smtp_factory

    @property
    def host(self) -> str:
        return self._host if self._host is not None else settings.smtp_host

    @property
    def port(self) -> int:
        return self._port if self._port is not None else settings.smtp_port

    @property
    def username(self) -> str:
        return self._username if self._username is not None else settings.smtp_username

    @property
    def password(self) -> str:
        return self._password if self._password is not None else settings.smtp_password

    @property
    def from_email(self) -> str:
        return self._from_email if self._from_email is not None else settings.smtp_from_email

    @property
    def use_tls(self) -> bool:
        return self._use_tls if self._use_tls is not None else settings.smtp_use_tls

    @property
    def is_configured(self) -> bool:
        return bool(self.host and self.username and self.password and self.from_email)

    def _open_smtp(self) -> smtplib.SMTP:
        if self._smtp_factory is not None:
            return self._smtp_factory(self.host, self.port)
        if self.port == 465:
            return smtplib.SMTP_SSL(self.host, self.port, timeout=15)
        return smtplib.SMTP(self.host, self.port, timeout=15)

    def send_email(self, to_email: str, subject: str, body: str) -> DeliveryResult:
        if not to_email or not to_email.strip():
            return DeliveryResult(
                status="skipped",
                error_message="Recipient email address is not configured.",
            )

        if not self.is_configured:
            return DeliveryResult(
                status="skipped",
                error_message=(
                    "SMTP email sender is not configured. Set SMTP_HOST, SMTP_PORT, "
                    "SMTP_USERNAME, and SMTP_PASSWORD in backend .env."
                ),
            )

        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = self.from_email
        msg["To"] = to_email.strip()
        msg.set_content(body)

        try:
            with self._open_smtp() as server:
                if self.use_tls and self.port != 465:
                    server.starttls()
                server.login(self.username, self.password)
                server.send_message(msg)
            logger.info("SMTP email sent to recipient")
            return DeliveryResult(
                status="sent",
                provider_status="smtp_accepted",
            )
        except smtplib.SMTPServerDisconnected as exc:
            hint = (
                " Gmail requires a 16-character App Password (not your regular Gmail password) when 2-Step Verification is enabled."
                if "gmail" in self.host.lower()
                else ""
            )
            logger.warning("SMTP disconnected: %s", type(exc).__name__)
            return DeliveryResult(
                status="failed",
                error_message=(f"{exc}{hint}")[:300],
            )
        except Exception as exc:
            err_msg = str(exc) or type(exc).__name__
            logger.warning("SMTP email failed: %s", type(exc).__name__)
            return DeliveryResult(
                status="failed",
                error_message=err_msg[:300],
            )
