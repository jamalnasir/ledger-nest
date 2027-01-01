# LedgerNest

Open-source, multi-tenant double-entry accounting system, built with FastAPI, MySQL and React,
and run with Docker Compose.

> **Status: early development.** The foundation is in place; the accounting modules are not
> built yet. Do not use it for real books.

## What is here today

- FastAPI service with health checks, settings, and Alembic migrations
- Tenant isolation at the ORM and database level, with tests
- Platform tables: organisations (tenants), users, memberships with roles
- Chart of accounts table, as the first tenant-scoped table
- React app shell with navigation and an API status check
- Docker Compose stack: MySQL, Redis, migrations, API, Celery worker, nginx web
- CI: lint, type checks, tests on MySQL, migration check, Docker builds, secret scan

## Quick start

```sh
cp .env.example .env   # then replace every CHANGE_ME value
docker compose up --build
```

Open <http://localhost:8080>. The API documentation is at <http://localhost:8080/api/docs>.

For development with hot reload, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Layout

| Path | Contents |
|---|---|
| `backend/app/core` | Settings, database session, shared column types, health checks |
| `backend/app/tenancy` | Tenants, memberships, tenant context and isolation |
| `backend/app/auth` | Users and password hashing |
| `backend/app/ledger` | General ledger (chart of accounts so far) |
| `backend/app/{sales,purchases,banking,reports}` | Placeholders for later modules |
| `backend/alembic` | Database migrations |
| `frontend/src` | React app: `api`, `components`, `features`, `routes`, `utils` |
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

1. Foundation: sign-in, organisations, roles, audit log
2. General ledger: journals, posting and reversal, periods, trial balance
3. Sales and receivables
4. Purchases and payables
5. Banking and reconciliation
6. Financial reports

## Licence

[MIT](LICENSE)
