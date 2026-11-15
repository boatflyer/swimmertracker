# Source ownership

The backend has 11 direct packages under `src/swimresults`. These groups follow the existing API resources and page workflows. Python imports start with `swimresults`; package `__init__.py` files do not re-export old paths.

| Group | Responsibility and key modules |
| --- | --- |
| `runtime` | [Factory](../src/swimresults/runtime/factory.py), Waitress server, offline migration CLI, credential CLI. Composes all route registrars. |
| `platform` | Request-local SQLite, tenant routing and definitions, schema and offline upgrade support, health, metrics, upload throttling. |
| `api` | Envelopes, idempotency receipts, access context, query registry/input validation, query dispatch and serialization, download responses. |
| `access` | Authentication guard, entry/account routes, sessions, family links, email. `context.py` owns shared session predicates and URL helpers; `web.py` retains the authentication chokepoint. |
| `admin` | Club management, owner diagnostics, coach-management routes in `members_web.py`, audit storage/services in `audit/`. Uses authoritative access and club repositories. |
| `clubs` | Persisted club configuration; `dashboard/` owns Home and `/api/v1/reports/dashboard`. |
| `athletes` | Individual Times list/detail/history and `/api/v1/athletes`; `profiles/` owns manual profile changes and roster import; `rosters/` owns seasonal membership, file parsing and Archive; `transfers/` owns canonical transfers and grants. |
| `meets` | Planned-meet API/pages, full-catalog entry application commands, `entries_web.py` mutation/download routes, and meet-entry renderers in `exports.py`. |
| `imports` | `/api/v1/meet-results/submissions`, uploads/review, matching, durable processing, worker; `formats/hy3.py` and `formats/meet_manager.py` are the format adapters. |
| `results` | `groups/` owns Group Times and its options/grid projection; `personal_bests/` owns manual PB commands and lifecycle; `exports/` renders Group Times projections; `standards/` owns reference import/classification; `relays/` owns the bounded relay solver. |
| `shared` | Cross-group age/season/name/time/security rules, safe export text/sorting, and checkout resource paths. |

Within an owner, SQL stays in repositories, business decisions stay in services/application modules, and Flask stays in web adapters. A subpackage is used when it has a distinct responsibility, such as seasonal membership or canonical transfers; it is not a compatibility layer for an old import.

## Request ownership

`runtime/factory.py` registers pages and command routes, then the V1 query dispatcher uses the same central registry and authorization rules as before. `api/query_service.py` maps all nine queries to explicit feature handlers in `athletes/queries.py`, `meets/queries.py`, `imports/queries.py`, `clubs/dashboard/queries.py`, and the three result subgroups. Query handlers apply their existing object-level rules and call services/repositories; the API boundary owns input parsing, capability checks, effective filter constraints, response bounds, and public serialization.

Meet entry updates and downloads live together in `meets`; event columns come from the standards catalog rather than persisted offered-event state. Group Times and its downloads use the same `results/groups` projection. The `/spreadsheet` page and download paths remain unchanged.

## Dependency and resource rules

- `shared` imports no feature group. Features may use shared rules and platform infrastructure, but never import `runtime` or another group's web adapter.
- Tenant value types live in `platform/tenants.py`; runtime composes the registry while clubs and request routing consume those types directly.
- Offline migration code retains its explicit historical feature-adapter dependencies. This organization does not remove supported migrations or move SQL files.
- `shared/paths.py` owns the checkout root, template/static directories, SQL migrations, and reference-resource paths. The tracked seed remains `resources/standards.sqlite`; writable results and private uploads remain under root `results/`.
- Source releases use the existing checkout plus `uv sync` deployment. The wheel contains Python modules; a wheel-only web-asset distribution has not been introduced.

## Development and verification

Run `uv sync --extra dev` after updating a checkout. Console command names are unchanged; module entry points use `swimresults.runtime.server`, `swimresults.runtime.migrate`, and `swimresults.results.standards.importer`. Worker subprocesses still execute `swimresults.imports.worker`.

`tests/test_source_layout.py` checks the 11 groups, absence of obsolete imports, and dependency rules. Its disposable Flask fixture compares all current route rules and nine query contracts with `tests/fixtures/source_layout_contract.json`, and checks actual template/static paths. Route names are asserted because the authorization matrix uses them.

The initial pre-consolidation suite had two known import-lifecycle failures. Exact outcomes of the current consolidation are recorded in the [release cleanup handoff](SwimResults_release_cleanup_handoff.md); historical counts are not a substitute for a new test run. C01–C11 implementation and verification are recorded in that handoff.

Club settings reuse `clubs/repository.py`/`service.py` with `settings_web.py`; appearance lives in `clubs/branding/`. Personal settings live in `access/profile/`, with typed email-change validity in `shared/account_settings.py` and theme presets in `shared/branding.py`. Both settings pages use the same sidebar template and `static/manage.js` component.

The optional public demo's static serving lives in `platform/public_demo.py` and is composed by the runtime factory. Offline export, fabricated HY3 generation and screenshot capture live in `scripts/demo/`; they orchestrate the existing migration, provisioning, account repository, importer and query paths without importing test helpers. The public homepage is `templates/home.html` with ordinary versioned assets in `static/`; there is no second static homepage or preview server.
