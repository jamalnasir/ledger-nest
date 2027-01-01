"""cash flow sections

Revision ID: 0009
Revises: 0008
Create Date: 2027-01-02 01:50:02.795919

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0009"
down_revision: str | Sequence[str] | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "accounts",
        sa.Column(
            "cash_flow",
            sa.Enum(
                "operating",
                "investing",
                "financing",
                name="cashflowsection",
                native_enum=False,
                length=20,
            ),
            nullable=True,
        ),
    )
    # The accounts of the default chart that are not operating. Only rows that still
    # carry the default name are touched.
    op.execute(
        "UPDATE accounts SET cash_flow = 'investing' WHERE code = '1500' AND name = 'Equipment'"
    )
    op.execute(
        "UPDATE accounts SET cash_flow = 'financing' WHERE code = '2300' AND name = 'Loans payable'"
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("accounts", "cash_flow")
