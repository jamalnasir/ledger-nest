# Security policy

LedgerNest holds financial data, so security reports are taken seriously.

## Reporting a vulnerability

Please do not open a public issue. Use GitHub's private vulnerability reporting instead:
open the **Security** tab of this repository and choose **Report a vulnerability**.

Include what you found, how to reproduce it, and the affected version or commit.

## Scope

Reports about tenant isolation are especially welcome: any way for one organisation to
read or change another organisation's data is treated as critical.

## Supported versions

The project is in early development. Only the `main` branch receives fixes.

## Running it safely

What the application does by itself, and what whoever runs it has to add.

Built in:

- Passwords are hashed with Argon2. Sign-in and sign-up are rate-limited.
- Two-factor sign-in is available to every account. Turn it on for every admin, and for
  every platform admin.
- Sessions are short access tokens in memory and a rotating refresh token in an httpOnly,
  SameSite=Strict cookie; a refresh token used twice ends the session everywhere.
- Every organisation's data is filtered at the database and ORM level, and the tests
  check that one organisation cannot read another's.
- Two-factor secrets and AI provider keys are encrypted with a key derived from
  `SECRET_KEY`.
- The web server sends a content security policy that allows scripts only from the site
  itself, and refuses to be framed.
- A platform admin sees each organisation's plan and how much it uses, never its books,
  and can only be named from the server's command line.
- The request log and the metrics hold routes and timings, not what was typed.

For you to do:

- Serve it over HTTPS only, from a proxy in front of the web container, and have that
  proxy send `Strict-Transport-Security`. Keep `COOKIE_SECURE=true`.
- Keep `.env` out of version control and out of backups that others can read. Keep a copy
  of `SECRET_KEY` somewhere safe: without it a restored database cannot decrypt its
  two-factor secrets and stored API keys.
- Keep `DEMO_MODE=false`. Demo mode publishes working logins.
- Do not publish the database or Redis ports.
- Take backups with `scripts/backup.sh`, copy them off the machine, and prove now and
  then that one restores with `scripts/verify-backup.sh`.
- Set `METRICS_TOKEN` only if something reads the metrics, and keep it out of URLs.
- AI features send what they read to the provider that is connected. Leave them off for
  companies that must not share that.

Not done yet: an independent security audit or penetration test, and encryption of the
database at rest, which is left to the disk or the database service.
