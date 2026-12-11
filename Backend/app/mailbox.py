"""Deliver invite and reset mail. The message body is never written to the application log."""

import secrets
import smtplib
from email.message import EmailMessage
from email.policy import EmailPolicy
from pathlib import Path

from app.config import get_settings
from app.errors import AppError


def _smtp_ready(settings) -> bool:
    if not settings.smtp_host:
        return False
    if settings.smtp_username and not settings.smtp_password:
        return False
    return True


def deliver(recipient: str, subject: str, body: str) -> None:
    settings = get_settings()
    if settings.app_env != "test" and _smtp_ready(settings):
        _smtp(settings, recipient, subject, body)
        return
    if settings.app_env == "production":
        raise AppError(502, "The email could not be sent. Try again.")
    folder = Path(settings.mailbox_dir or "var/mailbox")
    if not folder.is_absolute():
        folder = Path(__file__).resolve().parents[1] / folder
    folder.mkdir(parents=True, exist_ok=True)
    message = EmailMessage(policy=EmailPolicy(max_line_length=100_000))
    message["To"] = recipient
    message["From"] = settings.smtp_from
    message["Subject"] = subject
    message.set_content(body)
    path = folder / f"{secrets.token_hex(4)}-{_safe(recipient)}-{_safe(subject)}.eml"
    path.write_text(message.as_string(), encoding="utf-8")


def _smtp(settings, recipient: str, subject: str, body: str) -> None:
    message = EmailMessage(policy=EmailPolicy(max_line_length=100_000))
    message["To"] = recipient
    message["From"] = settings.smtp_from
    message["Subject"] = subject
    message.set_content(body)
    try:
        with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=20) as client:
            if settings.smtp_tls:
                client.starttls()
            if settings.smtp_username:
                client.login(settings.smtp_username, settings.smtp_password)
            client.send_message(message)
    except (OSError, smtplib.SMTPException):
        raise AppError(502, "The email could not be sent. Try again.") from None


def _safe(value: str) -> str:
    cleaned = "".join(ch if ch.isalnum() else "-" for ch in value.lower())
    return cleaned[:80] or "mail"
