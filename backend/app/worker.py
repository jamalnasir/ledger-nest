"""Celery worker for background jobs (emails, exports, recurring documents)."""

import smtplib
from typing import Any

from celery import Celery
from celery.schedules import crontab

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
    # Run by `celery beat`, or by a worker started with `-B`.
    beat_schedule={
        "automation-daily": {"task": "automation.run_due", "schedule": crontab(hour=5, minute=0)}
    },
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


@celery_app.task(name="automation.run_due")  # type: ignore[untyped-decorator]
def run_automation_task() -> int:
    """Runs every company's active automation rules: reminders and recurring invoices."""
    from app import models  # noqa: F401, PLC0415 (every table must be known to the mapper)
    from app.automation.service import run_all_due  # noqa: PLC0415

    return run_all_due()
