"""year-end closing

Revision ID: 0004
Revises: 0003
Create Date: 2027-01-01 22:26:58.263895

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("fiscal_years", sa.Column("closed_at", sa.DateTime(), nullable=True))
    op.add_column(
        "journal_entries",
        sa.Column(
            "closes_fiscal_year_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
        ),
    )
    op.create_foreign_key(
        op.f("fk_journal_entries_tenant_id_closes_fiscal_year_id_fiscal_years"),
        "journal_entries",
        "fiscal_years",
        ["tenant_id", "closes_fiscal_year_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_constraint(
        op.f("fk_journal_entries_tenant_id_closes_fiscal_year_id_fiscal_years"),
        "journal_entries",
        type_="foreignkey",
    )
    # MySQL made an index with the foreign key's name; it does not go away with the key.
    op.drop_index(
        op.f("fk_journal_entries_tenant_id_closes_fiscal_year_id_fiscal_years"),
        table_name="journal_entries",
    )
    op.drop_column("journal_entries", "closes_fiscal_year_id")
    op.drop_column("fiscal_years", "closed_at")
