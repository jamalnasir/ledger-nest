"""Plans: what an organisation may use when LedgerNest is run as a service for many.

A plan is data. An installation that serves one business keeps the plan it starts with,
which has no limits and every feature, and never needs to look at this.
"""

from typing import Any

from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, IdMixin, TimestampMixin

# What a plan can switch on. Everything else is part of every plan.
FEATURES: dict[str, str] = {
    "ai": "AI features",
    "custom_roles": "Roles of your own",
    "e_invoicing": "Electronic invoices",
}


class Plan(IdMixin, TimestampMixin, Base):
    __tablename__ = "plans"

    code: Mapped[str] = mapped_column(String(40), unique=True)
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str | None] = mapped_column(String(500))
    # What it costs, as words for people: "29 USD a month". Nothing is charged from here.
    price_note: Mapped[str | None] = mapped_column(String(100))
    # Limits. Empty means no limit.
    max_companies: Mapped[int | None]
    max_members: Mapped[int | None]
    # Invoices, bills and expenses posted in a calendar month, over all companies.
    max_documents_per_month: Mapped[int | None]
    max_ai_calls_per_month: Mapped[int | None]
    # Names from FEATURES.
    features: Mapped[list[Any]] = mapped_column(JSON)
    # A new organisation on this plan starts with a trial of this many days. 0: no trial.
    trial_days: Mapped[int] = mapped_column(default=0)
    # The plan new organisations get. Exactly one plan is the default.
    is_default: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)
