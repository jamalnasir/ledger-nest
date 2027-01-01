"""banking and reconciliation

Revision ID: 0007
Revises: 0006
Create Date: 2027-01-02 01:34:52.477587

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0007"
down_revision: str | Sequence[str] | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "bank_accounts",
        sa.Column("name", sa.String(length=100), nullable=False),
        sa.Column(
            "account_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("bank_name", sa.String(length=100), nullable=True),
        sa.Column("account_number", sa.String(length=50), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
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
        sa.ForeignKeyConstraint(
            ["tenant_id", "account_id"],
            ["accounts.tenant_id", "accounts.id"],
            name=op.f("fk_bank_accounts_tenant_id_account_id_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_bank_accounts_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_accounts")),
        sa.UniqueConstraint(
            "tenant_id", "account_id", name=op.f("uq_bank_accounts_tenant_id_account_id")
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_bank_accounts_tenant_id_id")),
        sa.UniqueConstraint("tenant_id", "name", name=op.f("uq_bank_accounts_tenant_id_name")),
    )
    op.create_table(
        "bank_reconciliations",
        sa.Column(
            "bank_account_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("statement_date", sa.Date(), nullable=False),
        sa.Column("statement_balance", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("ledger_balance", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("outstanding_total", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column(
            "finished_by_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column("finished_at", sa.DateTime(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.ForeignKeyConstraint(
            ["finished_by_id"],
            ["users.id"],
            name=op.f("fk_bank_reconciliations_finished_by_id_users"),
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bank_account_id"],
            ["bank_accounts.tenant_id", "bank_accounts.id"],
            name=op.f("fk_bank_reconciliations_tenant_id_bank_account_id_bank_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_bank_reconciliations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_reconciliations")),
        sa.UniqueConstraint(
            "tenant_id",
            "bank_account_id",
            "statement_date",
            name=op.f("uq_bank_reconciliations_tenant_id_bank_account_id_statement_date"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_bank_reconciliations_tenant_id_id")),
    )
    op.create_table(
        "bank_statement_lines",
        sa.Column(
            "bank_account_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("line_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("reference", sa.String(length=100), nullable=True),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("fingerprint", sa.String(length=64), nullable=False),
        sa.Column(
            "journal_line_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=True
        ),
        sa.Column("matched_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.CheckConstraint("amount <> 0", name=op.f("ck_bank_statement_lines_amount_is_not_zero")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bank_account_id"],
            ["bank_accounts.tenant_id", "bank_accounts.id"],
            name=op.f("fk_bank_statement_lines_tenant_id_bank_account_id_bank_accounts"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "journal_line_id"],
            ["journal_lines.tenant_id", "journal_lines.id"],
            name=op.f("fk_bank_statement_lines_tenant_id_journal_line_id_journal_lines"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_bank_statement_lines_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_bank_statement_lines")),
        sa.UniqueConstraint(
            "tenant_id",
            "bank_account_id",
            "fingerprint",
            name=op.f("uq_bank_statement_lines_tenant_id_bank_account_id_fingerprint"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_bank_statement_lines_tenant_id_id")),
        sa.UniqueConstraint(
            "tenant_id",
            "journal_line_id",
            name=op.f("uq_bank_statement_lines_tenant_id_journal_line_id"),
        ),
    )
    op.create_index(
        "ix_bank_statement_lines_tenant_id_bank_account_id",
        "bank_statement_lines",
        ["tenant_id", "bank_account_id", "line_date"],
        unique=False,
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_table("bank_statement_lines")
    op.drop_table("bank_reconciliations")
    op.drop_table("bank_accounts")
