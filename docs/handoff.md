# Swimresults — Architecture & Handoff

## Purpose

Swimresults is one Flask website serving multiple swim clubs from a single deployment. Coaches manage team results, rosters, planned meets, entries, relays, standards comparisons, and Family Access links. Club data is isolated in tenant-prefixed SQLite tables.

## Runtime composition

```text
app/factory.py          Flask creation, configuration, and route composition
app/server.py           Waitress CLI, systemd notification, watchdog
app/migrate.py          Explicit offline schema initialization/upgrades
app/tenants.py          Tenant value objects and registry

infra/database.py       Current-schema SQLite connections
infra/schema.py         Supported schema initialization and migration policy
infra/migrations.py     SQL migration runner
infra/club_namespace.py Tenant tables plus request-local views/triggers
infra/club_routing.py   Canonical /club/<slug> request dispatch
infra/request_db.py     Connection-per-request lifecycle
infra/health.py         Read-only health route

auth/                   Authentication, accounts, scopes, Family Access
swimmers/               Roster, swimmer results, roster-file parsing
hy3/                    HY3 parsing, persistence, and shared result-upload routes
imports/                Identity resolution and import-run records
meet_manager/           Pure-Python read-only Meet Manager Jet/MDB parsing
meets/                   Planned meets, programs, and entries
spreadsheet/             Group Times payloads and editing
relays/                  Relay candidate selection and solver
analysis/                Swimmer progression analysis
standards/               Standards database generation/loading/routes
adminpanel/              Owner club management and diagnostics
auditlog/                Structured audit events
shared/                  Cross-domain rules and web security
```

`create_app(db_path, standards_db_path)` is the only application factory signature. The results path is the sole writable database path. Startup never mutates schema: `connect_results_db()` requires the current migration head and tells the operator to run `swimresults-migrate` when it is stale.

## Request and tenant flow

Canonical club traffic enters as `/club/<slug>/...`. `TenantRouteMiddleware` validates the slug, records it in the WSGI environment, and dispatches to the registered tenant route. Bare tenant URLs are rejected. Global routes such as `/`, `/admin/...`, `/health`, static assets, and share-token entry remain unscoped.

Each request opens one SQLite connection through `get_results_db()`. `infra/club_namespace.py` creates temporary views and write triggers named `swimmers`, `results`, `share_links`, `hy3_members`, and so on; those map directly to `club_<namespace>__*`. Domain repositories therefore use stable table names without carrying a club identifier through every query. The connection is closed during app-context teardown.

There is no legacy-table bootstrap, prefix rewriting fallback, separate HY3 connector, or runtime schema repair.

## Domain layering

- `repository.py` contains SQL and returns rows/domain records.
- `service.py` contains validation, calculation, and workflow logic.
- `web.py` registers Flask handlers and translates HTTP input/output.
- `app/factory.py` registers each domain without injecting long function lists.

New shared logic belongs in `shared/`; do not duplicate time, course, age-group, or security rules in a domain.

## Database lifecycle

Fresh databases and version-17 through version-19 production databases are supported. `swimresults-migrate` initializes global control tables, verifies that obsolete bare tenant tables contain no data, removes those empty tables, materializes tenant rosters, and upgrades them to course-season membership. Migration 020 preserves configured rosters and backfills historical Short/Long Course rosters from results and planned-meet entries. Arbitrary older intermediate schemas are intentionally unsupported.

Future schema changes require a numbered SQL migration, updates to `infra/schema.py`, and tenant table definitions/column lists in `infra/club_namespace.py`. Migrations run while the website is stopped.

## Frontend

Alpine.js 3.14.8 is loaded from the CDN. Each interactive page owns one `Alpine.data()` component registered during `alpine:init`. JavaScript is in `static/*.js`; inline script and `onclick` attributes are prohibited by CSP. CSS is vanilla and lives primarily in `static/app.css` and `static/sheet.css`.

`.app-main` does not scroll. A page that needs scrolling must provide its own flex child with `min-height: 0` and an overflow rule. SVG assembled from Alpine loops should be emitted as SVG text and injected with `x-html`, because HTML template cloning does not preserve the SVG namespace.

## Authentication

`auth/web.py:before_request` is the authorization chokepoint. Coaches are club-scoped. Admins manage one club; owners can use the global admin console. Family Access sessions are read-only and constrained by stored scope. Every state-changing route validates CSRF.

New public or parent-accessible endpoints must be added to the explicit endpoint sets in `auth/web.py`. Account repository operations must filter by `club_slug` when they operate in club context.

## Important invariants

- Do not widen the relay solver beyond the top four candidates per stroke.
- Do not change standards classification rules without an explicit request.
- HY3 D1 records provide swimmer context for following E2 result rows.
- Persist only canonical course codes `Y`, `S`, and `L`.
- Do not add a frontend build tool or inline JavaScript.
- Never write tenant-owned data to global bare tables.
- Keep `AGENTS.md`, `CLAUDE.md`, and `Gemini.md` identical.

## Development

```bash
uv sync --extra dev
uv run swimresults-migrate
uv run serve-swimresults-web --host 127.0.0.1 --port 5000
uv run pytest tests/ -q
```

The integration suite uses the real Flask application and SQLite. Browser workflows use Playwright. Test-only seed models and helpers live in `tests/_test_data.py`; production code does not expose compatibility fixtures.

## Operations

The systemd user service is `swimresults-web.service` and invokes `.venv/bin/serve-swimresults-web`. Caddy proxies to `127.0.0.1:5000`. The deploy helper stages the current workspace, excludes runtime state, retries interrupted transfers, prevents concurrent deploys, takes a SQLite backup with the backup API, runs migration offline, verifies the schema and protected tenant/global row counts while permitting roster backfills to grow, promotes the release, and verifies health/routing/authenticated rendering. Full steps and rollback behavior are in [`hosting.md`](hosting.md).
