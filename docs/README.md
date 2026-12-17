# swimresults

Swimresults is a Flask multi-tenant application for swim clubs. Coaches maintain course-season rosters and planned meets, import Hy-Tek HY3 or Meet Manager results, review individual and group time histories, export sheets, and create scoped read-only links for families.

The backend is Python 3.12, Flask 3.1, Waitress, and SQLite. The frontend is server-rendered Jinja plus Alpine.js 3.14.8 and vanilla JavaScript/CSS. There is no Node dependency or frontend compilation. The optional public demo is exported offline with existing development dependencies.

## Local setup

Backend code lives in 11 API-oriented groups under `src/swimresults/`, with imports such as `from swimresults.runtime.factory import create_app`. See [source ownership](source-layout.md) for the group map and dependency rules. Console command names are unchanged. Run `uv sync --extra dev` after updating an existing checkout to refresh the installed package and entry points.

```text
src/swimresults/   Backend domains, shared rules, infrastructure, and runtime
templates/        Jinja pages
static/           JavaScript, CSS, and images
migrations/       Offline SQL migrations
resources/        Reference inputs and standards.sqlite
tests/            Integration, unit, and browser tests
scripts/          Development and deployment commands
docs/             Active documentation and handoffs
results/          Existing writable database and private uploads
```

```bash
uv sync --extra dev
uv run swimresults-migrate
SWIMRESULTS_LOCAL_DEV=1 uv run serve-swimresults-web --host 127.0.0.1 --port 5000
```

Open `http://127.0.0.1:5000/`. Signed-out visitors see the SwimmerTracker homepage with Sign in and Sign up; valid sessions resume their existing workspace; global `/login` finds club accounts by email and `/signup` selects a registration club; club workspaces live under `/club/<slug>/...`.

Existing-club startup never upgrades schema; initial bootstrap and explicit new-club provisioning create the current tenant shape. Normal requests create only temporary aliases. If the database is behind the highest migration in `migrations/results/`, startup fails and tells the operator to run `swimresults-migrate` offline.

## Commands

```bash
# Install/update dependencies and console entry points
uv sync --extra dev

# Upgrade the default application database
uv run swimresults-migrate

# Upgrade another database
uv run swimresults-migrate --db /path/to/swimresults.sqlite

# Development server
SWIMRESULTS_LOCAL_DEV=1 uv run serve-swimresults-web --host 127.0.0.1 --port 5000

# Production-style local server (requires a real secret and secure-cookie context)
uv run serve-swimresults-web --host 127.0.0.1 --port 5000 --threads 8

# Tests
uv run pytest tests/ -q
uv run pytest tests/test_webapp.py -q
uv run pytest tests/ -q -k "not real_hy3 and not browser_workflows"

# Browser runtime, needed only when Playwright Chromium is not installed
uv run playwright install chromium

# Rebuild resources/standards.sqlite from configured PDFs
uv run export-standards

# Generate a Werkzeug scrypt password hash
uv run python -m swimresults.runtime.config --generate-hash
```

Do not pass `--timeout` to pytest; no timeout plugin/configuration is present. The repository covers real SQLite, real HY3/MDB fixtures, route/auth matrices, API contracts, and Playwright browser workflows.

## Optional public demo

`/demo/` serves a fabricated, read-only export on the app's origin, without a session or database reads. Build it separately from the serving process:

```bash
uv sync --extra dev
uv run python scripts/demo/build.py --output results/demo-export
SWIMRESULTS_DEMO_DIR="$PWD/results/demo-export/demo" SWIMRESULTS_LOCAL_DEV=1 uv run serve-swimresults-web --host 127.0.0.1 --port 5000
```

The output directory must be empty. `SWIMRESULTS_DEMO_DIR` points to the generated **demo subdirectory**, containing `index.html` and `assets/`. It is optional: an unset path or missing index hides Try the demo and the homepage tour, and `/demo/` returns 404. Sign in and Sign up remain available. The standards reference is the only database tracked in Git. Runtime and demo data belong outside Git. The `results/` directory is ignored. See [demo tooling](../scripts/demo/README.md) and [production publication](hosting.md#public-demo-artifact).

## Dependency security

Dependabot monitors the GitHub repository for known vulnerabilities. Enable the dependency graph, Dependabot alerts, and Dependabot security updates in the repository's security settings. `.github/dependabot.yml` configures uv dependencies and GitHub Actions with routine version-update PRs disabled (`open-pull-requests-limit: 0`); security-update PRs remain enabled. GitHub reads this configuration from the default branch.

CI runs on pull requests and manual dispatch. It uses Ubuntu 24.04, supported by the locked Playwright version; changing the runner requires checking that version's browser support. It installs Python 3.12 dependencies from `uv.lock` using `uv sync --locked --extra dev`, installs Playwright Chromium, and runs the test suite once with the existing 70% coverage gate. Review security PRs and their checks before merging, then deploy through the normal process. Create a GitHub Issue when remediation needs investigation or application changes. Updates are not automatically merged or deployed.

Dependabot covers supported dependency manifests and workflow actions; the vendored Alpine.js file and server-installed software require separate update tracking.

## Runtime files

The tracked test suite uses fabricated roster and HY3 files. To run the optional integration checks with the original authorized Meet Manager fixture, set `SWIMRESULTS_TEST_MDB_BACKUP` to its local ZIP path. Keep that backup outside Git. The historical archived-roster repair still accepts its original workbook locally when recovering an older database.

| Path | Purpose | Source-controlled? |
| --- | --- | --- |
| `results/swimresults.sqlite` | Writable application and control database | Runtime data; deployments exclude it |
| `resources/standards.sqlite` | Read-mostly national/Illinois standards | Yes |
| `results/hy3_uploads/<namespace>/` | Private retained HY3/MDB source files | No |
| `mylogin.txt` | Bootstrap owner hash(es), optional secret on line 4 | No |
| `.env` or `SWIMRESULTS_ENV_FILE` | Local environment overrides | No |
| `~/.config/swimresults.env` | Production systemd environment | No |

Uploaded files are stored under the stable club namespace, not the editable public slug. Application data uses canonical facts and club-owned relationships in one SQLite file; temporary views enforce the current club scope.

## Supported workflows

- Create or copy Short Course and Long Course seasonal rosters from CSV/XLSX; edit swimmer identity; preserve historical membership.
- Create planned meets, select entries from the full course-specific event catalog, and export meet-entry CSV/XLSX.
- Upload direct `.hy3` or `.mdb` files, HY3 ZIPs, or Meet Manager backup ZIPs containing one MDB.
- Preview team and swimmer identity matches, remember match/ignore decisions, import legal individual results, and link them to a planned meet.
- Browse Individual Times, swimmer analysis, Group Times, time standards, current/previous bests, and experimental relay lineups.
- Export a selected Group Times view to formatted XLSX or a ZIP of CSV sheets.
- Create expiring/revocable Family Access links for Individual Times, all Group Times, or one season/gender/age-group sheet.
- Manage clubs and coach permissions; inspect owner-only diagnostics and audit history.

Meet Manager support is intentionally read-only and bounded. It imports individual entry/result data from compatible MM6–MM8 Access schemas. Relay, split, contact, and unrelated administrative data are not imported.

## Configuration

The app loads a simple dotenv file before creating Flask configuration. Existing process environment values win.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SWIMRESULTS_ENV_FILE` | `.env` | Dotenv path |
| `SWIMRESULTS_LOCAL_DEV` | `0` | Allows the local fallback secret and insecure cookies; development only |
| `SWIMRESULTS_SECRET_KEY` | none | Flask session secret; production-required unless line 4 of `mylogin.txt` supplies it |
| `SWIMRESULTS_INSECURE_COOKIES` | `0` | Disables `Secure` session cookies; local development only |
| `SWIMRESULTS_DEFAULT_TENANT` | `fmc` | Bootstrap default public slug |
| `SWIMRESULTS_DEFAULT_TENANT_LABEL` | `FMC Swim` | Bootstrap display name |
| `SWIMRESULTS_CLUBS` | built-in FMC + RISE | Bootstrap comma list such as `fmc:FMC Swim,rise:Rise Aquatic Club` |
| `SWIMRESULTS_COACH_EMAIL_DOMAINS` | persisted/bootstrap club values | Comma list such as `fmcaquatic.com:fmc` |
| `SWIMRESULTS_ADMIN_LOGIN_FILE` | `mylogin.txt` | Bootstrap owner file |
| `SWIMRESULTS_ADMIN_EMAIL` | none | Optional bootstrap owner email instead of/in addition to the file |
| `SWIMRESULTS_ADMIN_PASSWORD_HASH` | none | Matching bootstrap owner hash |
| `SWIMRESULTS_HY3_UPLOAD_DIR` | sibling `hy3_uploads/` under the DB directory | Retained meet-file root |
| `SWIMRESULTS_MAX_UPLOAD_MB` | `100` | Maximum selected upload payload in MB, capped at 100; Flask/Waitress allow a small multipart-envelope margin |
| `SWIMRESULTS_MAX_HY3_FILES` | `100` | Maximum meet files per upload batch, capped at 100 |
| `SWIMRESULTS_UPLOAD_RATE_MBPS` | `5` | Per-request meet-file upload throttle in MB/s, capped at 5 |
| `SWIMRESULTS_HY3_STORAGE_FILES` | `2000` | Retained files per club |
| `SWIMRESULTS_HY3_STORAGE_MB` | `512` | Retained bytes per club |
| `SWIMRESULTS_THREADS` | `8` | Waitress worker threads |
| `SWIMRESULTS_TRUST_PROXY_HEADERS` | `0` | Trust one loopback reverse proxy for forwarded client IP/protocol |
| `SWIMRESULTS_CLOUDFLARE_HOST` | Empty | Enable direct Cloudflare Tunnel mode on loopback Waitress with this canonical hostname. A `www.` hostname also accepts and redirects the apex. |
| `SWIMRESULTS_AUDIT_RETENTION_DAYS` | `90` | Audit-log retention |
| `RESEND_API_KEY` | none | Resend credential; email becomes a logged no-op when absent |
| `SWIMRESULTS_FROM_EMAIL` | Unset | Verified transactional sender, required for Resend |

`ADMIN_LOGIN` and `ADMIN_PASSWORD_HASH` remain accepted as legacy aliases for the two `SWIMRESULTS_ADMIN_*` credential variables. New configuration should use the prefixed names.

Server path/bind settings are command-line arguments:

```bash
uv run serve-swimresults-web \
  --db results/swimresults.sqlite \
  --standards-db resources/standards.sqlite \
  --host 127.0.0.1 \
  --port 5000 \
  --threads 8
```

## Documentation map

- [`features.md`](features.md) — user-visible capabilities, access levels, workflows, and key implementation files.
- [`feature_test_matrix.md`](feature_test_matrix.md) — outcome-focused acceptance coverage for every catalog feature.
- [`test_timing_summary.md`](test_timing_summary.md) — latest full-suite timing baseline and regeneration commands.
- [`test_timings.csv`](test_timings.csv) — measured duration estimate for every collected top-level test.
- [`architecture.md`](architecture.md) — code ownership, request/data flows, frontend lifecycle, testing.
- [`db_schema.md`](db_schema.md) — control and tenant tables, namespace aliases, migrations, standards DB.
- [`security.md`](security.md) — roles, endpoint policy, CSRF/CSP, tokens, upload limits, known trade-offs.
- [`multi-club.md`](multi-club.md) — slug/namespace identity, routing, isolation, club lifecycle.
- [`design.md`](design.md) — current product language, navigation, interaction and responsive rules.
- [`hosting.md`](hosting.md) — systemd/Caddy deployment and rollback.
- [`email.md`](email.md) — Resend verification/reset behavior.
- [GitHub Issues](https://github.com/boatflyer/fmc-swim-tracker/issues) — active user-reported backlog and completion status; [`bugs.md`](bugs.md) is a pointer.
- [`bug_plan.md`](bug_plan.md) — historical repair plans and pinpoint regression criteria.

## Deployment

The deployment host can use a user-level systemd service bound to `127.0.0.1:5000` behind Cloudflare Tunnel. The deployment helper stages the current workspace, syncs locked dependencies, snapshots code/unit/database, stops the service, migrates offline, verifies protected table counts and schema head, promotes the release, and runs health/auth routing smoke checks. Failures after the snapshot trigger rollback.

```bash
REMOTE_HOST=deploy-host.example.invalid PUBLIC_HEALTH_URL=https://www.example.invalid/health scripts/deploy.sh --deploy
```

See [`hosting.md`](hosting.md) before changing the unit, migration policy, database validation, or deploy exclusions.

Implementation roadmap: [cleanup-roadmap.md](cleanup-roadmap.md). Registered browser query contract: [query-api.md](query-api.md). The current [API V1 boundary](api-v1.md) requires schema 1.11.1 (`+034` ledger); the web server owns import processing; production promotion remains separate. The [illustrated reform report](structural-reform.html) documents the `1.7.0+029` shared-fact cutover.
