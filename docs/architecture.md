# Architecture

How the code is laid out, and how organisations and companies are kept apart.

## Layout

| Path | Contents |
|---|---|
| `backend/app/core` | Settings, database session, shared column types, email, health checks |
| `backend/app/tenancy` | Organisations, companies, members, invitations, roles, tenant and company isolation |
| `backend/app/auth` | Users, sign-in, two-factor codes, sessions, password reset, email confirmation |
| `backend/app/audit` | Append-only audit log |
| `backend/app/demo.py` | Demo accounts, controlled by `DEMO_MODE` |
| `backend/app/ledger` | General ledger: accounts, periods, journal entries, statements, branches and departments, document numbers, opening balances |
| `backend/app/sales` | Customers, tax rates, quotations, invoices, payments received, aged receivables |
| `backend/app/purchases` | Vendors, purchase orders, bills, expenses, payments made, aged payables |
| `backend/app/banking` | Bank accounts, statement import, matching, reconciliation |
| `backend/app/reports` | Cash flow statement and the dashboard |
| `backend/app/platform` | Plans, limits, and the area for the people who run the service |
| `backend/app/ai` | AI providers, the features that use them, and the record of every call |
| `backend/app/items` | Products and services, and the report of what was sold and bought |
| `backend/app/inventory` | Warehouses, stock movements and costing, adjustments, transfers |
| `backend/app/assets` | Fixed asset register, depreciation runs, disposals |
| `backend/app/currency` | Open foreign balances, last-used rates, revaluation |
| `backend/app/budgets` | Budgets and budget against actual |
| `backend/app/loans` | Loans, repayment schedules, instalments |
| `backend/app/projects` | Projects, time entries, invoicing time |
| `backend/app/payroll` | Payroll runs received from an HR system, and their posting |
| `backend/app/approvals` | Approval rules and requests |
| `backend/app/automation` | Automation rules and the daily run |
| `backend/app/portal` | Portal links, the public portal, payment providers |
| `backend/app/insights` | Consolidation, revenue schedules, cash forecast, entries to check, accountant's screen |
| `backend/app/tax` | Tax calculation, country presets, tax report, electronic invoices |
| `backend/alembic` | Database migrations |
| `frontend/src` | React app: `api`, `components`, `features`, `i18n`, `routes`, `utils` |
| `frontend/e2e` | Browser tests (Playwright) |
| `scripts` | Backup, restore and restore-check |
| `docs` | These documents, the logo and screenshots |
| `compose.yaml`, `compose.dev.yaml` | Production-like stack and development overrides |

## How tenants are kept apart

All organisations share one database. Isolation has three layers:

1. **Database:** tenant-scoped tables have `UNIQUE (tenant_id, id)`, and references between
   them are composite foreign keys, so a row cannot point at another tenant's row.
2. **ORM:** every query on a tenant-scoped model is filtered to the active tenant. A query
   with no active tenant, or in a shape the filter cannot reach, is refused.
3. **Tests:** the suite creates two tenants and checks that neither can see or change the
   other's data.

Companies inside an organisation are kept apart the same way: every table that holds books
carries a `company_id`, and queries are filtered to the company being worked in. A request
names it with the `X-Company-Id` header; without one, the member's first company is used.
