<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo.svg" alt="LedgerNest" width="320">
  </picture>
</p>

<p align="center">
  <a href="https://github.com/jamalnasir/ledger-nest/actions/workflows/ci.yml"><img src="https://github.com/jamalnasir/ledger-nest/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/licence-MIT-blue.svg" alt="MIT licence"></a>
  <img src="https://img.shields.io/badge/python-3.13-3776AB.svg" alt="Python 3.13">
  <img src="https://img.shields.io/badge/react-19-61DAFB.svg" alt="React 19">
</p>

# LedgerNest

Open-source double-entry accounting for small and growing businesses, in any country.
One installation serves many organisations, each with its own companies, books and
people. Invoices, bills, banking, stock, tax and reports all post to one general ledger,
and it runs on your own server with Docker Compose.

## Live Demo

There is no public demo server. You can have your own demo running in a few minutes: it
comes with sample books and one-click logins for an owner, an admin, an accountant, a
clerk and a viewer.

```sh
cp .env.example .env      # replace every CHANGE_ME value, and set DEMO_MODE=true
docker compose up --build
```

Then open <http://localhost:8080> and pick a demo login on the sign-in page. The demo
password is public, so keep demo mode off on any installation that holds real data.

## Screenshots

| Dashboard | Invoice |
|---|---|
| ![Dashboard with cash, receivables, payables and profit](docs/screenshots/dashboard.png) | ![A posted invoice with a credit note applied](docs/screenshots/invoice.png) |

| Profit and loss | Balance sheet |
|---|---|
| ![Profit and loss report](docs/screenshots/profit-and-loss.png) | ![Balance sheet report](docs/screenshots/balance-sheet.png) |

## Key Features

- **General ledger.** Chart of accounts, journal entries, periods that close and lock,
  year-end closing, opening balances, branches and departments.
- **Sales and purchases.** Quotations, invoices, credit notes, purchase orders, bills,
  expenses, payments, statements, and aged receivables and payables.
- **Banking.** Statement import, matching and reconciliation.
- **Tax for any country.** Rate kinds, tax groups, tax-inclusive prices, reverse charge,
  country presets, a tax report, and UBL 2.1 electronic invoices.
- **Inventory and fixed assets.** Warehouses, average or first-in-first-out costing,
  adjustments and transfers; an asset register with depreciation runs and disposals.
- **Foreign currency.** Documents and payments in any currency, exchange gains and
  losses on settlement, and period-end revaluation.
- **Planning and payroll.** Budgets against actual figures, loan schedules, projects with
  time and profit, and payroll runs received from an HR system.
- **Control.** Built-in and custom roles, posting limits, a second person on postings,
  approval rules by amount, two-factor sign-in, and an append-only audit log.
- **Automation and self-service.** Overdue reminders, recurring invoices, and portals
  where customers pay invoices online and vendors see their bills.
- **Reports.** Trial balance, profit and loss, balance sheet, cash flow, a dashboard,
  consolidation across companies, a cash forecast, entries worth a second look, and CSV
  export.
- **Optional AI.** Reads bills and receipts, suggests accounts and bank matches, and
  answers questions about the books, through a provider you choose. It is off by default, and nothing it proposes is saved
  without a person.
- **Multi-tenant and bilingual.** Many organisations in one database, kept apart at three
  levels; English and Arabic, with right-to-left layout.

The full list is in [docs/features.md](docs/features.md).

## Technology Stack

| Layer | What is used |
|---|---|
| API | Python 3.13, FastAPI, SQLAlchemy 2, Pydantic 2, Alembic |
| Background jobs | Celery with Redis |
| Database | MySQL 8.4 |
| Web app | React 19, TypeScript, Vite, Mantine, TanStack Query |
| Delivery | Docker Compose, with nginx serving the web app and proxying the API |
| Quality | Ruff, mypy, pytest, oxlint, Vitest, Playwright, GitHub Actions |

## Getting Started

You need [Docker](https://docs.docker.com/get-docker/) with Docker Compose, and nothing
else: the database, cache, API, worker and web app all run in containers.

1. Clone the repository.
2. Copy `.env.example` to `.env` and replace every `CHANGE_ME` value.
3. Run `docker compose up --build`.
4. Open <http://localhost:8080> and create an account. The first account of an
   organisation is its owner.

## Installation

```sh
git clone https://github.com/jamalnasir/ledger-nest.git
cd ledger-nest
cp .env.example .env
```

Edit `.env` and set the three values marked `CHANGE_ME`. Each should be long and random;
this prints one:

```sh
openssl rand -hex 32
```

Then build and start everything:

```sh
docker compose up --build -d
```

The database is created and migrated on the first start. The web app is at
<http://localhost:8080>, and the API documentation at <http://localhost:8080/api/docs>.

To update later, pull the new code and run the same command again. Migrations run when
the API starts.

## Configuration

Everything is set in `.env`. The file `.env.example` explains each value; these are the
ones most installations change.

| Setting | What it does | Default |
|---|---|---|
| `MYSQL_PASSWORD`, `MYSQL_ROOT_PASSWORD` | Database passwords. Required. | none |
| `SECRET_KEY` | Signs sessions and encrypts stored secrets. Required; keep a copy somewhere safe. | none |
| `APP_URL` | The address people open. Used in emails and portal links. | `http://localhost:8080` |
| `WEB_PORT` | The port the web app is published on. | `8080` |
| `COOKIE_SECURE` | Keep `true` behind HTTPS. Set `false` only to try it over plain HTTP. | `true` |
| `DEMO_MODE` | Adds a demo organisation and one-click logins. Keep `false` with real data. | `false` |
| `MAIL_BACKEND`, `SMTP_*` | `log` writes emails to the API log; `smtp` sends them. | `log` |
| `AI_PROVIDER` | A server-wide AI provider. Companies can also connect their own. | `none` |
| `PAYMENT_TEST_PROVIDER` | Offers a payment provider that takes no money, for trying portals. | `false` |
| `METRICS_TOKEN` | Opens `/api/metrics` to a caller that sends this token. | off |

Before running it for other people, read [SECURITY.md](SECURITY.md).

## Usage Examples

### In the web app

1. **Send an invoice.** Sales, then New invoice. Choose a customer, add lines, and post.
   Download the PDF or email it from the invoice page.
2. **Record a payment.** Open the invoice and choose Record payment. The invoice is
   marked paid and the bank account goes up.
3. **Reconcile the bank.** Banking, then import a statement file and match its lines to
   what is in the books.
4. **Read the results.** Reports shows profit and loss, the balance sheet and cash flow
   for any dates.

### Through the API

Everything the web app does goes through the same API, documented at `/api/docs`.
Sign in to get a token:

```sh
curl -s http://localhost:8080/api/v1/auth/login \
  -H 'Content-Type: application/json' \
  -d '{"email": "you@example.com", "password": "your password"}'
```

Use the token, and say which organisation you are working in:

```sh
curl -s http://localhost:8080/api/v1/sales/invoices \
  -H "Authorization: Bearer $TOKEN" \
  -H "X-Organisation-Id: 1"
```

Create and post an invoice in one request:

```sh
curl -s http://localhost:8080/api/v1/sales/invoices \
  -H "Authorization: Bearer $TOKEN" \
  -H "X-Organisation-Id: 1" \
  -H 'Content-Type: application/json' \
  -d '{
    "customer_id": 1,
    "invoice_date": "2027-01-15",
    "post": true,
    "lines": [
      {"description": "Consulting", "quantity": "4", "unit_price": "150", "account_id": 14}
    ]
  }'
```

The ids are your own: list customers at `/api/v1/sales/customers` and accounts at
`/api/v1/ledger/accounts`. An organisation with several companies also sends
`X-Company-Id`.

## Architecture

```mermaid
flowchart LR
    Browser["Browser"] --> Web["nginx<br/>web app and proxy"]
    Web --> API["FastAPI<br/>API"]
    API --> DB[("MySQL")]
    API --> Cache[("Redis")]
    Worker["Celery worker<br/>email and daily rules"] --> DB
    Worker --> Cache
```

- **One ledger.** Every document, from an invoice to a depreciation run, posts a balanced
  journal entry. Posted entries are never changed; a mistake is undone by a reversal.
- **Tenants kept apart three ways.** Composite foreign keys in the database, a filter on
  every query, and tests that try to cross the line.
- **Money is exact.** Amounts are decimals with four places, never floats.
- **Modules by area.** The backend has one package for each area (`ledger`, `sales`,
  `purchases`, `inventory` and so on), each with its models, rules and routes.

More in [docs/architecture.md](docs/architecture.md).

## Documentation

| Document | What it covers |
|---|---|
| [docs/features.md](docs/features.md) | Every feature, area by area |
| [docs/architecture.md](docs/architecture.md) | Code layout and how tenants are kept apart |
| [docs/operations.md](docs/operations.md) | Demo mode, email, the platform area, backups, monitoring, browser tests |
| [docs/ai.md](docs/ai.md) | What the AI features do and what they send to a provider |
| [docs/roadmap.md](docs/roadmap.md) | What is built, and what is not |
| [SECURITY.md](SECURITY.md) | Running it safely, and reporting a vulnerability |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Development setup and checks |
| `/api/docs` on a running server | The API, generated from the code |

## Roadmap

Built so far: the ledger, sales, purchases, banking, reports, tax, inventory, fixed
assets, foreign currency, budgets, loans, projects, payroll postings, approvals,
automation, portals, online payment, consolidation, revenue recognition, a cash
forecast, and an assistant that answers questions about the books.

Not built yet, among others:

- Bank feeds, and bank accounts held in a foreign currency
- Tax returns in each country's own layout, and filing them
- Taking out balances between companies in consolidation
- Working pay out: that stays with the HR system
- Arabic for every screen and for PDFs

The full list, including what is not built, is in [docs/roadmap.md](docs/roadmap.md).

## Contributing

Contributions are welcome. Please open an issue before starting a large change, so the
approach can be agreed first. [CONTRIBUTING.md](CONTRIBUTING.md) explains how to set up a
development stack with hot reload and which checks to run before a pull request.

## Licence

[MIT](LICENSE). You may use, change and share it, including commercially.

## Support

- **Questions and bugs:** open an issue at
  <https://github.com/jamalnasir/ledger-nest/issues>.
- **Security problems:** do not open a public issue. Follow
  [SECURITY.md](SECURITY.md) instead.

LedgerNest is provided as it is, with no warranty. It does not replace an accountant:
check the tax rules and reporting requirements of your own country.
