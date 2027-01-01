"""Celery worker for background jobs (emails, exports, recurring documents)."""

import smtplib
from typing import Any

from celery import Celery

from app.core import mail
from app.core.config import get_settings

settings = get_settings()

celery_app = Celery("ledgernest", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    task_acks_late=True,
    broker_connection_retry_on_startup=True,
)


@celery_app.task(name="system.ping")  # type: ignore[untyped-decorator]
def ping() -> str:
    return "pong"


@celery_app.task(  # type: ignore[untyped-decorator]
    name="mail.send",
    autoretry_for=(OSError, smtplib.SMTPException),
    retry_backoff=30,
    retry_backoff_max=3600,
    max_retries=8,
)
def send_email_task(payload: dict[str, Any]) -> None:
    """Sends one email. A server that cannot be reached is tried again, for a few hours."""
    mail.deliver(mail.from_payload(payload))
