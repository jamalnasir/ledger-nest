<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo.svg" alt="LedgerNest" width="300">
  </picture>
</p>

Open-source, multi-tenant double-entry accounting system, built with FastAPI, MySQL and React,
and run with Docker Compose.

> **Status: early development.** The modules on the roadmap are built, but the project is
> young and has not been audited. Do not use it for real books yet.

## What is here today

- FastAPI service with health checks, settings, and Alembic migrations
- Tenant isolation at the ORM and database level, with tests
- Sign-up and sign-in: Argon2 passwords, short-lived access tokens, and rotating refresh
  tokens in an httpOnly cookie, with theft detection
- Rate limiting on sign-in and sign-up, counted in Redis (per address, and per email)
- Organisations: a user can belong to several and switch between them
- Roles: owner, admin, accountant, clerk, viewer, checked on every request
- Members: invite people by email, change roles, remove; an organisation always keeps an owner
- Audit log: append-only record of who changed what, written in the same transaction
- Optional demo mode with one demo login per role
- General ledger:
  - chart of accounts, with a default chart for each new organisation
  - financial years of twelve monthly periods that can be closed, reopened and locked
  - journal entries: drafts, posting, and reversal; a posted entry can never be changed
  - posted entries numbered per organisation with no gaps
  - `Idempotency-Key` header, so a retried request does not create a second entry
  - trial balance, and each account's entries with a running balance
  - profit and loss for any date range, and balance sheet as of any date
  - year-end closing, which moves the year's profit or loss to retained earnings and can
    be undone by reopening the year
- Sales and receivables:
  - customers with payment terms, and tax rates
  - invoices and credit notes: drafts, posting, and voiding; posting numbers the document
    and posts its journal entry (receivables, income and tax)
  - payments received against one or more invoices; what is not applied stays on the
    customer's account as credit and can be applied later
  - invoices as PDF, and sent to the customer by email
  - customer statements and aged receivables as of any date
- Purchases and payables:
  - vendors with payment terms
  - purchase orders, which turn into draft bills
  - bills and vendor credits: drafts, posting, and voiding
  - a vendor's invoice number can be posted only once, so a bill is not entered twice
  - payments made against bills, and prepayments
  - aged payables as of any date
- Banking:
  - bank accounts linked to ledger accounts
  - statement import from CSV, with lines imported before skipped
  - matching statement lines to the books, and posting entries for bank charges and the like
  - reconciliation to a statement's closing balance, which locks the matched lines
- Reports: trial balance, profit and loss, balance sheet, cash flow statement, aged
  receivables and payables; comparison with an earlier period; print or save as PDF, and
  CSV export
- Journal entries in a foreign currency, kept in both currencies at the rate entered
- Email: invitations to join an organisation, password reset, email confirmation
- A dashboard with cash, what is owed both ways, this year's result, and what needs attention
- React app with screens for all of the above
- Docker Compose stack: MySQL, Redis, migrations, API, Celery worker, nginx web
- CI: lint, type checks, tests on MySQL, migration check, Docker builds, secret scan

## Quick start

```sh
cp .env.example .env   # then replace every CHANGE_ME value
docker compose up --build
```

Open <http://localhost:8080>. The API documentation is at <http://localhost:8080/api/docs>.

### Demo logins

Set `DEMO_MODE=true` in `.env` and start the stack. This creates a demo organisation with one
account per role, a few posted journal entries, two customers with an invoice each, two
vendors with a bill each, a bank account, and shows one-click demo logins on the sign-in
page. The demo password is
public, so keep demo mode off for any installation that holds real data. Setting it back to
`false` deactivates the demo accounts on the next start.

### Email

By default no email is sent: `MAIL_BACKEND=log` writes each message to the API log instead,
which is enough to try things out (an invitation link is also shown on screen). To send
real email, set `MAIL_BACKEND=smtp` and the `SMTP_*` values in `.env`; see `.env.example`.
Do not leave `MAIL_BACKEND=log` on an installation others use: the log then holds
password-reset links.

For development with hot reload, see [CONTRIBUTING.md](CONTRIBUTING.md). The development
stack sends email to Mailpit, at <http://localhost:8025>.

## Layout

| Path | Contents |
|---|---|
| `backend/app/core` | Settings, database session, shared column types, email, health checks |
| `backend/app/tenancy` | Organisations, members, invitations, roles, tenant isolation |
| `backend/app/auth` | Users, sign-in, tokens, password reset, email confirmation |
| `backend/app/audit` | Append-only audit log |
| `backend/app/demo.py` | Demo accounts, controlled by `DEMO_MODE` |
| `backend/app/ledger` | General ledger: accounts, periods, journal entries, statements |
| `backend/app/sales` | Customers, tax rates, invoices, payments received, aged receivables |
| `backend/app/purchases` | Vendors, purchase orders, bills, payments made, aged payables |
| `backend/app/banking` | Bank accounts, statement import, matching, reconciliation |
| `backend/app/reports` | Cash flow statement and the dashboard |
| `backend/alembic` | Database migrations |
| `frontend/src` | React app: `api`, `components`, `features`, `routes`, `utils` |
| `docs` | Logo files |
| `compose.yaml`, `compose.dev.yaml` | Production-like stack and development overrides |

## How tenants are kept apart

All organisations share one database. Isolation has three layers:

1. **Database:** tenant-scoped tables have `UNIQUE (tenant_id, id)`, and references between
   them are composite foreign keys, so a row cannot point at another tenant's row.
2. **ORM:** every query on a tenant-scoped model is filtered to the active tenant. A query
   with no active tenant, or in a shape the filter cannot reach, is refused.
3. **Tests:** the suite creates two tenants and checks that neither can see or change the
   other's data.

## Roadmap

Done:

1. Foundation: sign-in, organisations, roles, audit log, invitations, password reset
2. General ledger: journals, posting and reversal, periods, financial statements, year-end
   closing, entries in a foreign currency
3. Sales and receivables: customers, invoices, credit notes, payments, statements
4. Purchases and payables: vendors, purchase orders, bills, vendor credits, payments
5. Banking: statement import, matching, reconciliation
6. Reports: cash flow, comparisons, exports, dashboard

Not built yet:

- Invoices and bills in a foreign currency, exchange gains and losses, revaluation
- Refunds of customer and vendor credit
- Vendor statements, and sending purchase orders by email
- Goods received against a purchase order, and part-billing an order
- Bank feeds, and matching one statement line to several entries
- Inventory, fixed asset registers, budgets, recurring documents
- Two-factor sign-in

## Licence

[MIT](LICENSE)
