# Contributing to LedgerNest

Thank you for helping. Please open an issue before starting a large change.

## Set up

You need Docker, Python 3.13 with [uv](https://docs.astral.sh/uv/), and Node.js 22.

```sh
cp .env.example .env   # then replace every CHANGE_ME value
docker compose -f compose.yaml -f compose.dev.yaml up --build
cd frontend && npm install && npm run dev
```

## Checks to run before a pull request

Backend, in `backend/`:

```sh
uv run ruff format .
uv run ruff check .
uv run mypy app tests
uv run pytest
```

Frontend, in `frontend/`:

```sh
npm run lint
npm test
npm run build
```

Tests use in-memory SQLite by default. Set `TEST_DATABASE_URL` to run them on MySQL, as CI does.

## Rules that are not negotiable

- **Tenant isolation.** Every table that holds an organisation's data uses the `TenantScoped`
  mixin and `tenant_table_args()`. References between such tables are composite foreign keys
  on `(tenant_id, id)`. New endpoints need a test that a second tenant cannot see the data.
- **Every change is audited.** Call `record_audit()` in the same transaction as the change.
  Audit entries are never updated or deleted.
- **Endpoints state the role they need.** Use `TenantAccessDep` or `require_role()`; never
  read an organisation's data without one of them.
- **Money is never a float.** Use the `Money` column type (`DECIMAL(19, 4)`) and `Decimal` in
  Python. The API sends amounts as strings.
- **Posted entries are immutable.** Corrections are reversing entries, never edits or deletes.
- **Schema changes come with an Alembic migration.** `alembic check` must pass.
- **No secrets in git.** Only `.env.example` is committed. Install the hooks with
  `pre-commit install`.
