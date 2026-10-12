# Architecture

The application remains a Flask/Jinja application with Alpine and vanilla JavaScript. All existing JSON consumers, meet creation/editing, and meet-result submissions use `/club/{club_slug}/api/v1`. Flask serves both the API and presentation pages in one release. See [the current API contract and remaining scope](api-v1.md). See [the illustrated structure and implementation report](structural-reform.html), [query reference](query-api.md), and [cleanup references](cleanup-roadmap.md).

## Runtime composition and boundaries

`src/swimresults/runtime/factory.py:create_app()` composes configuration, the persisted club registry, refreshed session authorization, routes, request connections, security headers and diagnostics. `src/swimresults/runtime/server.py` serves Waitress. `src/swimresults/runtime/migrate.py` is the offline schema-changing command. `src/swimresults/imports/runtime.py` supervises one short-lived child per durable import stage inside the backend server lifecycle. Parser/application heaps are released on child exit. The parent polls only lightweight queue metadata and stops processing with the server. `src/swimresults/imports/worker.py` executes persisted jobs against the same result database. Only the web service needs supervision.

Normal connections require schema 1.15.0 (`+038` ledger). `src/swimresults/platform/club_namespace.py` resolves the stable namespace to a numeric `club_id` and installs temporary scoped views and mutation triggers. There are no per-club physical tables after cutover. New-club provisioning inserts the Archive roster into existing shared tables; requests do not create persistent schema.

```text
Browser → /club/<slug>/… → refreshed auth guard → domain web adapter
  GET data → query registry → validated effective scope → service → repository
  Mutation → CSRF + capability checks → service transaction → repository
  SQLite → request-scoped views → club relationships + authorized canonical facts
```

The temporary views preserve club-local swimmer/meet/roster IDs and the established repository vocabulary. Physical canonical athlete IDs are distinct from those local IDs. There is no SQLite row-level-security engine: server-derived scope, qualified owner repositories, and integration tests enforce the boundary. Repositories for ordinary features must never query global facts directly.

## Domain ownership

The backend has 11 direct packages under `src/swimresults/`; Python imports use `swimresults.<package>`. See the [complete source ownership and dependency rules](source-layout.md). Setuptools discovers that namespace from `src`. `shared/paths.py` resolves templates, static assets, SQL migrations, and reference resources from the deployed checkout root. Writable results and retained uploads retain their existing locations.

| Package | Ownership |
| --- | --- |
| `runtime`, `platform` | Composition and CLI; connections, tenant definitions/routing, scoped views, schema and health |
| `access`, `clubs` | Authentication, accounts, family access and email; club configuration and dashboard |
| `admin` | Owner and coach-management routes, diagnostics and audit |
| `athletes` | Individual Times/history, profiles, seasonal rosters, Archive, canonical transfers and grants |
| `meets` | Planning, full course-catalog entries and meet-entry exports |
| `imports` | Upload web flow, normalized models, matching rules, repository writes, durable jobs and worker |
| `src/swimresults/imports/formats/hy3.py`, `src/swimresults/imports/formats/meet_manager.py` | Format adapters; both return the same parsed athlete/meet/result types |
| `api` | Read registry and dispatch, parameter validation, capability/family scope, envelopes, idempotency and serialization |
| `results` | Group Times, result exports, standards reference/classification and bounded relay solver |
| `shared` | Common age/season/security rules, export formatting and resource paths |

Historical namespace creation and repairs remain in `src/swimresults/platform/legacy_namespace.py` and the pre-cutover portion of `src/swimresults/platform/schema.py` solely for supported offline upgrades. They are not request/runtime compatibility layers.

## Durable import

1. Receive and validate bounded uploads, including ZIP path/count/expansion/compression checks. Retain private source files in the established `results/hy3_uploads/<namespace>/` location.
2. Store a unique job keyed by namespace, SHA-256 and parser version. Duplicate delivery returns its existing job. Browser upload uses measured XHR bytes; the response points to persisted progress.
3. The backend-owned processor claims a job with a token and lease. It parses outside a write transaction into a versioned private JSON artifact, then builds and persists a review. The server lifecycle holds an exclusive filesystem lock; a heartbeat thread extends leases while parsing. The processing loop retries infrastructure errors automatically.
4. Review reads only the saved preview, never decoding the parser artifact or rerunning fuzzy matching. Confirmation validates capability, CSRF, snapshot/state and identity revisions, persists decisions and reviewer identity, and queues application. Submission `is_approved` projects that persisted state; canonical performance rows are written only during application. Batch review computes the identity revision once for all files.
5. Identity evidence always uses the current job source path, including cancelled uploads restarted with an existing artifact. Embedded parser paths are not storage keys. The worker applies identity decisions, source evidence, results, participation, roster eligibility, optional planned meet, links, completed snapshot and job completion in one transaction. Failure rolls back that file; other files retain their committed state.
6. Completed reviews use saved snapshots even without source files. Update decisions transitions a completed job directly back to review from its retained normalized artifact, restores prior mode/meet/identity choices, and reruns normal atomic application after confirmation without parsing. Explicit reprocess remains separate; a changed parser version requires the retained source.

Preview matching builds identity and normalized-name lookup tables once, resolves saved decisions and USA IDs first, and runs the full fuzzy search only when exact identity lookup cannot resolve the swimmer. Name matches retain gender/DOB filters and unaffiliated swimmers still require explicit decisions. See the [matching plan and CPU benchmark](swimmer-matching-performance.md).

Timings retain receive/storage-extraction, hash verification, parse, matching, artifact encoding, writer wait and application durations. HTML responses include measured render `Server-Timing`. Receive/storage values are explicitly batch-level.

Stages are `uploaded → parsing → needs_review → ready → importing → completed`. Failed work is retryable; uncommitted queued/reading/review work can be cancelled. Expired leases are reclaimed after a crashed worker releases its process lock. Readers report indeterminate progress while the parser cannot measure its internal work; batch labels count actual ready/finished files. Never synthesize a parsing percentage.

HY3 retains its D1-only roster-membership rule for a single-course meet. MDB membership remains based on participating result athletes. Those intentional differences are preserved inside the shared application flow.

## Shared facts and transfers

`athletes` owns canonical identity; `club_athletes` supplies club-local IDs and operational profile state. `athlete_profiles` remains private to its club; canonical birth date is restricted storage. `result_facts` holds both official meet-backed swims and explicit manual unlinked swims. `result_sources` supplies club ownership; official facts may also be visible through `result_grants`, while manual facts are never transferable. Saved rosters and entries remain club-owned relationships.

Migration merges trusted USA identifiers only when name/gender and known DOB agree and the identifier is unambiguous. Conflicts remain separate and enter `identity_conflicts`. Meet-name coincidence does not establish shared identity; retained source hashes provide stronger migration evidence. New parsed imports can supply complete meet metadata. Unknown facts retain conservative club-specific keys.

System owners use `/admin/athletes/transfers` to preview a specific origin swimmer, destination club and destination seasonal roster. Confirmation records an effective membership period and either no history or a snapshot grant of currently visible results. It inserts no athlete or result-fact copies. Origin rosters/history remain available. Future results are not automatically granted, and future-dated transfers are rejected rather than silently applied early.

## Preserved feature rules

- `shared/season.py:CourseSeason` is the single lifecycle definition. Its `season_id` names a September–August result year; a roster is the exact `(season_id, short|long)` pair, while result pool course remains the separate `Y`/`S`/`L` dimension.
- Short Course rosters become available August 1 and cover September–March competition. Long Course rosters become available March 1, one month before April–August competition. Future course seasons are omitted from selectors and rejected by report/export services. Saved available rosters remain authoritative.
- Archive hides the club profile without deleting identity/history; restore is owner-only.
- Individual Times and charts use `swimmer.detail?include=history,standards` and the same scoped rows. Coach-entered previous bests are first-class `origin='manual'` result facts with no meet, date, imported source, or grant. Ordinary history, analysis, meet filters, imported evidence and counts select official results only. Personal Bests, Group Times, exports and relays select the latest applicable manual effective season, never the fastest manual across years, and deactivate it after an eligible equal-or-faster official swim on the same actual pool course. DQ swims never supersede it.
- Group Times and exports share selected-roster and imported event-age eligibility rules. Empty meet programs still mean the full catalog.
- Planned-meet deletion removes exact linked source contributions. Shared facts, other-club sources, explicit grants, durable identities and historical rosters survive.
- The medley solver remains at four candidates per stroke and at most 256 assignments.
- Alpine components register during `alpine:init` and clean up requests/timers/listeners in `destroy()`; dynamic navigation replaces `.app-shell`. No frontend build step was added.
- `static/dynamic_pages.js` exposes `SwimNavigation.navigate()` for API-success transitions and job refreshes. Links, progressive forms, programmatic destinations, and browser history share a navigation request owner; superseded requests cannot replace the shell. Programmatic navigation honors unsaved-change guards, while automatic job refreshes replace history. Normal success paths retain the document and loaded scripts; asset-boundary and safe-recovery paths may perform a full load.
- After navigation guards, GET navigation dispatches the cancelable `swimresults:local-navigation` event with URL and history mode. `static/manage.js` handles only the currently loaded Manage path and its section-only query; section switching and Back/Forward use authorized loaded panels without a request. POST commands and transitions from other pages still refresh the server-rendered shell. Its Alpine component removes the listener on destruction, derives its section catalog from template headings/keywords, and searches locally.

## Shared presentation contracts

`shared/standard_tables.py:AchievementAppearance` defines achievement color and text formatting. Reference and club loaders normalize to this representation before API, history, Group Times or export consumers read them. Color inheritance and qualification composition are resolved independently of source ownership. Browser rendering uses `SwimLib.achievementStyle()` with badge, cell, chart and indicator roles; Excel consumes the same resolved metadata. Label classes remain classification identifiers and do not define palettes.

`static/icons.svg` is the UI glyph catalog. The Jinja `_icons.html` macros and `static/icons.js:SwimIcons.render()` reference it; Alpine inserts trusted complete SVG strings to preserve namespace. Shared icon/button CSS owns geometry and interaction states. Page selectors may position controls, but must not redefine their glyph or target dimensions.

## Result presentation and read work

Individual Times holds the complete authorized list and detail collection for the chosen server scope. Name, event and meet filters derive visible rows locally; roster/gender/age, result season and Personal Bests still fetch scoped data. The independent API retains its server meet filter. List replacement and detail each have a latest-request owner; close, scope change and destruction invalidate outstanding detail. Initial and cached URL application share one state parser. In-page Back controls follow explicit parent links.

`meets.service.list_meet_choices()` orders server-rendered meet choices newest-first without changing repository/table ordering. `SwimLib.filterMeets()` applies the same date-descending/name-tie ordering to authorized Individual Times and entry picker collections. Gender filters use All/Male/Female without overriding existing page styles. Empty Group Times gender is unrestricted within the authoritative access scope; repositories apply optional gender predicates and the builder carries each swimmer's gender into cells/standards. Both grids use one scroll-progress immersive controller: measured desktop chrome collapses proportionally, mobile keeps native page scrolling, listeners ignore inactive grids, and destruction clears the body state and pending animation frame.

The server includes the UI SVG catalog in its source-derived build identifier and exposes that identifier in page metadata and response headers. Browser mutations check it before sending data; a browser-origin async mutation from an older tab is rejected. Dynamic HTML navigation loads a fresh page when the identifier changes.

Selected roster membership is exact. Once the detail object is admitted, result rows and options query tenant-visible facts without selecting a second roster from the result season. Historical eligibility age is projected with a scalar membership lookup in the existing swimmer query, preserving aggregate cardinality; rejected status/age avoids result queries. Identity reads and season-profile writes live in the profile repository, while restoration, collision and import decisions stay in their owning services.

## Coach workspace delivery

`static/bootstrap.js` runs after the shared library and before workspace feature initialization. It starts the Individual Times roster and URL-selected swimmer reads concurrently, using the same URL-state and query builders as `results.js`. Each page consumes its prepared responses once; there is no persistent athlete cache. Dynamic shell and Team Results loaders prepare reads before awaiting feature assets and transfer the request scope to the imported root. The destination URL owns initialization even when a hidden cached root attaches before browser history changes. Navigation cancellation and component destruction abort outstanding reads; detail remains gated by authorized roster-list validation.

Public authentication pages load only shared library/auth behavior. Each template declares its feature JS/CSS in `page_assets`; the shared template loads deferred shell scripts and only those page assets. `SwimLib.registerComponents()` registers during initial `alpine:init` or immediately when a feature is loaded later. Both shell navigation and the cached Team Results switch await deduplicated feature scripts/styles before initializing the destination; superseded navigation cannot attach an obsolete page. Build-versioned public assets use immutable browser caching and never refresh session cookies. Individual Times uses the classification/appearance already present in its detail response and does not fetch the full standards catalog; `static/bootstrap.js` prepares one-use list/detail requests from the canonical URL state before feature initialization and transfers them into dynamically installed pages; components consume those requests once and abort them on scope changes or destruction, with detail committed only after selected-list validation; dynamic navigation performs a full load across public/workspace asset boundaries. Individual/Group Times share one standards promise per club with a one-hour browser-memory lifetime; successful standards mutations invalidate it. Enabled reference collections and validated custom tables resolve once per request on the scoped connection, so application changes require no server restart. Alpine 3.14.8 and the existing Geist font files are pinned under `static/vendor` with their licenses; every browser asset loads from the app, with no external script or font round trips. Event catalogs remain independent of application settings. Standards responses require authentication on revalidation and use a content ETag; private athlete/result responses remain no-store. The response-encoding hook gzip-compresses eligible successful static CSS/JS/SVG and GET reference/result JSON over 1KB when negotiated; it excludes HTML, commands, errors and range responses.

Relay repository selection joins the exact current roster and all-season results, filters positive individual times and course, then uses a window rank to return one fastest result per swimmer/stroke. Python candidate assembly and the bounded medley solver consume that compact projection.

Club standards live in `results/standards`: Manage lists reference and custom collections; the editor supports export groups and preserved reference age bands and stores separate SCY/SCM/LCM tables. `shared/standard_tables.py` owns typed scope and achievement appearance validation and derives reference-row overlap from the existing age-bound helpers. Each achievement optionally stores a six-digit color or null for no override and independent bold/italic/underline flags in its existing row document; legacy rows derive defaults. Resolved appearance travels with the selected achievement through result/detail/history/group projections and Excel, while the browser uses one safe rendering helper. Copy and edit creates a club-owned version with source revision validation and atomic exclusive activation. Reference IDs derive from canonical keys; Illinois youth Regional/Age Group sources form one managed collection per season. Result classification chooses the fastest achieved cut for its label and the fastest achieved colored cut for its fill; Illinois Regional and Age Group qualifications retain separate identities and flags, with Championship/Age Groups presentation taking precedence when both qualify. Analysis resolves display event names through canonical result event dimensions; exports preserve exact-age custom rows even when neighboring tabs share a meet set.

Club branding belongs to `clubs/branding`; invitation lifecycle belongs to `access/invitations`. Each uses repository/service/web adapters and club-scoped views. `shared/branding.py` owns named coordinated theme presets and readable CSS; `shared/invitations.py` owns states and lifetime. `clubs.service.refresh_tenant_configuration()` is shared by owner club editing and branding saves. Family previews retain authenticated identity while `access.context.effective_auth_role()` and the chokepoint apply read-only live-link permissions to templates and query access. The existing dynamic form navigator replaces the shell after branding/invitation/preview actions, and recreates effective frontend context/cache state.

Personal settings belong to `access/profile`; `shared/account_settings.py` defines the pending email's expiry/credential binding. Account/profile and club settings adapters use the existing progressive form navigator. `settingsWorkspace` derives section links/search locally for both pages. Club codes/domains reuse canonical club validation; signup checks the requested tenant first so overlapping domains do not redirect an eligible signup to another club. Club details and refresh the same tenant registry. Database accounts carry a monotonic credential revision; protected requests reject stale sessions before applying live scopes. Bootstrap identity is bound separately from the editable account email, retaining the same database account across bootstrap logins without replacing personal credentials.
