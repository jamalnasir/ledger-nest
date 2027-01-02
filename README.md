<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo.svg" alt="LedgerNest" width="300">
  </picture>
</p>

Open-source, multi-tenant double-entry accounting system, built with FastAPI, MySQL and React,
and run with Docker Compose.

## What is here today

- FastAPI service with health checks, settings, and Alembic migrations
- Tenant isolation at the ORM and database level, with tests
- Sign-up and sign-in: Argon2 passwords, short-lived access tokens, and rotating refresh
  tokens in an httpOnly cookie, with theft detection
- Rate limiting on sign-in and sign-up, counted in Redis (per address, and per email)
- Two-factor sign-in with an authenticator app and recovery codes; a list of where an
  account is signed in, with sign-out of any of them; sign-in history
- Organisations: a user can belong to several and switch between them
- Companies: an organisation holds one or more companies, each a legal entity with its own
  books, currency, profile and document numbers
- Branches and departments: optional tags on journal entries, invoices and bills, with
  profit and loss for each one
- Roles: owner, admin, accountant, clerk, viewer, checked on every request
- Roles of your own: a level (none, view, draft, post, admin) for each part of the
  application, and a limit on how much a person may post
- A company can ask for a second person: whoever prepares a document cannot post it
- Members: invite people by email, change roles, limit a person to some companies, remove;
  an organisation always keeps an owner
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
  - opening balances for a company that moves from another system
- Products and services: a catalogue with the usual price, account and tax of each item
  for sales and for purchases. Choosing an item fills a line in. A report shows what was
  sold and bought of each.
- Inventory, for products whose stock is tracked:
  - warehouses, and the quantity and value of each item in each one, now or on any day
  - a bill puts stock in at what it cost (with any tax that cannot be claimed back); an
    invoice takes it out and posts its cost from inventory to cost of goods sold
  - average cost or first in, first out, chosen for the company
  - credit notes and vendor credits bring stock back or send it back
  - stock adjustments for opening stock, counts, damage and loss; transfers between
    warehouses
  - more than there is cannot be sold, and stock that has been sold on cannot be undone
    by voiding its bill
  - the history of each item, and a reorder level that marks low stock
  - the stock report shows the inventory account next to it, so a difference is seen
- Fixed assets: a register of equipment and other things kept for years; straight-line
  or declining-balance depreciation, posted for every asset up to a month end in one run
  that catches up missed months; disposal with the gain or loss; assets brought in
  part-depreciated from another system
- Foreign currency: invoices, bills, credit notes and payments in any currency, each at
  its own rate; exchange gains and losses posted when a document is settled at another
  rate; revaluation of what is open at a period end, taken back the next day; aged
  balances, the tax report and stock values all in the company's currency
- Budgets: a plan for each income and expense account over a financial year, compared
  with the books up to any date
- Loans: the repayment schedule of a loan in equal instalments, with each instalment
  split into principal and interest as it is paid
- Projects: jobs that gather invoices, bills, expenses and hours; income, costs and
  profit of each; unbilled time turned into a draft invoice
- Payroll: pay runs received from an HR or payroll system (or pasted in) as drafts, then
  checked and posted as one entry. Pay itself is not worked out here
- Approval workflows: for each kind of document, an amount from which a senior member
  must approve it before it is posted; nobody approves their own request, and a draft
  changed afterwards needs approving again
- Automation: rules that run once a day, or when asked: reminders by email for overdue
  invoices, and invoices made again every week, month, quarter or year
- Portals: a secret link gives a customer their invoices to download and pay, or a
  vendor their bills and what has been paid, with no account
- Online payment: a customer pays an invoice through a payment provider from the
  portal, and the payment is recorded when the provider's signed notification arrives.
  Stripe Checkout is built in; other providers are one class each
- Sales and receivables:
  - customers with payment terms, and tax rates
  - quotations: drafted, sent, accepted or declined, as PDF, and turned into an invoice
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
  - expenses paid on the spot from a bank, cash or card account, posted as they are
    recorded, with tax taken out of the amount on the receipt
  - aged payables as of any date
- Tax, for any country: VAT, GST, sales tax or another tax are all set up as rates
  - kinds of rate: standard, zero-rated, exempt, out of scope, reverse charge
  - groups for taxes charged together, such as a federal and a state tax, each posted to
    its own account
  - prices with tax added or with tax included
  - a share of tax on purchases that can be claimed back; the rest is added to the cost
  - the reverse charge on bills: the tax is both owed and claimed
  - starting rates for seventeen countries, to check and change; what the tax and its
    registration number are called is set for each company
  - a tax report by rate for any dates, which agrees with the ledger
  - invoices show tax for each percentage, and can be downloaded as an electronic invoice
    (UBL 2.1, laid out after EN 16931)
- AI, off until it is connected and allowed: it only proposes, a person checks and saves,
  and every call is recorded
  - each company can connect Claude, OpenAI, Gemini or DeepSeek with its own key, stored
    encrypted; or the server can provide one
  - reads a vendor's bill or a receipt into a draft bill or expense to check
  - warns when a document looks like one already in the books
  - suggests accounts for expense lines, and what a bank statement line is
  - an admin sees what was asked, by whom, of which model
- Running it as a service for many organisations:
  - plans with limits (companies, members, documents and AI requests a month), features
    that a plan switches on, and trials; an organisation whose trial has ended can read
    and export its books but not change them
  - a platform area for the people who run the service: every organisation's plan and
    usage (never its books), suspending, and plans. Platform admins are named only from
    the server's command line
  - an installation for one business starts on a plan with no limits and needs none of this
- Operations: backup, restore and restore-check scripts; liveness and readiness checks; a
  request log and Prometheus-style metrics that hold no typed data; a content security
  policy and other security headers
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
- English and Arabic, with right-to-left layout. The menu, sign-in and the dashboard are
  translated so far; other screens are shown in English until they are.
- The API is versioned: every route is under `/api/v1`
- Docker Compose stack: MySQL, Redis, migrations, API, Celery worker, nginx web
- CI: lint, type checks, tests on MySQL, migration check, Docker builds, browser tests
  against the whole stack, secret scan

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
| `backend/app/tax` | Tax calculation, country presets, tax report, electronic invoices |
| `backend/alembic` | Database migrations |
| `frontend/src` | React app: `api`, `components`, `features`, `i18n`, `routes`, `utils` |
| `frontend/e2e` | Browser tests (Playwright) |
| `scripts` | Backup, restore and restore-check |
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

Companies inside an organisation are kept apart the same way: every table that holds books
carries a `company_id`, and queries are filtered to the company being worked in. A request
names it with the `X-Company-Id` header; without one, the member's first company is used.

## Running it for others

Plans are data, and nothing is charged from here: whoever runs the service decides who is
on which plan. To open the platform area for someone who already has an account:

```
docker compose exec api python -m app.platform.cli grant someone@example.com
```

They then see **Platform** in the menu: organisations with their plan and usage, and the
plans. There is no payment provider yet, so moving an organisation to a paid plan is done
there by hand.

## Backups

```
scripts/backup.sh                                   # writes backups/ledgernest-<time>.sql.gz
scripts/verify-backup.sh backups/<file> --compare   # restores it into a scratch database
scripts/restore.sh backups/<file> --replace-all-data
```

`verify-backup.sh` only reads the live database. `restore.sh` replaces it, after taking a
backup of what is there. Copy backups off the machine, and keep `SECRET_KEY` from `.env`
somewhere safe as well: the backup does not hold it, and without it two-factor secrets and
stored API keys cannot be read.

## Monitoring

- `/api/health` answers while the process is up; `/api/health/ready` also checks the
  database and Redis.
- Every request gets an `X-Request-ID` and one JSON line in the API log with its method,
  route, status and time. Nothing that was typed is logged.
- With `METRICS_TOKEN` set, `/api/metrics` gives request counts and timings in the format
  Prometheus reads, to a caller that sends the token as a bearer token.

See [SECURITY.md](SECURITY.md) for what to set up when running it for real.

## AI features

AI is off by default. To use it, an admin connects a provider under Settings, AI, with the
company's own API key, and allows AI for the company. The server can also provide one for
every company: set `AI_PROVIDER` in `.env` (see `.env.example`).

What the features read is sent to that provider: the bills and receipts that are uploaded,
line descriptions, bank statement lines, and the names of accounts, tax rates and vendors.
Uploaded files are not kept by LedgerNest. Nothing the AI returns is saved by itself: it
is shown as a proposal, checked against the company's own records, and a person saves it
through the usual forms.

The provider code has tests for the request each provider is sent, but it has not been
run against the live services in this repository's CI, which has no keys. Use "Test the
connection" after connecting one.

## Browser tests

The tests in `frontend/e2e` drive a real browser against a running stack with
`DEMO_MODE=true` and `AI_PROVIDER=fake`:

```
docker compose up -d --build
cd frontend
npx playwright install chromium
npm run e2e
```

`E2E_BASE_URL` points them at another address, and `E2E_CHANNEL=chrome` uses an installed
Chrome instead of the downloaded browser. Each run signs up a few test organisations, and
sign-ups are limited to ten an hour for one address, so a third run in an hour is refused.

## Roadmap

Done:

1. Foundation: sign-in, organisations, roles, audit log, invitations, password reset
2. General ledger: journals, posting and reversal, periods, financial statements, year-end
   closing, entries in a foreign currency
3. Sales and receivables: customers, invoices, credit notes, payments, statements
4. Purchases and payables: vendors, purchase orders, bills, vendor credits, payments
5. Banking: statement import, matching, reconciliation
6. Reports: cash flow, comparisons, exports, dashboard
7. Companies, branches and departments, roles of your own, posting limits, two-factor
   sign-in, document numbers, opening balances, Arabic with right-to-left layout
8. Tax for any country: kinds of rate, groups, tax-inclusive prices, reverse charge,
   country presets, tax report, electronic invoices

9. Everyday transactions: products and services, quotations, expenses
10. First AI features: reading bills and receipts, account and bank match suggestions,
    duplicate warnings, with a choice of provider
11. Running it as a service: plans, limits and trials, a platform admin area, backups
    with a restore check, monitoring, security hardening
12. Inventory: warehouses, stock from bills and invoices, average and first in, first
    out costing, adjustments and transfers
13. Fixed assets and depreciation; documents in foreign currencies with exchange gains,
    losses and revaluation
14. Budgets, loans, projects with time, and payroll runs from an HR system
15. Approval workflows, automation rules, customer and vendor portals, online payment

Not built yet:

- Bank accounts held in a foreign currency, a table of daily exchange rates, quotations
  and purchase orders in a foreign currency, and statements for a customer invoiced in
  several currencies
- Refunds of customer and vendor credit
- Vendor statements, and sending purchase orders by email
- Goods received against a purchase order, and part-billing an order
- Bank feeds, and matching one statement line to several entries
- Budgets, recurring documents; depreciation by units of use; revaluing or impairing an
  asset; part disposals
- Batches, serial numbers and expiry dates; landed costs; assemblies made from parts;
  stock reserved by an order; selling more than is in stock
- Sending quotations by email, and attaching receipts to expenses
- Tax returns in each country's own layout, and filing them; sending electronic invoices
  through a network such as Peppol; national rules on top of EN 16931
- Withholding tax, and tax worked out on cash received rather than on invoices
- Working pay out (tax, leave, payslips): that belongs to the HR system, which sends its
  runs to `POST /api/v1/payroll/runs`; consolidation across companies
- Budgets by branch or department, loans with irregular repayments, and project tags on
  single lines rather than whole documents
- Taking payment for plans, and a way for an organisation to change its own plan
- Approval in several steps, and emails to approvers; refunds and part payments through
  the payment provider; vendors uploading invoices in their portal; automation rules
  beyond reminders and recurring invoices
- Arabic for every screen and for PDFs
- Opening balances for each customer and vendor

## Licence

[MIT](LICENSE)
