# Architecture

This is the implementation map for swimresults. It describes ownership and data flow; exact table columns live in [`db_schema.md`](db_schema.md), and security policy lives in [`security.md`](security.md).

## Runtime composition

`app/factory.py:create_app()` performs the full composition:

1. Load `.env`-style settings through `infra/bootstrap.py`.
2. Configure Flask secrets, cookies, upload limits, DB paths, and the standards DB.
3. Seed bootstrap clubs into the global `clubs` table, then rebuild the runtime tenant registry from persisted rows.
4. Register request timing/IDs, security headers, error pages, request DB teardown, and Flask-Limiter.
5. Register every domain's routes.

`app/server.py` starts Flask's debug server only with `--debug`; otherwise it creates a Waitress server. It supports systemd `Type=notify` readiness and watchdog heartbeats against `/health`.

`app/migrate.py` is the offline schema entry point. Normal application connections call `assert_schema_current()` and refuse stale databases.

## Request path and tenant resolution

```text
request /club/<slug>/...
  → infra.club_routing captures and removes club_slug from Flask values
  → infra.request_db.current_tenant resolves the persisted Tenant
  → auth.web.enforce_authentication refreshes session/account and checks endpoint policy
  → get_results_db opens one SQLite connection for the request
  → infra.club_namespace installs temp base-name views/triggers for that namespace
  → repository SQL reads/writes the selected club_<namespace>__* tables
  → teardown closes the connection
```

The public slug is routing identity. The namespace slug is stable storage identity. Global owner routes under `/admin/...` do not require club context; tenant pages and APIs do.

## Domain ownership

| Package | Responsibility |
| --- | --- |
| `app/` | composition, runtime CLI, tenant registry types |
| `infra/` | SQLite configuration, migrations, tenant aliases/routing, health, request connections, runtime bootstrap |
| `auth/` | coach/owner login, signup, verification/reset, role/scope enforcement, Family Access |
| `clubs/` | persisted club configuration and runtime registry construction |
| `adminpanel/` | owner club CRUD and diagnostics UI/API |
| `auditlog/` | safe structured audit insertion, pruning, filtering, summaries |
| `dashboard/` | home-page season/meet/account snapshot and next-action selection |
| `swimmers/` | roster page/API, durable swimmer identity, Individual Times query/service, roster-file parsing |
| `seasonal_roster/` | course-season roster creation/copy/edit, Archive, membership and eligibility-age rules |
| `meets/` | planned meet CRUD, event programs, entry sheets, imported-result links |
| `imports/` | secure upload classification, preview, identity matching, import-run history, shared import orchestration |
| `hy3/` | HY3 record parser, normalized result persistence, retained HY3 member evidence, upload web flow |
| `meet_manager/` | bounded read-only Jet MDB parser for compatible Meet Manager databases |
| `spreadsheet/` | Group Times queries/building, selected meet-entry editing, export endpoints |
| `exports/` | XLSX/CSV/ZIP renderers and export-specific queries |
| `standards/` | standards PDF import, SQLite loading/cache, classification and cut rows |
| `analysis/` | swimmer event history, PB annotations, standards/cuts, age-up markers |
| `relays/` | candidate queries and free/medley lineup solver |
| `notifications/` | Resend-backed verification and reset messages |
| `shared/` | season, course, championship age, event/time, roster scope, name sorting, CSRF/client IP helpers |

Most domains use `repository.py` for SQL, `service.py` for rules, `web.py` for Flask, and `models.py` for typed payloads. Some parser/renderer-heavy domains have purpose-specific modules such as `hy3/importer.py`, `spreadsheet/builder.py`, or `exports/service.py`.

## Main data flows

### Course-season roster

Roster setup accepts CSV/XLSX or copies an earlier roster. The strict import identity is First Name + Last Name + DOB + Gender + USA Swimming ID. Durable identity is stored in `swimmers` and `swimmer_identity_profiles`; membership and saved eligibility age are stored separately in `team_rosters` and `team_roster_members`.

The current dashboard roster year rolls over August 1. Its default course is Short Course August–December and Long Course January–July according to `course_type_for_date()`; imported meets use their competition date, with Long Course April–August and Short Course otherwise. Historical views must always scope against the selected roster rather than today's roster.

Archive is a system roster. Archiving removes a swimmer from normal active surfaces while retaining the durable profile, identities, meet/result history, and historical seasonal memberships. Restore is owner-only.

### Planned meet and entries

`planned_meets` stores planning metadata independently from imported results. An empty `planned_meet_events` set means the full catalog is available; saved rows define a custom program and order. `planned_meet_entries` stores per-swimmer event selection and seed/notes.

Group Times can switch into meet-entry mode. The server supplies roster-scoped swimmers, planned events, and saved entries; the browser edits a local matrix and sends a CSRF-protected replacement payload. CSV/XLSX export reads the same saved state.

### Results import

```text
upload (.hy3/.mdb/.zip)
  → imports.upload validates names, archive contents, sizes, counts, paths, compression
  → private per-namespace file storage
  → imports.service parses HY3 or MDB into common swimmer/meet/result objects
  → preview identifies club/external mode and proposes identity decisions
  → coach confirms unresolved/unaffiliated decisions and optional planned meet
  → importer writes swimmer aliases/profiles, results, meet participation,
    event-age eligibility, seasonal membership evidence, import run, and planned-meet link
```

HY3 parsing carries the most recent D1 swimmer into subsequent E2 result rows. Do not infer age or identity from E2 offsets used for seed/place. Meet Manager parsing selects only bounded fields from Meet, Team, Athlete, Event, and Entry tables and normalizes them to the HY3-shaped model.

Re-import replacement is source-aware and also removes logically identical cross-format results. `import_runs.source_hash` supports duplicate warnings; identity aliases remember confirmed match/ignore choices per source kind/key.

### Results, standards, and analysis

Individual Times first loads a roster-scoped swimmer summary, then fetches one swimmer's results, available seasons/meets, derived course-specific PB filters, standard classification, and analysis links.

Group Times requires season/course, gender, and one or more age groups. The builder combines selected-roster members, result rows, immediate previous-season bests, imported meet event-age eligibility, standards rows, and planned meet entries. Browser and export code must use the same eligibility rules.

Championship membership and age are date-aware through `shared/championship_calendar.py`; imported age is the fallback when DOB is missing. National standards use B–AAAA tiers. Illinois labels depend on age, event, course, season, and meet level.

Analysis returns event history, cumulative PB milestones, absolute fastest swim, age-up markers, national standards, and Illinois cuts. Charts render SVG strings from JavaScript rather than Alpine-cloned SVG templates.

### Relay solver

Relay queries use the selected seasonal roster and championship age context. Free relays evaluate combinations from the six fastest freestyle candidates. Medley relays take at most four candidates per stroke and evaluate at most `4^4 = 256` assignments with unique swimmers. The first leg uses the flat start; later legs receive the configured relay-start estimate.

## Frontend runtime

`templates/base.html` loads all shared scripts before deferred Alpine. Each interactive root declares an Alpine component registered during `alpine:init`.

Key shared layers:

- `static/lib.js` builds `window.SwimContext`, prefixes club URLs, wraps JSON fetches, formats data, supplies shared dialog/copy/pending-form behavior, and exposes common helpers.
- `static/dynamic_pages.js` intercepts same-origin links/forms, fetches HTML, replaces `.app-shell`, updates meta context/history, supports downloads, and dispatches `swimresults:navigation`.
- `static/team_results.js` keeps Individual Times and Group Times roots cached while switching tabs and URLs.
- `static/nav.js` owns accessible mobile navigation and focus trapping.

Consequences for page code:

- Abort in-flight fetches and remove global listeners/timers/observers in `destroy()`.
- Do not rely on `DOMContentLoaded` alone for page-specific rehydration; also handle Alpine initialization or `swimresults:navigation` as appropriate.
- URL parameters are authoritative for deep links. Cached Team Results components implement `applyNavigationUrl()` so a reused root accepts the new URL state.
- Use monotonically increasing request IDs and `AbortController` where stale responses can overwrite current filters.
- `.app-main` does not scroll. Page roots such as `.content-page`, `.help-page`, `.sheet-root`, and `.results-root` own their overflow.
- CSP blocks inline JavaScript and event attributes. Jinja passes data through meta/data/form/JSON nodes; JS reads and renders it.

## Route groups

- `/` — public club selection or authenticated redirect.
- `/club/<slug>/...` — all tenant pages and APIs, including auth, roster, meets, results, spreadsheet, relays, imports, share links, and help.
- `/admin/...` — global owner console, club CRUD, diagnostics.
- `/health` and `/robots.txt` — public operational endpoints.
- `/logout` — the only dual global/tenant auth route besides `/`'s dual registration.

Use the Flask URL map or `tests/test_routes_auth_matrix.py` as the authoritative endpoint/access inventory; do not create bare `/api/...` aliases.

## Testing strategy

The suite uses real temporary SQLite databases and the real Flask app.

| Test area | Files |
| --- | --- |
| broad routes, integration, tenancy, imports, exports | `tests/test_webapp.py` |
| endpoint/role status matrix | `tests/test_routes_auth_matrix.py` |
| JSON contracts | `tests/test_api_contracts.py` |
| Playwright behavior/accessibility/responsive flows | `tests/test_browser_workflows.py` |
| real HY3 end-to-end | `tests/test_real_hy3_pipeline.py` |
| real Meet Manager parsing/import | `tests/test_meet_manager.py` |
| migration and namespace behavior | `tests/test_infra_database.py` |
| focused domain rules | remaining `tests/test_*service.py`, parser, season, security tests |

Prefer adding real repository/service/Flask integration coverage over mocking the database. When a change crosses browser and server state, cover both the endpoint contract and the browser workflow.

## Change checklist

Before handing off a behavioral change, check the relevant items:

- SQL is in a repository or schema module, and tenant schema/column aliases are updated.
- New/renamed endpoints are registered and placed in the correct auth policy sets.
- Mutations validate CSRF and record an audit event when the action is operationally significant.
- Historical views use the selected course-season roster and shared age/season helpers.
- Browser components clean up and survive dynamic navigation/cached Team Results reuse.
- Exports match browser filtering/classification/eligibility.
- Focused tests pass; broader tests are run in proportion to the change.
- The affected active docs and `docs/bugs.md` item, when applicable, are updated.
