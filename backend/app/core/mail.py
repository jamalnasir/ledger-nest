"""Sending email.

Callers build an `Email` and pass it to `send`, after committing the change the email is
about. What happens next depends on the MAIL_BACKEND setting: see `Settings`.
"""

import base64
import logging
import smtplib
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Any

from app.core.config import get_settings

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Attachment:
    filename: str
    content: bytes
    mime_type: str = "application/pdf"


@dataclass(frozen=True)
class Email:
    to: str
    subject: str
    # Plain text. No HTML is sent, so nothing a user typed can turn into markup.
    body: str
    attachments: tuple[Attachment, ...] = ()


# Where the "memory" backend keeps what was sent, for tests to read.
outbox: list[Email] = []


def link(path: str) -> str:
    """An address in the web app, for use in an email."""
    return f"{get_settings().app_url.rstrip('/')}{path}"


def send(email: Email) -> None:
    """Sends an email, or queues it for the worker. Raises if it cannot be queued."""
    backend = get_settings().mail_backend
    if backend == "memory":
        outbox.append(email)
    elif backend == "log":
        logger.warning(
            "MAIL_BACKEND=log, so this email was not sent.\nTo: %s\nSubject: %s\n\n%s",
            email.to,
            email.subject,
            email.body,
        )
    else:
        from app.worker import send_email_task  # noqa: PLC0415 (the worker imports this module)

        send_email_task.delay(to_payload(email))


def to_payload(email: Email) -> dict[str, Any]:
    """The email as JSON, for the task queue."""
    return {
        "to": email.to,
        "subject": email.subject,
        "body": email.body,
        "attachments": [
            {
                "filename": a.filename,
                "content": base64.b64encode(a.content).decode(),
                "mime_type": a.mime_type,
            }
            for a in email.attachments
        ],
    }


def from_payload(payload: dict[str, Any]) -> Email:
    return Email(
        to=payload["to"],
        subject=payload["subject"],
        body=payload["body"],
        attachments=tuple(
            Attachment(a["filename"], base64.b64decode(a["content"]), a["mime_type"])
            for a in payload["attachments"]
        ),
    )


def deliver(email: Email) -> None:
    """Sends an email through the configured SMTP server. Called by the worker."""
    settings = get_settings()
    if not settings.smtp_host:
        raise RuntimeError("MAIL_BACKEND is smtp but SMTP_HOST is not set")
    message = EmailMessage()
    message["From"] = settings.mail_from
    message["To"] = email.to
    message["Subject"] = email.subject
    message.set_content(email.body)
    for attachment in email.attachments:
        maintype, _, subtype = attachment.mime_type.partition("/")
        message.add_attachment(
            attachment.content, maintype=maintype, subtype=subtype, filename=attachment.filename
        )

    smtp_class = smtplib.SMTP_SSL if settings.smtp_security == "ssl" else smtplib.SMTP
    with smtp_class(settings.smtp_host, settings.smtp_port, timeout=30) as server:
        if settings.smtp_security == "starttls":
            server.starttls()
        if settings.smtp_username:
            server.login(settings.smtp_username, settings.smtp_password.get_secret_value())
        server.send_message(message)
