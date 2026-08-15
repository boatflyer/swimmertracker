# swimresults

Flask website for multi-tenant swim clubs. Coaches upload Hy-Tek `.hy3` files or Meet Manager backups/databases, manage rosters and meets, and use Results, Group Times, Relays, and Analysis. Parents receive scoped read-only access through Family Access links.

The site has no frontend build step. Interactive pages use Alpine.js 3.14.8 from the CDN and vanilla CSS/JavaScript under `static/`.

## Setup and commands

```bash
uv sync --extra dev
uv run swimresults-migrate
uv run serve-swimresults-web --host 127.0.0.1 --port 5000
```

The schema migration is an explicit offline operation. Application startup validates the schema and fails with a command to run when the database is not current.

Other commands:

```bash
uv run pytest tests/ -q
uv run pytest tests/ -q -k "not real_hy3"
uv run export-standards
uv run python -m app.config --generate-hash
```

`export-standards` downloads the configured USA Swimming and Illinois standards PDFs and rebuilds `standards/standards.sqlite`.

## Runtime data

- `results/swimresults.sqlite` is the single writable application database.
- `standards/standards.sqlite` is the read-mostly standards database.
- `results/hy3_uploads/<club>/` contains retained HY3 and Meet Manager result files.
- `mylogin.txt` contains bootstrap-owner credentials and may contain the production Flask secret key. It is gitignored and must remain private.

Club-owned tables use the `club_<namespace>__<table>` naming convention. Global tables are `coach_accounts`, `coach_email_verifications`, `coach_password_resets`, `clubs`, `audit_logs`, and `schema_version`. Request connections install temporary tenant views so repository SQL remains domain-oriented while every operation is scoped to the selected club.

The canonical public routes are:

- `/` for club selection
- `/club/<slug>/...` for club pages and APIs
- `/admin/...` for the owner/admin console
- `/share/access/<token>` and the resulting scoped club pages for Family Access
- `/health` for the read-only health probe

Unscoped tenant routes are not supported.

## HY3 imports

HY3 parsing and shared result persistence live in `hy3/`; the read-only Meet Manager Jet adapter lives in `meet_manager/`. Both parsers normalize courses to canonical `Y`, `S`, or `L` values before persistence and retain each individual event's low/high age eligibility for Group Times. The HY3 parser retains D1 swimmer context while reading following E2 result rows; swimmer identity bytes must not be inferred from E2 place/seed fields.

Uploads may contain individual `.hy3` files, HY3 zip archives, Meet Manager backup ZIPs, or direct `.mdb` databases. The import workflow previews teams and meet metadata, resolves swimmer identities, records import history, and links imported results to planned meets when requested.

## Authentication and security

Coach accounts are database-backed and belong to one club. Roles are `coach`, `admin`, and `owner`. New verified accounts remain read-only until approved. The bootstrap owner comes from `mylogin.txt` or the equivalent environment variables.

`mylogin.txt` format:

```text
me@example.com:scrypt:32768:8:1$....$....
# optional second bootstrap owner

<flask-secret-key-on-line-4>
```

Production requires a strong `SWIMRESULTS_SECRET_KEY` or line 4 of `mylogin.txt`. State-changing requests require CSRF validation. CSP blocks inline scripts and handlers. Share tokens are bearer credentials; only their hashes are used for lookup, while plaintext is retained solely so an authorized coach can copy a newly created link.

Transactional email uses `RESEND_API_KEY` and `SWIMRESULTS_FROM_EMAIL`.

## Configuration

Common settings:

| Variable | Purpose |
|---|---|
| `SWIMRESULTS_SECRET_KEY` | Flask signing secret |
| `SWIMRESULTS_DEFAULT_TENANT` | Default club slug, normally `fmc` |
| `SWIMRESULTS_CLUBS` | Optional configured club definitions |
| `SWIMRESULTS_COACH_EMAIL_DOMAINS` | Club/domain mapping for signup |
| `SWIMRESULTS_HY3_UPLOAD_DIR` | Upload root override |
| `SWIMRESULTS_TRUST_PROXY_HEADERS` | Trust the loopback Caddy proxy |
| `SWIMRESULTS_THREADS` | Waitress thread count |
| `RESEND_API_KEY` | Resend API credential |
| `SWIMRESULTS_FROM_EMAIL` | Transactional sender address |

Server path overrides are command arguments:

```bash
uv run serve-swimresults-web \
  --db results/swimresults.sqlite \
  --standards-db standards/standards.sqlite \
  --host 127.0.0.1 \
  --port 5000
```

## Architecture

`app/factory.py:create_app()` composes the website. `app/server.py` owns the Waitress/systemd runtime and `app/migrate.py` owns schema changes. Each feature area follows repository/service/web layering:

- `auth/`, `swimmers/`, `spreadsheet/`, `relays/`, `standards/`, `hy3/`, `analysis/`, `groups/`
- `infra/` for database, schema, tenant namespace, health, and request lifecycle
- `shared/` for common security, time, course, and championship-age rules

See [`handoff.md`](handoff.md), [`db_schema.md`](db_schema.md), [`security.md`](security.md), and [`framework.md`](framework.md).

## Deployment

The repository deployment helper stages the current workspace with retrying rsync and SSH preflight checks, validates the locked environment, prevents overlapping deploys, stops the service, backs up code/unit/database, migrates offline, verifies the schema and protected row counts while allowing roster backfills to grow, promotes the release, updates the systemd unit, and runs local/public smoke tests:

```bash
scripts/rsync_deploy-host.sh --deploy
```

Local databases, uploads, secrets, virtual environments, caches, tests, and local-only configuration are excluded. On migration or startup failure, the script restores the previous code, systemd unit, and SQLite backup before restarting the prior release. See [`hosting.md`](hosting.md).
