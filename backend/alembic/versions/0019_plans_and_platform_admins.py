"""plans and platform admins

Revision ID: 0019
Revises: 0018
Create Date: 2027-01-02 05:24:03.187750

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0019"
down_revision: str | Sequence[str] | None = "0018"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "plans",
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("price_note", sa.String(length=100), nullable=True),
        sa.Column("max_companies", sa.Integer(), nullable=True),
        sa.Column("max_members", sa.Integer(), nullable=True),
        sa.Column("max_documents_per_month", sa.Integer(), nullable=True),
        sa.Column("max_ai_calls_per_month", sa.Integer(), nullable=True),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("trial_days", sa.Integer(), nullable=False),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_plans")),
        sa.UniqueConstraint("code", name=op.f("uq_plans_code")),
    )
    # The plan every organisation starts on: no limits and every feature, so an
    # installation that serves one business is not held to anything.
    plans = sa.table(
        "plans",
        sa.column("code", sa.String),
        sa.column("name", sa.String),
        sa.column("description", sa.String),
        sa.column("features", sa.JSON),
        sa.column("trial_days", sa.Integer),
        sa.column("is_default", sa.Boolean),
        sa.column("is_active", sa.Boolean),
    )
    op.bulk_insert(
        plans,
        [
            {
                "code": "standard",
                "name": "Standard",
                "description": "Everything, with no limits.",
                "features": ["ai", "custom_roles", "e_invoicing"],
                "trial_days": 0,
                "is_default": True,
                "is_active": True,
            }
        ],
    )
    op.add_column(
        "tenants",
        sa.Column("plan_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True),
    )
    op.add_column(
        "tenants",
        sa.Column(
            "subscription_status", sa.String(length=20), nullable=False, server_default="active"
        ),
    )
    op.add_column("tenants", sa.Column("trial_ends_at", sa.DateTime(), nullable=True))
    op.add_column("tenants", sa.Column("feature_overrides", sa.JSON(), nullable=True))
    op.create_foreign_key(op.f("fk_tenants_plan_id_plans"), "tenants", "plans", ["plan_id"], ["id"])
    op.add_column(
        "users",
        sa.Column("is_platform_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "is_platform_admin")
    op.drop_constraint(op.f("fk_tenants_plan_id_plans"), "tenants", type_="foreignkey")
    op.drop_column("tenants", "feature_overrides")
    op.drop_column("tenants", "trial_ends_at")
    op.drop_column("tenants", "subscription_status")
    op.drop_column("tenants", "plan_id")
    op.drop_table("plans")
