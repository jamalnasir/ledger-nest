"""credit notes and money on account

Revision ID: 0008
Revises: 0007
Create Date: 2027-01-02 01:45:07.208365

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


_KINDS = {"bills": ("bill", "vendor_credit"), "invoices": ("invoice", "credit_note")}


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "credit_allocations",
        sa.Column(
            "credit_note_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column(
            "invoice_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("allocated_on", sa.Date(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.CheckConstraint("amount > 0", name=op.f("ck_credit_allocations_amount_is_positive")),
        sa.ForeignKeyConstraint(
            ["tenant_id", "credit_note_id"],
            ["invoices.tenant_id", "invoices.id"],
            name=op.f("fk_credit_allocations_tenant_id_credit_note_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "invoice_id"],
            ["invoices.tenant_id", "invoices.id"],
            name=op.f("fk_credit_allocations_tenant_id_invoice_id_invoices"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_credit_allocations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_credit_allocations")),
        sa.UniqueConstraint(
            "tenant_id",
            "credit_note_id",
            "invoice_id",
            name=op.f("uq_credit_allocations_tenant_id_credit_note_id_invoice_id"),
        ),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_credit_allocations_tenant_id_id")),
    )
    op.create_index(
        "ix_credit_allocations_tenant_id_invoice_id",
        "credit_allocations",
        ["tenant_id", "invoice_id"],
        unique=False,
    )
    op.create_table(
        "vendor_credit_allocations",
        sa.Column(
            "vendor_credit_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.Column("bill_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("allocated_on", sa.Date(), nullable=False),
        sa.Column(
            "id",
            sa.BigInteger().with_variant(sa.Integer(), "sqlite"),
            autoincrement=True,
            nullable=False,
        ),
        sa.Column(
            "tenant_id", sa.BigInteger().with_variant(sa.Integer(), "sqlite"), nullable=False
        ),
        sa.CheckConstraint(
            "amount > 0", name=op.f("ck_vendor_credit_allocations_amount_is_positive")
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "bill_id"],
            ["bills.tenant_id", "bills.id"],
            name=op.f("fk_vendor_credit_allocations_tenant_id_bill_id_bills"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vendor_credit_id"],
            ["bills.tenant_id", "bills.id"],
            name=op.f("fk_vendor_credit_allocations_tenant_id_vendor_credit_id_bills"),
            ondelete="RESTRICT",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_vendor_credit_allocations_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_vendor_credit_allocations")),
        sa.UniqueConstraint(
            "tenant_id", "id", name=op.f("uq_vendor_credit_allocations_tenant_id_id")
        ),
        sa.UniqueConstraint(
            "tenant_id",
            "vendor_credit_id",
            "bill_id",
            name=op.f("uq_vendor_credit_allocations_tenant_id_vendor_credit_id_bill_id"),
        ),
    )
    op.create_index(
        "ix_vendor_credit_allocations_tenant_id_bill_id",
        "vendor_credit_allocations",
        ["tenant_id", "bill_id"],
        unique=False,
    )
    # Existing documents are invoices and bills; existing allocations were made on the
    # date of their payment.
    for table, default in (("bills", "bill"), ("invoices", "invoice")):
        op.add_column(
            table,
            sa.Column(
                "kind",
                sa.Enum(*_KINDS[table], name=f"{default}kind", native_enum=False, length=20),
                nullable=False,
                server_default=default,
            ),
        )
        op.alter_column(table, "kind", existing_type=sa.String(20), server_default=None)
        op.create_unique_constraint(
            op.f(f"uq_{table}_tenant_id_kind_number"), table, ["tenant_id", "kind", "number"]
        )
        op.drop_index(op.f(f"uq_{table}_tenant_id_number"), table_name=table)

    for table, payments in (
        ("bill_allocations", "vendor_payments"),
        ("payment_allocations", "customer_payments"),
    ):
        op.add_column(table, sa.Column("allocated_on", sa.Date(), nullable=True))
        op.execute(
            f"UPDATE {table} SET allocated_on = (SELECT payment_date FROM {payments} "  # noqa: S608
            f"WHERE {payments}.id = {table}.payment_id)"
        )
        op.alter_column(table, "allocated_on", existing_type=sa.Date(), nullable=False)


def downgrade() -> None:
    """Downgrade schema. It fails if credit notes or vendor credits exist: void or keep them."""
    op.drop_column("payment_allocations", "allocated_on")
    op.drop_constraint(op.f("uq_invoices_tenant_id_kind_number"), "invoices", type_="unique")
    op.create_index(
        op.f("uq_invoices_tenant_id_number"), "invoices", ["tenant_id", "number"], unique=True
    )
    op.drop_column("invoices", "kind")
    op.drop_constraint(op.f("uq_bills_tenant_id_kind_number"), "bills", type_="unique")
    op.create_index(
        op.f("uq_bills_tenant_id_number"), "bills", ["tenant_id", "number"], unique=True
    )
    op.drop_column("bills", "kind")
    op.drop_column("bill_allocations", "allocated_on")
    op.drop_table("vendor_credit_allocations")
    op.drop_table("credit_allocations")
