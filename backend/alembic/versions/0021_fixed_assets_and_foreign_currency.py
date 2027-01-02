"""fixed assets and foreign currency documents

Revision ID: 0021
Revises: 0020
Create Date: 2027-01-02 12:28:36.226492

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0021"
down_revision: str | Sequence[str] | None = "0020"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "depreciation_runs",
        sa.Column("number", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("posted", "void", name="runstatus", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("total", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column(
            "journal_entry_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column(
            "created_by_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("voided_at", sa.DateTime(), nullable=True),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "company_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_depreciation_runs_created_by_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name=op.f("fk_depreciation_runs_tenant_id_company_id_companies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            name=op.f("fk_depreciation_runs_tenant_id_journal_entry_id_journal_entries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_depreciation_runs_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_depreciation_runs")),
        sa.UniqueConstraint(
            "tenant_id",
            "company_id",
            "number",
            name=op.f("uq_depreciation_runs_tenant_id_company_id_number"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_depreciation_runs_tenant_id_id")),
    )
    op.create_table(
        "fixed_assets",
        sa.Column("code", sa.String(length=50), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("description", sa.String(length=500), nullable=True),
        sa.Column("acquired_on", sa.Date(), nullable=False),
        sa.Column("cost", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("salvage_value", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column(
            "method",
            sa.Enum(
                "straight_line",
                "declining_balance",
                name="depreciationmethod",
                native_enum=False,
                length=20,
            ),
            nullable=False,
        ),
        sa.Column("useful_life_months", sa.Integer(), nullable=True),
        sa.Column("annual_rate", sa.Numeric(precision=7, scale=4), nullable=True),
        sa.Column("depreciation_start", sa.Date(), nullable=False),
        sa.Column(
            "asset_account_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "accumulated_account_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
        ),
        sa.Column(
            "expense_account_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=False,
        ),
        sa.Column("accumulated_depreciation", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("depreciated_through", sa.Date(), nullable=True),
        sa.Column(
            "status",
            sa.Enum("active", "disposed", name="assetstatus", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("disposed_on", sa.Date(), nullable=True),
        sa.Column("disposal_proceeds", sa.Numeric(precision=19, scale=4), nullable=True),
        sa.Column(
            "disposal_entry_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "company_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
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
        sa.CheckConstraint("cost > 0", name=op.f("ck_fixed_assets_cost_is_positive")),
        sa.CheckConstraint(
            "salvage_value >= 0 AND salvage_value <= cost",
            name=op.f("ck_fixed_assets_salvage_within_cost"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "accumulated_account_id"],
            ["accounts.tenant_id", "accounts.id"],
            name=op.f("fk_fixed_assets_tenant_id_accumulated_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_account_id"],
            ["accounts.tenant_id", "accounts.id"],
            name=op.f("fk_fixed_assets_tenant_id_asset_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name=op.f("fk_fixed_assets_tenant_id_company_id_companies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "disposal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            name=op.f("fk_fixed_assets_tenant_id_disposal_entry_id_journal_entries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "expense_account_id"],
            ["accounts.tenant_id", "accounts.id"],
            name=op.f("fk_fixed_assets_tenant_id_expense_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_fixed_assets_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_fixed_assets")),
        sa.UniqueConstraint(
            "tenant_id",
            "company_id",
            "code",
            name=op.f("uq_fixed_assets_tenant_id_company_id_code"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_fixed_assets_tenant_id_id")),
    )
    op.create_table(
        "revaluations",
        sa.Column("number", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column(
            "status",
            sa.Enum("posted", "void", name="revaluationstatus", native_enum=False, length=20),
            nullable=False,
        ),
        sa.Column("as_of", sa.Date(), nullable=False),
        sa.Column("rates", sa.JSON(), nullable=False),
        sa.Column("result", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column(
            "journal_entry_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column(
            "reversal_entry_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column(
            "created_by_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("voided_at", sa.DateTime(), nullable=True),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "company_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["created_by_id"], ["users.id"], name=op.f("fk_revaluations_created_by_id_users")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name=op.f("fk_revaluations_tenant_id_company_id_companies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            name=op.f("fk_revaluations_tenant_id_journal_entry_id_journal_entries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "reversal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            name=op.f("fk_revaluations_tenant_id_reversal_entry_id_journal_entries"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_revaluations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_revaluations")),
        sa.UniqueConstraint(
            "tenant_id",
            "company_id",
            "number",
            name=op.f("uq_revaluations_tenant_id_company_id_number"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_revaluations_tenant_id_id")),
    )
    op.create_table(
        "depreciation_lines",
        sa.Column("run_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("asset_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("previous_through", sa.Date(), nullable=True),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "company_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_depreciation_lines_amount_is_positive")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "asset_id"],
            ["fixed_assets.tenant_id", "fixed_assets.id"],
            name=op.f("fk_depreciation_lines_tenant_id_asset_id_fixed_assets"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name=op.f("fk_depreciation_lines_tenant_id_company_id_companies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "run_id"],
            ["depreciation_runs.tenant_id", "depreciation_runs.id"],
            name=op.f("fk_depreciation_lines_tenant_id_run_id_depreciation_runs"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_depreciation_lines_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_depreciation_lines")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_depreciation_lines_tenant_id_id")),
        sa.UniqueConstraint(
            "tenant_id",
            "run_id",
            "asset_id",
            name=op.f("uq_depreciation_lines_tenant_id_run_id_asset_id"),
        ),
    )
    op.add_column(
        "bill_allocations",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "bill_allocations",
        sa.Column(
            "payment_base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column("bills", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column(
        "bills", sa.Column("exchange_rate", sa.Numeric(precision=18, scale=8), nullable=True)
    )
    op.add_column(
        "bills",
        sa.Column(
            "base_total",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "credit_allocations",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "credit_allocations",
        sa.Column(
            "credit_base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column("customer_payments", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column(
        "customer_payments",
        sa.Column("exchange_rate", sa.Numeric(precision=18, scale=8), nullable=True),
    )
    op.add_column(
        "customer_payments",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column("invoices", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column(
        "invoices", sa.Column("exchange_rate", sa.Numeric(precision=18, scale=8), nullable=True)
    )
    op.add_column(
        "invoices",
        sa.Column(
            "base_total",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "payment_allocations",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "payment_allocations",
        sa.Column(
            "payment_base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "vendor_credit_allocations",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "vendor_credit_allocations",
        sa.Column(
            "credit_base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column("vendor_payments", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column(
        "vendor_payments",
        sa.Column("exchange_rate", sa.Numeric(precision=18, scale=8), nullable=True),
    )
    op.add_column(
        "vendor_payments",
        sa.Column(
            "base_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )

    # Everything entered so far is in the company's own currency, so what a document or
    # a payment is worth in that currency is simply its amount.
    op.execute("UPDATE invoices SET base_total = total")
    op.execute("UPDATE bills SET base_total = total")
    op.execute("UPDATE customer_payments SET base_amount = amount")
    op.execute("UPDATE vendor_payments SET base_amount = amount")
    op.execute("UPDATE payment_allocations SET base_amount = amount, payment_base_amount = amount")
    op.execute("UPDATE bill_allocations SET base_amount = amount, payment_base_amount = amount")
    op.execute("UPDATE credit_allocations SET base_amount = amount, credit_base_amount = amount")
    op.execute(
        "UPDATE vendor_credit_allocations SET base_amount = amount, credit_base_amount = amount"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("vendor_payments", "base_amount")
    op.drop_column("vendor_payments", "exchange_rate")
    op.drop_column("vendor_payments", "currency")
    op.drop_column("vendor_credit_allocations", "credit_base_amount")
    op.drop_column("vendor_credit_allocations", "base_amount")
    op.drop_column("payment_allocations", "payment_base_amount")
    op.drop_column("payment_allocations", "base_amount")
    op.drop_column("invoices", "base_total")
    op.drop_column("invoices", "exchange_rate")
    op.drop_column("invoices", "currency")
    op.drop_column("customer_payments", "base_amount")
    op.drop_column("customer_payments", "exchange_rate")
    op.drop_column("customer_payments", "currency")
    op.drop_column("credit_allocations", "credit_base_amount")
    op.drop_column("credit_allocations", "base_amount")
    op.drop_column("bills", "base_total")
    op.drop_column("bills", "exchange_rate")
    op.drop_column("bills", "currency")
    op.drop_column("bill_allocations", "payment_base_amount")
    op.drop_column("bill_allocations", "base_amount")
    op.drop_table("depreciation_lines")
    op.drop_table("revaluations")
    op.drop_table("fixed_assets")
    op.drop_table("depreciation_runs")
