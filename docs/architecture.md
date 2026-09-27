# Architecture

The application remains a Flask/Jinja application with Alpine and vanilla JavaScript. All existing JSON consumers, meet creation/editing, and meet-result submissions use `/club/{club_slug}/api/v1`. Flask serves both the API and presentation pages in one release. See [the current API contract and remaining scope](api-v1.md). See [the illustrated structure and implementation report](structural-reform.html), [query reference](query-api.md), and [cleanup references](cleanup-roadmap.md).

## Runtime composition and boundaries

`src/swimresults/runtime/factory.py:create_app()` composes configuration, the persisted club registry, refreshed session authorization, routes, request connections, security headers and diagnostics. `src/swimresults/runtime/server.py` serves Waitress. `src/swimresults/runtime/migrate.py` is the offline schema-changing command. `src/swimresults/imports/runtime.py` supervises one short-lived child per durable import stage inside the backend server lifecycle. Parser/application heaps are released on child exit. The parent polls only lightweight queue metadata and stops processing with the server. `src/swimresults/imports/worker.py` executes persisted jobs against the same result database. Only the web service needs supervision.

Normal connections require schema 1.11.1 (`+034` ledger). `src/swimresults/platform/club_namespace.py` resolves the stable namespace to a numeric `club_id` and installs temporary scoped views and mutation triggers. There are no per-club physical tables after cutover. New-club provisioning inserts the Archive roster into existing shared tables; requests do not create persistent schema.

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

## Result presentation and read work

Individual Times holds the complete authorized list and detail collection for the chosen server scope. Name, event and meet filters derive visible rows locally; roster/gender/age, result season and Personal Bests still fetch scoped data. The independent API retains its server meet filter. List replacement and detail each have a latest-request owner; close, scope change and destruction invalidate outstanding detail. Initial and cached URL application share one state parser. In-page Back controls follow explicit parent links.

The server exposes a source-derived build identifier in page metadata and response headers. Browser mutations check it before sending data; a browser-origin async mutation from an older tab is rejected. Dynamic HTML navigation loads a fresh page when the identifier changes.

Selected roster membership is exact. Once the detail object is admitted, result rows and options query tenant-visible facts without selecting a second roster from the result season. Historical eligibility age is projected with a scalar membership lookup in the existing swimmer query, preserving aggregate cardinality; rejected status/age avoids result queries. Identity reads and season-profile writes live in the profile repository, while restoration, collision and import decisions stay in their owning services.

## Coach workspace delivery

Public authentication pages load only shared library/auth behavior. Workspace pages register their full Alpine component set before initialization; dynamic navigation performs a full load across public/workspace asset boundaries. Individual/Group Times share one standards promise with a one-hour browser-memory lifetime. Standards responses require authentication on revalidation and use a content ETag; private athlete/result responses remain no-store. The response-encoding hook gzip-compresses eligible successful static CSS/JS and GET reference/result JSON over 1KB when negotiated; it excludes HTML, commands, errors and range responses.

Relay repository selection joins the exact current roster and all-season results, filters positive individual times and course, then uses a window rank to return one fastest result per swimmer/stroke. Python candidate assembly and the bounded medley solver consume that compact projection.
