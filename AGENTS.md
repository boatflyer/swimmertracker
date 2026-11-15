# swimresults assistant guide

`AGENTS.md` is the sole assistant guide. This is the always-loaded brief; open deeper docs only when the task needs them.

## Snapshot

Python 3.12/Flask 3.1 multi-tenant swim app. Coaches manage course-season rosters and meets, import HY3 or Meet Manager MDB/ZIP results, review Individual/Group Times and analysis, export CSV/XLSX, build experimental relays, and issue scoped read-only family links. SQLite stores shared facts and club-owned relationships in one file (schema 1.19.0, ledger 43), exposed through request-local scoped views. The backend automatically runs durable import processing during its server lifecycle. Frontend is Jinja + locally hosted Alpine.js 3.14.8 + vanilla JS/CSS; no build step.

## Commands

```bash
uv sync --extra dev
uv run swimresults-migrate
SWIMRESULTS_LOCAL_DEV=1 uv run serve-swimresults-web --host 127.0.0.1 --port 5000
uv run pytest tests/ -q
uv run pytest tests/ -q -k "not real_hy3 and not browser_workflows"  # faster loop
```

Never pass `--timeout` to pytest.

| When touching | Read |
| --- | --- |
| Setup/runtime/config | `docs/README.md` |
| User-visible features and their key files | `docs/features.md` |
| Feature acceptance coverage | `docs/feature_test_matrix.md` |
| Test runtime and slow-suite work | `docs/test_timing_summary.md` |
| Ownership, flows, frontend lifecycle | `docs/architecture.md` |
| Versioned API commands, envelopes and migration scope | `docs/api-v1.md`, `docs/query-api.md` |
| Tables/migrations | `docs/db_schema.md` |
| Auth/CSRF/CSP/uploads | `docs/security.md` |
| Club isolation/routing | `docs/multi-club.md` |
| UX/copy/responsive behavior | `docs/design.md` |
| systemd/Caddy/deploy, Cloudflare Tunnel (`cloudflared` on `ssh deploy-host`) | `docs/hosting.md` |
| Resend | `docs/email.md` |
| User backlog and historical fix plans | `docs/agents/issue-tracker.md`, `docs/bug_plan.md` |

## Agent skills

### Issue tracker

Engineering tickets and specs use GitHub Issues. Before tracker operations, read `docs/agents/issue-tracker.md`.

### Triage labels

Use the five default GitHub triage labels. Before triage, read `docs/agents/triage-labels.md`.

### Domain docs

Use a single-context layout: root `GLOSSARY.md` and `docs/adr/`. Before domain exploration, read `docs/agents/domain.md`.

## Token and tool efficiency

- Use progressive disclosure: read this guide first, then only the task-relevant doc/code. Do not preload the whole repository or every reference.
- Prefer one targeted `rg`/`rg --files` search over directory-wide dumps. Read only relevant line ranges and cap command output.
- Batch independent searches/reads in one tool call. Avoid serial calls when the targets are already known.
- Do not reread unchanged files, repeat the same search, or rerun a passing suite without a code/config change that could affect it.
- Inspect before editing, then combine related edits into the fewest clear patches. Avoid tool calls for facts already established in the conversation.
- Test narrowly while iterating; run the broader appropriate suite once near handoff. Do not substitute repeated full-suite runs for reasoning.
- When a process is still running, wait/poll at sensible intervals rather than issuing rapid status calls.
- Keep commentary and final responses outcome-focused; do not narrate routine tool mechanics or paste large logs when a summary is enough.

## Performance discipline

- Measure uncached user-visible readiness, not only HTML, DOMContentLoaded, network idle, or warm-cache timings. Match the requested process state: current desktop production diagnosis uses an already-running browser/server with HTTP cache cleared and disabled between visits. Fresh browser/app cold starts are a separate scenario. Use fixed network/CPU settings and an unchanged source tree; report the dataset, median/range, rendering completion, and cache limits.
- The Individual Times goal is an uncached the benchmark athlete load below 500 ms at 50 ms simulated network latency, retaining every authorized result. The historical fresh-process target remains unmet; do not substitute those timings for the requested warm-browser production measurement. See `docs/audits/individual-times-production-warm-2026-10-14.md` and `docs/test_timing_summary.md`; actual production latency, simulated latency and mobile are separate scenarios.
- Prioritize main-thread rendering: the current production measurement has 254 roster cards and 88 results (older local measurements used 284/82), and compressed API payloads are already small. Reuse keyed nodes and stable presentation values, bound initial roster DOM, and yield between expensive batches. Preserve complete local search/filter data, keyboard access, and every result; report partial-view and full-result readiness separately.
- `static/bootstrap.js` owns early scoped list/detail reads and shared URL/query builders. Consume prepared responses once, validate selection against the authorized roster, abort superseded work, and overlap independent fetches with feature startup. Optional dialogs may initialize on demand; async fetches do not move DOM work off the main thread.
- Individual Times clones a cached roster template, owns keyed native nodes and component-lifetime display projections, and aggregates insights without repeated list/result copies. Compact result keys retain rendered-field and nested-appearance invalidation without serializing full documents. Reuse supplied appearance and unchanged markup; invalidate changed data and responsive markup, preserve focus, and update only the old/new active roster cards. A freshly bootstrapped Team Results page awaits its initial reads without replaying the same URL over intervening user actions.
- Initial roster batches yield between browser frames and retain every authorized swimmer in the normal DOM. Cards do not animate on entry; supported browsers defer off-screen card layout with `content-visibility: auto` and a remembered intrinsic height. Keep keyboard/search/scroll access and a normal-rendering fallback; all-roster DOM readiness does not mean off-screen cards were painted. Cancel pending work on replacement/disconnection/destruction; validation uses the complete list immediately. Measure full-result and full-roster paint separately.
- Verify direct loads, dynamic/cached navigation, scope changes, empty results, resize, cancellation, zero duplicate/unnecessary requests, and real CSP/page errors. Profile before changing SQL or standards behavior, and preserve private/no-store responses. Reuse passing checks unless a relevant code/config change justifies another run.

## Non-negotiable architecture

- Backend code has 11 groups under `src/swimresults/`: `runtime`, `platform`, `api`, `access`, `admin`, `clubs`, `athletes`, `meets`, `imports`, `results`, `shared`. Use cohesive subpackages inside these groups; see `docs/source-layout.md`. Imports use `swimresults.<group>`. `shared/paths.py` owns checkout resources; the standards seed is `resources/standards.sqlite`.
- `src/swimresults/runtime/factory.py:create_app()` composes the app; `src/swimresults/runtime/server.py` serves it; `src/swimresults/runtime/migrate.py` is the only schema-changing runtime command.
- Keep SQL in `<domain>/repository.py`, business rules in `service.py`, and Flask in `web.py`. Register new domains/routes in `src/swimresults/runtime/factory.py`.
- Put cross-domain rules in `src/swimresults/shared/` and infrastructure in `src/swimresults/platform/`; reuse existing season, age, roster-scope, naming, time, and security helpers. Shared rules never import features; features never import runtime or another group's web adapters.
- Use one request connection from `get_results_db()`; never cache SQLite connections globally.
- `src/swimresults/access/web.py:enforce_authentication` is the access chokepoint. New/renamed endpoints must enter the correct public/admin/manager/coach/parent sets.

## Root-cause and domain-model discipline

- Treat a bug reported on multiple pages as an invariant audit, not a collection of local UI patches. Reproduce it, trace the full path from parser/write model through repository/service/API/template/JavaScript/export, identify the broken invariant, and fix every producer and consumer of that invariant.
- Before editing, name the domain concepts, identifiers, allowed states, and date boundaries. Similarly named values are not interchangeable: season year, roster course type, meet calendar course type, and result pool course must remain distinct in code, SQL, URLs, and tests.
- Give every cross-domain concept one canonical typed representation in `shared/`, with labels, keys, transitions, validation, and boundary calculations derived from it. Consumers call that representation; do not duplicate month ranges, synthesize sibling states, or rebuild labels locally.
- Search the repository for every read, write, option builder, default, filter, export, and test using the affected concept before patching. Replace the old execution path completely and remove superseded branches rather than layering a second interpretation on top.
- Enforce invalid or not-yet-available state in backend services as well as hiding it in selectors. Direct URLs/API calls, cached clients, and stale database rows must not bypass the invariant.
- Do not “fix” a failing test by weakening its assertion, changing representative data, or adding a test-only exception. Preserve the original user-visible regression; when wall-clock drift invalidates a fixture, derive its dates from the canonical model and continue asserting the original behavior.
- Regression coverage must include the exact reported example when practical, boundary dates immediately before/on/after transitions, stale persisted data, direct service/API requests, and zero-result/empty-state paths. Assert exact committed rows, times, option keys, and downloaded content—not merely HTTP success or job completion.
- At handoff, be able to state the root cause, canonical invariant, audited surfaces, and concrete proof. If only one symptom was changed, the work is not complete.

## Data invariants

- Tenant pages/APIs require `/club/<slug>/...`; bare tenant APIs fail closed. Browser requests use `SwimLib.clubUrl()`.
- Repositories query base names such as `swimmers`; `src/swimresults/platform/club_namespace.py` scopes them by numeric club ID over shared storage. New tables/columns require matching `src/swimresults/platform/table_specs.py` and `src/swimresults/platform/shared_schema.py` changes.
- Add schema changes as `migrations/results/MAJOR.MINOR.PATCH+NNN_description.sql`, where the SemVer core describes the schema release and `+NNN` preserves the monotonically increasing integer ledger ID; apply offline with `swimresults-migrate`. Existing-club startup validates both detected sequences; new-club/bootstrap provisioning inserts owned rows into the existing shared schema. Normal connections install temporary aliases only.
- The deploy row-count audit in `scripts/rsync_deploy-host.sh` is strict by default. For a reviewed migration that intentionally changes existing-table counts, use `--allow-intended-data-changes` with `--deploy`; it skips only row-count comparisons and retains schema-version, foreign-key, backup/rollback, and smoke checks. Document the intended change in `docs/hosting.md`; do not weaken the default audit.
- Preserve swimmer history. Durable identity/results are separate from `team_rosters`/`team_roster_members`; Archive hides identities without deleting history.
- `src/swimresults/shared/season.py:CourseSeason` is authoritative. `season_id` names a September–August result year; a seasonal roster is exactly `(season_id, short|long)`; result pool course is independently `Y`, `S`, or `L`. Short Course rosters become available August 1 for September–March competition. Long Course rosters become available March 1 for April–August competition. Dashboard/current-roster year rolls August 1; meet/result year rolls September 1. Never publish a course season before its roster availability date.
- New result courses are `Y`, `S`, `L`; legacy `M` reads as SCM.
- Official swim facts remain fixed. Classify using recorded swim age, actual date/course, the published edition valid on that date, and explicit club corrections limited by `shared/standard_applicability.py:StandardApplicability`. Applied sibling versions cannot overlap; corrections and atomic season splits retain append-only revision snapshots. Ordinary birthdays/roster changes cannot reclassify historical swims; `shared/historical_standards.py` owns this context. Keep current club/competition comparisons separate. Preserve archived editions in `resources/standards_history.json`; missing historical cuts remain unavailable. See `docs/architecture.md` and the immutability tests in `tests/test_historical_standards.py`.
- Coach-entered previous bests are first-class `origin='manual'` results with an effective season and exactly one club-owned source row, but no meet, swim date, imported source, DQ/status flag, or transfer grant. Select the latest applicable manual effective season before comparing times; only an equal-or-faster eligible official swim on the same actual pool course supersedes it.
- HY3 E2 contains result fields, not swimmer identity/age. `src/swimresults/imports/formats/hy3.py` must carry the preceding D1 swimmer into E2 parsing.
- Canonical identity is not a visibility grant. Transfers must preserve local IDs/history and explicitly grant existing result facts; never copy athletes/results or expose origin private source paths.
- Persist import identity evidence under the current source path, never a path embedded in a reused parser artifact; cancellation/re-upload can change that path. Verify exact committed times and swimmer history after confirmation, not just completed job status.
- Imports retain event low/high age eligibility. Group Times and exports must share eligibility and selected-roster rules.
- Linked result display names come from the club-owned planned meet, resolved by imported meet ID and source contribution through the scoped `meet_display_contexts` view. HY3/re-import never overwrites that title. Preserve original participation names for provenance/standards rules and actual swim dates/course; unlinked or ambiguously linked sources retain imported names without duplicate result rows. `shared/meet_context.py:MeetContext` owns Group Times display keys and metadata.
- Keep the medley solver at top four candidates per stroke (maximum 256 assignments). Do not restructure standards classification unless explicitly requested.

## Frontend and security invariants

- Follow `docs/design.md` for every user-visible change. Minimize page redundancy and clutter, show context once, maximize usability with nearby actions and bounded disclosures, sort ages numerically, and use consistent dark sentence-case headings, shared controls, and the existing palette. References support club-owned Copy and edit; object page URLs use stable opaque IDs. Club appearance uses named theme presets; Manage and Account settings share searchable navigation. Only managers edit club codes/signup domains; personal email changes require current-password verification and confirmation at the new address, independent of signup domains.
- UI icons use the single `static/icons.svg` catalog through `_icons.html` / `SwimIcons.render()` and shared icon-button controls; follow the size, target and semantic rules in `docs/design.md`. Never add font close symbols, duplicate UI glyphs or page-local icon dimensions.
- Reference and club achievements share `shared/standard_tables.py:AchievementAppearance`; consumers render supplied metadata by context, never infer source/label palettes or recompute qualification emphasis. See `docs/design.md` and `docs/architecture.md`.
- Normal same-origin API-success transitions and job refreshes use `SwimNavigation.navigate()` from `static/dynamic_pages.js`; never force a full document reload for these actions. Keep full loads within asset-boundary and safe-recovery handling.
- Every new data mutation validates `is_valid_csrf_request()` or its local wrapper. CSRF comes from the meta token and `window.SwimContext.csrfToken`.
- CSP blocks inline scripts and native event handlers (`onclick`, etc.). Put behavior in `static/*.js`; pass data via meta/data/form/JSON nodes. The current pinned Alpine build requires script `unsafe-eval`; inline styles are currently allowed, but use stylesheet classes for layout. Verify interactive changes in Chromium with the real response CSP, capture `securitypolicyviolation` and page errors, and exercise both direct loads and dynamic navigation; do not weaken CSP to hide UI failures.
- Declare feature scripts/styles in the template `page_assets` block; initial scripts are deferred and dynamic navigation loads missing assets once. Register Alpine components through `SwimLib.registerComponents()` for initial `alpine:init` and later feature loading. Clean up listeners, timers, observers, and fetches in `destroy()` because `static/dynamic_pages.js` replaces `.app-shell`.
- `static/team_results.js` caches Individual/Group Times. Components must accept URL state via initialization/`applyNavigationUrl()` and abort stale requests.
- Parent signed sessions follow their live share-link expiry/revocation rather than the coach seven-day timeout; retain tenant/scope checks on every protected request and the original account timeout for coach/admin family previews. Browser cookies remain subject to retention limits.
- Analysis points retain their historical achievement, while standard lines and next-standard gaps use only current applied cuts and competition age. Show nearest strictly faster/slower current cuts around every plotted time, retaining equal cuts. Chart lines and labels use the same darker accent as badge borders/text, without opacity. Omit unavailable cuts; show when all applied cuts are achieved. Goal-time inputs/lines and persisted goal values are absent.
- `.app-main` does not scroll; page roots need `flex: 1; min-height: 0; overflow-y: auto;` when applicable.
- Alpine templates cannot reliably create SVG-namespaced nodes. Build SVG strings and inject with `x-html`; preserve case-sensitive `viewBox`.
- Progressive forms must honor the clicked submitter's `formaction`/`formmethod`.

## Ownership map

- Auth/sharing/invitations: `src/swimresults/access/`, `static/auth.js`, `static/share.js`.
- Clubs/admin/diagnostics/settings: `src/swimresults/clubs/`, `src/swimresults/admin/`, `src/swimresults/admin/audit/`, `static/manage.js`. Manage section/search behavior follows `docs/design.md` and shared navigation.
- Roster/season: `src/swimresults/athletes/profiles/`, `src/swimresults/athletes/rosters/`, `src/swimresults/shared/season.py`, `src/swimresults/shared/roster_scope.py`.
- Meets/entries: `src/swimresults/meets/`, including `entries_web.py`, `application.py`, and `exports.py`; `static/meets.js`, `static/sheet.js`.
- Imports: `src/swimresults/imports/` owns web/jobs/matching/writes; `src/swimresults/imports/formats/hy3.py` and `src/swimresults/imports/formats/meet_manager.py` are format adapters. Transfers/canonical membership: `src/swimresults/athletes/transfers/`.
- Results/analysis: `src/swimresults/athletes/`, `src/swimresults/athletes/history.py`, `src/swimresults/api/`, `static/results.js`, `static/analysis.js`.
- Group Times/exports/standards: `src/swimresults/results/groups/`, `src/swimresults/results/exports/`, `src/swimresults/results/standards/`.
- Relays: `src/swimresults/results/relays/`, `static/relays.js`. Runtime/tenancy/migrations: `src/swimresults/runtime/`, `src/swimresults/platform/`, `migrations/results/`.

## Tests, style, and hygiene

- Prefer simplifying or replacing an existing execution path over adding a parallel one. When code is superseded, check callers/contracts and remove obsolete handlers, requests, state, branches and implementation-specific tests in the touched area.
- When the browser holds the complete authorized dataset for a presentation-only interaction, derive search, sort and display state locally. Preserve server scope and independent API contracts; test zero unnecessary requests across direct and dynamic navigation.

- Prefer real SQLite + Flask integration tests; never mock the DB. Browser behavior belongs in `tests/test_browser_workflows.py`.
- Iterate with focused tests, then run a risk-proportionate broader suite.
- Comments default to none; use one line only for a hidden invariant, workaround, or security decision.
- Delete unused code; do not leave compatibility shims, re-exports, dead renamed variables, or “removed” comments.
- Check `pyproject.toml` before adding a dependency; do not add a bundler/build step without explicit approval.
- Preserve unrelated worktree changes. Do not run `git status -uall`, commit, push, open a PR, or use destructive Git unless asked.
- Never print/commit `mylogin.txt`, `.env`, databases, or uploaded meet files.
- GitHub Issues is the active backlog. Complete requested issues using `docs/agents/issue-tracker.md`.
- Update affected active docs when behavior, schema, security, deployment, or user workflow changes; keep historical material outside the active reference set.
