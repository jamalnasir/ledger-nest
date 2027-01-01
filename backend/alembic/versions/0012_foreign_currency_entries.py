"""foreign currency entries

Revision ID: 0012
Revises: 0011
Create Date: 2027-01-02 02:07:27.695993

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0012"
down_revision: str | Sequence[str] | None = "0011"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column("journal_entries", sa.Column("currency", sa.String(length=3), nullable=True))
    op.add_column(
        "journal_entries",
        sa.Column("exchange_rate", sa.Numeric(precision=18, scale=8), nullable=True),
    )
    # Existing lines are in the organisation's own currency: no foreign amounts.
    for column in ("foreign_debit", "foreign_credit"):
        op.add_column(
            "journal_lines",
            sa.Column(
                column, sa.Numeric(precision=19, scale=4), nullable=False, server_default="0"
            ),
        )
        op.alter_column(
            "journal_lines",
            column,
            existing_type=sa.Numeric(precision=19, scale=4),
            existing_nullable=False,
            server_default=None,
        )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("journal_lines", "foreign_credit")
    op.drop_column("journal_lines", "foreign_debit")
    op.drop_column("journal_entries", "exchange_rate")
    op.drop_column("journal_entries", "currency")
