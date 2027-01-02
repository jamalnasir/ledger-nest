# Running LedgerNest

What to know when you run LedgerNest: demo mode, email, the platform area, backups, monitoring and tests. See also [SECURITY.md](../SECURITY.md).

## Demo logins

Set `DEMO_MODE=true` in `.env` and start the stack. This creates a demo organisation with one
account per role, a few posted journal entries, two customers with an invoice each, two
vendors with a bill each, a bank account, and shows one-click demo logins on the sign-in
page. The demo password is
public, so keep demo mode off for any installation that holds real data. Setting it back to
`false` deactivates the demo accounts on the next start.

## Email

By default no email is sent: `MAIL_BACKEND=log` writes each message to the API log instead,
which is enough to try things out (an invitation link is also shown on screen). To send
real email, set `MAIL_BACKEND=smtp` and the `SMTP_*` values in `.env`; see `.env.example`.
Do not leave `MAIL_BACKEND=log` on an installation others use: the log then holds
password-reset links.

For development with hot reload, see [CONTRIBUTING.md](../CONTRIBUTING.md). The development
stack sends email to Mailpit, at <http://localhost:8025>.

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

See [SECURITY.md](../SECURITY.md) for what to set up when running it for real.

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
