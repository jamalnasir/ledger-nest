"""companies

Revision ID: 0013
Revises: 0012
Create Date: 2027-01-02 03:30:41.607561

"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0013"
down_revision: str | Sequence[str] | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _add_company_id(table: str) -> None:
    """Adds the column, puts existing rows in their organisation's company, then requires it."""
    company_id = sa.BigInteger().with_variant(sa.Integer(), "sqlite")
    op.add_column(table, sa.Column("company_id", company_id, nullable=True))
    op.execute(
        f"UPDATE {table} SET company_id = (SELECT MIN(companies.id) FROM companies "  # noqa: S608
        f"WHERE companies.tenant_id = {table}.tenant_id)"
    )
    op.alter_column(table, "company_id", existing_type=sa.BigInteger(), nullable=False)


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "companies",
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("legal_name", sa.String(length=200), nullable=True),
        sa.Column("base_currency", sa.String(length=3), nullable=False),
        sa.Column("tax_number", sa.String(length=50), nullable=True),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("city", sa.String(length=100), nullable=True),
        sa.Column("country", sa.String(length=2), nullable=True),
        sa.Column("phone", sa.String(length=50), nullable=True),
        sa.Column("email", sa.String(length=255), nullable=True),
        sa.Column("website", sa.String(length=255), nullable=True),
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
            ["tenant_id"],
            ["tenants.id"],
            name=op.f("fk_companies_tenant_id_tenants"),
            ondelete="RESTRICT",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_companies")),
        sa.UniqueConstraint("tenant_id", "id", name=op.f("uq_companies_tenant_id_id")),
        sa.UniqueConstraint("tenant_id", "name", name=op.f("uq_companies_tenant_id_name")),
    )
    # Every organisation gets one company, which takes over its name and currency.
    op.execute(
        "INSERT INTO companies (tenant_id, name, base_currency, is_active) "
        "SELECT id, name, base_currency, 1 FROM tenants"
    )
    _add_company_id("accounts")
    op.drop_index(op.f("uq_accounts_tenant_id_code"), table_name="accounts")
    op.create_unique_constraint(
        op.f("uq_accounts_tenant_id_company_id_code"),
        "accounts",
        ["tenant_id", "company_id", "code"],
    )
    op.create_foreign_key(
        op.f("fk_accounts_tenant_id_company_id_companies"),
        "accounts",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bank_accounts")
    op.drop_index(op.f("uq_bank_accounts_tenant_id_name"), table_name="bank_accounts")
    op.create_unique_constraint(
        op.f("uq_bank_accounts_tenant_id_company_id_name"),
        "bank_accounts",
        ["tenant_id", "company_id", "name"],
    )
    op.create_foreign_key(
        op.f("fk_bank_accounts_tenant_id_company_id_companies"),
        "bank_accounts",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bank_reconciliations")
    op.create_foreign_key(
        op.f("fk_bank_reconciliations_tenant_id_company_id_companies"),
        "bank_reconciliations",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bank_statement_lines")
    op.create_foreign_key(
        op.f("fk_bank_statement_lines_tenant_id_company_id_companies"),
        "bank_statement_lines",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bill_allocations")
    op.create_foreign_key(
        op.f("fk_bill_allocations_tenant_id_company_id_companies"),
        "bill_allocations",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bill_lines")
    op.create_foreign_key(
        op.f("fk_bill_lines_tenant_id_company_id_companies"),
        "bill_lines",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("bills")
    op.drop_index(op.f("uq_bills_tenant_id_kind_number"), table_name="bills")
    op.create_unique_constraint(
        op.f("uq_bills_tenant_id_company_id_kind_number"),
        "bills",
        ["tenant_id", "company_id", "kind", "number"],
    )
    op.create_foreign_key(
        op.f("fk_bills_tenant_id_company_id_companies"),
        "bills",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("credit_allocations")
    op.create_foreign_key(
        op.f("fk_credit_allocations_tenant_id_company_id_companies"),
        "credit_allocations",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("customer_payments")
    op.drop_index(
        op.f("uq_customer_payments_tenant_id_idempotency_key"), table_name="customer_payments"
    )
    op.drop_index(op.f("uq_customer_payments_tenant_id_number"), table_name="customer_payments")
    op.create_unique_constraint(
        op.f("uq_customer_payments_tenant_id_company_id_idempotency_key"),
        "customer_payments",
        ["tenant_id", "company_id", "idempotency_key"],
    )
    op.create_unique_constraint(
        op.f("uq_customer_payments_tenant_id_company_id_number"),
        "customer_payments",
        ["tenant_id", "company_id", "number"],
    )
    op.create_foreign_key(
        op.f("fk_customer_payments_tenant_id_company_id_companies"),
        "customer_payments",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("customers")
    op.drop_index(op.f("uq_customers_tenant_id_name"), table_name="customers")
    op.create_unique_constraint(
        op.f("uq_customers_tenant_id_company_id_name"),
        "customers",
        ["tenant_id", "company_id", "name"],
    )
    op.create_foreign_key(
        op.f("fk_customers_tenant_id_company_id_companies"),
        "customers",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("document_sequences")
    op.drop_index(op.f("uq_document_sequences_tenant_id_name"), table_name="document_sequences")
    op.create_unique_constraint(
        op.f("uq_document_sequences_tenant_id_company_id_name"),
        "document_sequences",
        ["tenant_id", "company_id", "name"],
    )
    op.create_foreign_key(
        op.f("fk_document_sequences_tenant_id_company_id_companies"),
        "document_sequences",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("fiscal_years")
    op.drop_index(op.f("uq_fiscal_years_tenant_id_start_date"), table_name="fiscal_years")
    op.create_unique_constraint(
        op.f("uq_fiscal_years_tenant_id_company_id_start_date"),
        "fiscal_years",
        ["tenant_id", "company_id", "start_date"],
    )
    op.create_foreign_key(
        op.f("fk_fiscal_years_tenant_id_company_id_companies"),
        "fiscal_years",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("invoice_lines")
    op.create_foreign_key(
        op.f("fk_invoice_lines_tenant_id_company_id_companies"),
        "invoice_lines",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("invoices")
    op.drop_index(op.f("uq_invoices_tenant_id_kind_number"), table_name="invoices")
    op.create_unique_constraint(
        op.f("uq_invoices_tenant_id_company_id_kind_number"),
        "invoices",
        ["tenant_id", "company_id", "kind", "number"],
    )
    op.create_foreign_key(
        op.f("fk_invoices_tenant_id_company_id_companies"),
        "invoices",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("journal_entries")
    op.drop_index(
        op.f("uq_journal_entries_tenant_id_idempotency_key"), table_name="journal_entries"
    )
    op.drop_index(op.f("uq_journal_entries_tenant_id_number"), table_name="journal_entries")
    op.create_unique_constraint(
        op.f("uq_journal_entries_tenant_id_company_id_idempotency_key"),
        "journal_entries",
        ["tenant_id", "company_id", "idempotency_key"],
    )
    op.create_unique_constraint(
        op.f("uq_journal_entries_tenant_id_company_id_number"),
        "journal_entries",
        ["tenant_id", "company_id", "number"],
    )
    op.create_foreign_key(
        op.f("fk_journal_entries_tenant_id_company_id_companies"),
        "journal_entries",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("journal_lines")
    op.create_foreign_key(
        op.f("fk_journal_lines_tenant_id_company_id_companies"),
        "journal_lines",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("payment_allocations")
    op.create_foreign_key(
        op.f("fk_payment_allocations_tenant_id_company_id_companies"),
        "payment_allocations",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("periods")
    op.drop_index(op.f("uq_periods_tenant_id_start_date"), table_name="periods")
    op.create_unique_constraint(
        op.f("uq_periods_tenant_id_company_id_start_date"),
        "periods",
        ["tenant_id", "company_id", "start_date"],
    )
    op.create_foreign_key(
        op.f("fk_periods_tenant_id_company_id_companies"),
        "periods",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("purchase_order_lines")
    op.create_foreign_key(
        op.f("fk_purchase_order_lines_tenant_id_company_id_companies"),
        "purchase_order_lines",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("purchase_orders")
    op.drop_index(op.f("uq_purchase_orders_tenant_id_number"), table_name="purchase_orders")
    op.create_unique_constraint(
        op.f("uq_purchase_orders_tenant_id_company_id_number"),
        "purchase_orders",
        ["tenant_id", "company_id", "number"],
    )
    op.create_foreign_key(
        op.f("fk_purchase_orders_tenant_id_company_id_companies"),
        "purchase_orders",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("purchase_settings")
    op.drop_index(op.f("uq_purchase_settings_tenant_id"), table_name="purchase_settings")
    op.create_unique_constraint(
        op.f("uq_purchase_settings_tenant_id_company_id"),
        "purchase_settings",
        ["tenant_id", "company_id"],
    )
    op.create_foreign_key(
        op.f("fk_purchase_settings_tenant_id_company_id_companies"),
        "purchase_settings",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("sales_settings")
    op.drop_index(op.f("uq_sales_settings_tenant_id"), table_name="sales_settings")
    op.create_unique_constraint(
        op.f("uq_sales_settings_tenant_id_company_id"),
        "sales_settings",
        ["tenant_id", "company_id"],
    )
    op.create_foreign_key(
        op.f("fk_sales_settings_tenant_id_company_id_companies"),
        "sales_settings",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("tax_rates")
    op.drop_index(op.f("uq_tax_rates_tenant_id_name"), table_name="tax_rates")
    op.create_unique_constraint(
        op.f("uq_tax_rates_tenant_id_company_id_name"),
        "tax_rates",
        ["tenant_id", "company_id", "name"],
    )
    op.create_foreign_key(
        op.f("fk_tax_rates_tenant_id_company_id_companies"),
        "tax_rates",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("vendor_credit_allocations")
    op.create_foreign_key(
        op.f("fk_vendor_credit_allocations_tenant_id_company_id_companies"),
        "vendor_credit_allocations",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("vendor_payments")
    op.drop_index(
        op.f("uq_vendor_payments_tenant_id_idempotency_key"), table_name="vendor_payments"
    )
    op.drop_index(op.f("uq_vendor_payments_tenant_id_number"), table_name="vendor_payments")
    op.create_unique_constraint(
        op.f("uq_vendor_payments_tenant_id_company_id_idempotency_key"),
        "vendor_payments",
        ["tenant_id", "company_id", "idempotency_key"],
    )
    op.create_unique_constraint(
        op.f("uq_vendor_payments_tenant_id_company_id_number"),
        "vendor_payments",
        ["tenant_id", "company_id", "number"],
    )
    op.create_foreign_key(
        op.f("fk_vendor_payments_tenant_id_company_id_companies"),
        "vendor_payments",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )
    _add_company_id("vendors")
    op.drop_index(op.f("uq_vendors_tenant_id_name"), table_name="vendors")
    op.create_unique_constraint(
        op.f("uq_vendors_tenant_id_company_id_name"), "vendors", ["tenant_id", "company_id", "name"]
    )
    op.create_foreign_key(
        op.f("fk_vendors_tenant_id_company_id_companies"),
        "vendors",
        "companies",
        ["tenant_id", "company_id"],
        ["tenant_id", "id"],
        ondelete="RESTRICT",
    )


def downgrade() -> None:
    """Downgrade schema. It fails if an organisation has more than one company with data."""
    op.drop_constraint(
        op.f("fk_vendors_tenant_id_company_id_companies"), "vendors", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_vendors_tenant_id_company_id_name"), "vendors", type_="unique")
    op.create_index(
        op.f("uq_vendors_tenant_id_name"), "vendors", ["tenant_id", "name"], unique=True
    )
    op.drop_column("vendors", "company_id")
    op.drop_constraint(
        op.f("fk_vendor_payments_tenant_id_company_id_companies"),
        "vendor_payments",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_vendor_payments_tenant_id_company_id_number"), "vendor_payments", type_="unique"
    )
    op.drop_constraint(
        op.f("uq_vendor_payments_tenant_id_company_id_idempotency_key"),
        "vendor_payments",
        type_="unique",
    )
    op.create_index(
        op.f("uq_vendor_payments_tenant_id_number"),
        "vendor_payments",
        ["tenant_id", "number"],
        unique=True,
    )
    op.create_index(
        op.f("uq_vendor_payments_tenant_id_idempotency_key"),
        "vendor_payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
    )
    op.drop_column("vendor_payments", "company_id")
    op.drop_constraint(
        op.f("fk_vendor_credit_allocations_tenant_id_company_id_companies"),
        "vendor_credit_allocations",
        type_="foreignkey",
    )
    op.drop_column("vendor_credit_allocations", "company_id")
    op.drop_constraint(
        op.f("fk_tax_rates_tenant_id_company_id_companies"), "tax_rates", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_tax_rates_tenant_id_company_id_name"), "tax_rates", type_="unique")
    op.create_index(
        op.f("uq_tax_rates_tenant_id_name"), "tax_rates", ["tenant_id", "name"], unique=True
    )
    op.drop_column("tax_rates", "company_id")
    op.drop_constraint(
        op.f("fk_sales_settings_tenant_id_company_id_companies"),
        "sales_settings",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_sales_settings_tenant_id_company_id"), "sales_settings", type_="unique"
    )
    op.create_index(
        op.f("uq_sales_settings_tenant_id"), "sales_settings", ["tenant_id"], unique=True
    )
    op.drop_column("sales_settings", "company_id")
    op.drop_constraint(
        op.f("fk_purchase_settings_tenant_id_company_id_companies"),
        "purchase_settings",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_purchase_settings_tenant_id_company_id"), "purchase_settings", type_="unique"
    )
    op.create_index(
        op.f("uq_purchase_settings_tenant_id"), "purchase_settings", ["tenant_id"], unique=True
    )
    op.drop_column("purchase_settings", "company_id")
    op.drop_constraint(
        op.f("fk_purchase_orders_tenant_id_company_id_companies"),
        "purchase_orders",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_purchase_orders_tenant_id_company_id_number"), "purchase_orders", type_="unique"
    )
    op.create_index(
        op.f("uq_purchase_orders_tenant_id_number"),
        "purchase_orders",
        ["tenant_id", "number"],
        unique=True,
    )
    op.drop_column("purchase_orders", "company_id")
    op.drop_constraint(
        op.f("fk_purchase_order_lines_tenant_id_company_id_companies"),
        "purchase_order_lines",
        type_="foreignkey",
    )
    op.drop_column("purchase_order_lines", "company_id")
    op.drop_constraint(
        op.f("fk_periods_tenant_id_company_id_companies"), "periods", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_periods_tenant_id_company_id_start_date"), "periods", type_="unique"
    )
    op.create_index(
        op.f("uq_periods_tenant_id_start_date"), "periods", ["tenant_id", "start_date"], unique=True
    )
    op.drop_column("periods", "company_id")
    op.drop_constraint(
        op.f("fk_payment_allocations_tenant_id_company_id_companies"),
        "payment_allocations",
        type_="foreignkey",
    )
    op.drop_column("payment_allocations", "company_id")
    op.drop_constraint(
        op.f("fk_journal_lines_tenant_id_company_id_companies"), "journal_lines", type_="foreignkey"
    )
    op.drop_column("journal_lines", "company_id")
    op.drop_constraint(
        op.f("fk_journal_entries_tenant_id_company_id_companies"),
        "journal_entries",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_journal_entries_tenant_id_company_id_number"), "journal_entries", type_="unique"
    )
    op.drop_constraint(
        op.f("uq_journal_entries_tenant_id_company_id_idempotency_key"),
        "journal_entries",
        type_="unique",
    )
    op.create_index(
        op.f("uq_journal_entries_tenant_id_number"),
        "journal_entries",
        ["tenant_id", "number"],
        unique=True,
    )
    op.create_index(
        op.f("uq_journal_entries_tenant_id_idempotency_key"),
        "journal_entries",
        ["tenant_id", "idempotency_key"],
        unique=True,
    )
    op.drop_column("journal_entries", "company_id")
    op.drop_constraint(
        op.f("fk_invoices_tenant_id_company_id_companies"), "invoices", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_invoices_tenant_id_company_id_kind_number"), "invoices", type_="unique"
    )
    op.create_index(
        op.f("uq_invoices_tenant_id_kind_number"),
        "invoices",
        ["tenant_id", "kind", "number"],
        unique=True,
    )
    op.drop_column("invoices", "company_id")
    op.drop_constraint(
        op.f("fk_invoice_lines_tenant_id_company_id_companies"), "invoice_lines", type_="foreignkey"
    )
    op.drop_column("invoice_lines", "company_id")
    op.drop_constraint(
        op.f("fk_fiscal_years_tenant_id_company_id_companies"), "fiscal_years", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_fiscal_years_tenant_id_company_id_start_date"), "fiscal_years", type_="unique"
    )
    op.create_index(
        op.f("uq_fiscal_years_tenant_id_start_date"),
        "fiscal_years",
        ["tenant_id", "start_date"],
        unique=True,
    )
    op.drop_column("fiscal_years", "company_id")
    op.drop_constraint(
        op.f("fk_document_sequences_tenant_id_company_id_companies"),
        "document_sequences",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_document_sequences_tenant_id_company_id_name"),
        "document_sequences",
        type_="unique",
    )
    op.create_index(
        op.f("uq_document_sequences_tenant_id_name"),
        "document_sequences",
        ["tenant_id", "name"],
        unique=True,
    )
    op.drop_column("document_sequences", "company_id")
    op.drop_constraint(
        op.f("fk_customers_tenant_id_company_id_companies"), "customers", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_customers_tenant_id_company_id_name"), "customers", type_="unique")
    op.create_index(
        op.f("uq_customers_tenant_id_name"), "customers", ["tenant_id", "name"], unique=True
    )
    op.drop_column("customers", "company_id")
    op.drop_constraint(
        op.f("fk_customer_payments_tenant_id_company_id_companies"),
        "customer_payments",
        type_="foreignkey",
    )
    op.drop_constraint(
        op.f("uq_customer_payments_tenant_id_company_id_number"),
        "customer_payments",
        type_="unique",
    )
    op.drop_constraint(
        op.f("uq_customer_payments_tenant_id_company_id_idempotency_key"),
        "customer_payments",
        type_="unique",
    )
    op.create_index(
        op.f("uq_customer_payments_tenant_id_number"),
        "customer_payments",
        ["tenant_id", "number"],
        unique=True,
    )
    op.create_index(
        op.f("uq_customer_payments_tenant_id_idempotency_key"),
        "customer_payments",
        ["tenant_id", "idempotency_key"],
        unique=True,
    )
    op.drop_column("customer_payments", "company_id")
    op.drop_constraint(
        op.f("fk_credit_allocations_tenant_id_company_id_companies"),
        "credit_allocations",
        type_="foreignkey",
    )
    op.drop_column("credit_allocations", "company_id")
    op.drop_constraint(op.f("fk_bills_tenant_id_company_id_companies"), "bills", type_="foreignkey")
    op.drop_constraint(op.f("uq_bills_tenant_id_company_id_kind_number"), "bills", type_="unique")
    op.create_index(
        op.f("uq_bills_tenant_id_kind_number"),
        "bills",
        ["tenant_id", "kind", "number"],
        unique=True,
    )
    op.drop_column("bills", "company_id")
    op.drop_constraint(
        op.f("fk_bill_lines_tenant_id_company_id_companies"), "bill_lines", type_="foreignkey"
    )
    op.drop_column("bill_lines", "company_id")
    op.drop_constraint(
        op.f("fk_bill_allocations_tenant_id_company_id_companies"),
        "bill_allocations",
        type_="foreignkey",
    )
    op.drop_column("bill_allocations", "company_id")
    op.drop_constraint(
        op.f("fk_bank_statement_lines_tenant_id_company_id_companies"),
        "bank_statement_lines",
        type_="foreignkey",
    )
    op.drop_column("bank_statement_lines", "company_id")
    op.drop_constraint(
        op.f("fk_bank_reconciliations_tenant_id_company_id_companies"),
        "bank_reconciliations",
        type_="foreignkey",
    )
    op.drop_column("bank_reconciliations", "company_id")
    op.drop_constraint(
        op.f("fk_bank_accounts_tenant_id_company_id_companies"), "bank_accounts", type_="foreignkey"
    )
    op.drop_constraint(
        op.f("uq_bank_accounts_tenant_id_company_id_name"), "bank_accounts", type_="unique"
    )
    op.create_index(
        op.f("uq_bank_accounts_tenant_id_name"), "bank_accounts", ["tenant_id", "name"], unique=True
    )
    op.drop_column("bank_accounts", "company_id")
    op.drop_constraint(
        op.f("fk_accounts_tenant_id_company_id_companies"), "accounts", type_="foreignkey"
    )
    op.drop_constraint(op.f("uq_accounts_tenant_id_company_id_code"), "accounts", type_="unique")
    op.create_index(
        op.f("uq_accounts_tenant_id_code"), "accounts", ["tenant_id", "code"], unique=True
    )
    op.drop_column("accounts", "company_id")
    op.drop_table("companies")
