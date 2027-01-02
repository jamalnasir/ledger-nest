"""tax engine

Revision ID: 0016
Revises: 0015
Create Date: 2027-01-02 04:19:58.052074

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0016"
down_revision: str | Sequence[str] | None = "0015"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # New required columns carry a default, so that rows made before this keep working:
    # an existing rate is a standard one whose tax on purchases is fully claimed.
    """Upgrade schema."""
    op.create_table(
        "tax_rate_components",
        sa.Column("group_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column(
            "component_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("position", sa.Integer(), nullable=False),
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
            ["tenant_id", "company_id"],
            ["companies.tenant_id", "companies.id"],
            name=op.f("fk_tax_rate_components_tenant_id_company_id_companies"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "component_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            name=op.f("fk_tax_rate_components_tenant_id_component_id_tax_rates"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "group_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            name=op.f("fk_tax_rate_components_tenant_id_group_id_tax_rates"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_tax_rate_components_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tax_rate_components")),
        sa.UniqueConstraint(
            "tenant_id",
            "group_id",
            "component_id",
            name=op.f("uq_tax_rate_components_tenant_id_group_id_component_id"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_tax_rate_components_tenant_id_id")),
    )
    op.add_column(
        "bill_lines",
        sa.Column(
            "reverse_tax_amount",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "bills",
        sa.Column("prices_include_tax", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "bills",
        sa.Column(
            "reverse_tax_total",
            sa.Numeric(precision=19, scale=4),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column("companies", sa.Column("tax_name", sa.String(length=30), nullable=True))
    op.add_column("companies", sa.Column("tax_number_label", sa.String(length=50), nullable=True))
    op.add_column("customers", sa.Column("country", sa.String(length=2), nullable=True))
    op.add_column(
        "invoices",
        sa.Column("prices_include_tax", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "purchase_orders",
        sa.Column("prices_include_tax", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.add_column(
        "tax_rates",
        sa.Column(
            "kind",
            sa.Enum(
                "standard",
                "zero",
                "exempt",
                "out_of_scope",
                "reverse_charge",
                name="taxkind",
                native_enum=False,
                length=20,
            ),
            nullable=False,
            server_default="standard",
        ),
    )
    op.add_column(
        "tax_rates",
        sa.Column(
            "purchase_account_id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            nullable=True,
        ),
    )
    op.add_column(
        "tax_rates",
        sa.Column(
            "recoverable_percent",
            sa.Numeric(precision=7, scale=4),
            nullable=False,
            server_default="100",
        ),
    )
    op.create_foreign_key(
        op.f("fk_tax_rates_tenant_id_purchase_account_id_accounts"),
        "tax_rates",
        "accounts",
        ["tenant_id", "purchase_account_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    op.add_column("vendors", sa.Column("country", sa.String(length=2), nullable=True))


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("vendors", "country")
    op.drop_constraint(
        op.f("fk_tax_rates_tenant_id_purchase_account_id_accounts"), "tax_rates", type_="foreignkey"
    )
    op.drop_column("tax_rates", "recoverable_percent")
    op.drop_column("tax_rates", "purchase_account_id")
    op.drop_column("tax_rates", "kind")
    op.drop_column("purchase_orders", "prices_include_tax")
    op.drop_column("invoices", "prices_include_tax")
    op.drop_column("customers", "country")
    op.drop_column("companies", "tax_number_label")
    op.drop_column("companies", "tax_name")
    op.drop_column("bills", "reverse_tax_total")
    op.drop_column("bills", "prices_include_tax")
    op.drop_column("bill_lines", "reverse_tax_amount")
    op.drop_table("tax_rate_components")
