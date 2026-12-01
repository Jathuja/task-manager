from __future__ import annotations

import html
import logging
from email.message import EmailMessage
from typing import Protocol

import aiosmtplib

from core.config import Settings
from core.exceptions import ServiceUnavailableError

logger = logging.getLogger(__name__)


class EmailService(Protocol):
    @property
    def is_configured(self) -> bool: ...

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> None: ...

    async def send_verification_email(
        self, *, to_email: str, username: str, verify_link: str, expires_hours: int
    ) -> None: ...

    async def send_password_reset_email(
        self, *, to_email: str, username: str, reset_link: str, expires_minutes: int
    ) -> None: ...


class SmtpEmailService:
    """Async SMTP email delivery service using aiosmtplib."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @property
    def is_configured(self) -> bool:
        return self.settings.is_email_configured

    async def send_email(
        self,
        *,
        to_email: str,
        subject: str,
        text_body: str,
        html_body: str,
    ) -> None:
        if not self.is_configured:
            raise ServiceUnavailableError("Email delivery is not configured or is disabled.")

        assert self.settings.smtp_host
        msg = EmailMessage()
        msg["From"] = f"{self.settings.smtp_from_name} <{self.settings.smtp_from_email}>"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.set_content(text_body)
        msg.add_alternative(html_body, subtype="html")

        try:
            await aiosmtplib.send(
                msg,
                hostname=self.settings.smtp_host,
                port=self.settings.smtp_port,
                username=self.settings.smtp_username or None,
                password=self.settings.smtp_password or None,
                use_tls=self.settings.smtp_use_tls,
                start_tls=self.settings.smtp_starttls,
                timeout=self.settings.smtp_timeout_seconds,
            )
            domain = to_email.split("@", 1)[-1] if "@" in to_email else "unknown"
            logger.info("Sent transactional email subject=%r to_domain=%s", subject, domain)
        except Exception as exc:
            logger.error("SMTP email delivery failed: %s", type(exc).__name__)
            raise ServiceUnavailableError("Failed to deliver email. Please try again later.") from exc

    async def send_verification_email(
        self, *, to_email: str, username: str, verify_link: str, expires_hours: int
    ) -> None:
        safe_user = html.escape(username)
        safe_link = html.escape(verify_link, quote=True)
        subject = "Verify your PlanNex email address"
        text_body = (
            f"Hi {username},\n\n"
            f"Please verify your email address for PlanNex by visiting the link below:\n"
            f"{verify_link}\n\n"
            f"This link expires in {expires_hours} hour(s) and can only be used once.\n"
            f"If you did not request this, you can safely ignore this email.\n"
        )
        html_body = (
            f"<p>Hi {safe_user},</p>"
            f"<p>Please verify your email address for PlanNex by clicking the link below:</p>"
            f'<p><a href="{safe_link}">Verify Email Address</a></p>'
            f"<p>This link expires in {expires_hours} hour(s) and can only be used once.</p>"
            f"<p>If you did not request this, you can safely ignore this email.</p>"
        )
        await self.send_email(
            to_email=to_email,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )

    async def send_password_reset_email(
        self, *, to_email: str, username: str, reset_link: str, expires_minutes: int
    ) -> None:
        safe_user = html.escape(username)
        safe_link = html.escape(reset_link, quote=True)
        subject = "Reset your PlanNex password"
        text_body = (
            f"Hi {username},\n\n"
            f"We received a request to reset your PlanNex password. Use the link below:\n"
            f"{reset_link}\n\n"
            f"This link expires in {expires_minutes} minute(s) and can only be used once.\n"
            f"If you did not request a password reset, you can safely ignore this email.\n"
        )
        html_body = (
            f"<p>Hi {safe_user},</p>"
            f"<p>We received a request to reset your PlanNex password.</p>"
            f'<p><a href="{safe_link}">Reset Password</a></p>'
            f"<p>This link expires in {expires_minutes} minute(s) and can only be used once.</p>"
            f"<p>If you did not request a password reset, you can safely ignore this email.</p>"
        )
        await self.send_email(
            to_email=to_email,
            subject=subject,
            text_body=text_body,
            html_body=html_body,
        )
