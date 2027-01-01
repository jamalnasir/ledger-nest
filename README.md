<p>
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/logo-dark.svg">
    <img src="docs/logo.svg" alt="LedgerNest" width="300">
  </picture>
</p>

Open-source, multi-tenant double-entry accounting system, built with FastAPI, MySQL and React,
and run with Docker Compose.

> **Status: early development.** Sign-in, organisations, roles and the audit log work; the
> accounting modules are not built yet. Do not use it for real books.

## What is here today

- FastAPI service with health checks, settings, and Alembic migrations
- Tenant isolation at the ORM and database level, with tests
- Sign-up and sign-in: Argon2 passwords, short-lived access tokens, and rotating refresh
  tokens in an httpOnly cookie, with theft detection
- Rate limiting on sign-in and sign-up, counted in Redis (per address, and per email)
- Organisations: a user can belong to several and switch between them
- Roles: owner, admin, accountant, clerk, viewer, checked on every request
- Members: add people, change roles, remove; an organisation always keeps an owner
- Audit log: append-only record of who changed what, written in the same transaction
- Optional demo mode with one demo login per role
- Chart of accounts table, as the first tenant-scoped table
- React app: sign-in and sign-up, organisation switcher, members and audit log screens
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
account per role and shows one-click demo logins on the sign-in page. The demo password is
public, so keep demo mode off for any installation that holds real data. Setting it back to
`false` deactivates the demo accounts on the next start.

For development with hot reload, see [CONTRIBUTING.md](CONTRIBUTING.md).

## Layout

| Path | Contents |
|---|---|
| `backend/app/core` | Settings, database session, shared column types, health checks |
| `backend/app/tenancy` | Organisations, members, roles, tenant context and isolation |
| `backend/app/auth` | Users, sign-in, access and refresh tokens |
| `backend/app/audit` | Append-only audit log |
| `backend/app/demo.py` | Demo accounts, controlled by `DEMO_MODE` |
| `backend/app/ledger` | General ledger (chart of accounts so far) |
| `backend/app/{sales,purchases,banking,reports}` | Placeholders for later modules |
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

1. ~~Foundation: sign-in, organisations, roles, audit log~~ (done; email invitations,
   and password reset are still to come)
2. General ledger: journals, posting and reversal, periods, trial balance
3. Sales and receivables
4. Purchases and payables
5. Banking and reconciliation
6. Financial reports

## Licence

[MIT](LICENSE)
