# SwimResults / SwimmerTracker: evidence-based cleanup handoff

## Repository baseline and assignment

| Item | Baseline |
| --- | --- |
| Repository | `boatflyer/fmc-swim-tracker` |
| Branch inspected | `release`, not the default branch |
| Commit inspected | `176707c561cd46e9d087bcb698e877c26fdd2d39` |
| Commit timestamp | September 7, 2026, 02:55:23 UTC; September 6, 2026, 21:55:23 America/Chicago |
| Commit message | `finished some minor changes` |
| Review method | Read-only, commit-pinned GitHub source inspection |
| Implementation status | 11-group consolidation and C01–C11 complete; verified with the two known baseline failures |
| Deliverable | A contained, sequenced implementation plan for another agent |

**Mission:** leave the affected system with fewer mechanisms, fewer unnecessary requests, fewer sources of truth, and clearer ownership. Preserve product behavior, security boundaries, intentional API contracts, and durable data. Do not treat this document as authorization to deploy, migrate a live database, commit, push, or open a pull request.

Read the current `release/AGENTS.md` before starting. Recheck the current release head and reconcile changes to the files relevant to the work package being implemented. Do not assume this snapshot is still the branch head. At the inspected commit, `AGENTS.md`, `CLAUDE.md`, and `Gemini.md` have the same Git blob hash, `7baf2831db27951bcef822e83190f8249966a929`. Keep them identical. [Repository snapshot][s-tree] [Guide][s-guide]

### Current worktree: folder reorganization completed

The user selected folder reorganization first, before C01–C11. The worktree remains on `release` at `176707c561cd46e9d087bcb698e877c26fdd2d39`; no commit, deployment, or live database migration was performed. The original modified `results/swimresults.sqlite` was preserved. This handoff remains a local, previously untracked document.

- Root directories containing tracked files decreased from 33 to 12. All 22 backend packages moved from the root into `src/swimresults/<package>/`, retaining domain ownership and file names. Imports now use `swimresults.<package>`; there are no root import aliases or compatibility wrappers.
- The tracked reference database moved from `standards/standards.sqlite` to `resources/standards.sqlite`. Its contents are unchanged. Writable results, retained uploads, historical databases, secrets, templates, static assets, migrations, and roster resources retain their locations.
- Package discovery, console entry points, import-worker subprocess commands, test imports/patch targets, documentation generators, deployment smoke imports, and checkout-relative resource paths were updated together. Run `uv sync --extra dev` after pulling these changes; CLI names stay the same.
- Active documentation and all three identical assistant guides use the new paths. The work-package references and investigation commands below address the current tree. Original commit-pinned source links intentionally retain the historical root paths.
- This is an organization-only prerequisite. None of the C01–C11 behavioral findings, cleanup gates, proposed regressions, or priorities are marked resolved by moving files.

Reorganization verification (September 7, 2026):

| Check actually executed | Result |
| --- | --- |
| `uv sync --extra dev` | Editable package and unchanged CLI names rebuilt successfully |
| `uv run pytest tests/test_server_config.py tests/test_infra_database.py tests/test_api_contracts.py -q` | 24 passed in 5.41 seconds |
| `uv run pytest tests/ -q` | 352 passed, 1 skipped, 2 failed, 150 subtests passed in 288.73 seconds; includes Chromium/CSP workflows and actual backend import-processing startup/restart |
| Original-HEAD isolated check of the two failing node IDs below | Both fail identically on the original code, in 2.65 seconds; these are pre-existing import lifecycle defects |
| `uv build --wheel --out-dir /tmp/swimresults-layout-dist` | Built successfully; archive contains exactly all 128 Python source modules under `swimresults/` |
| Installed `.venv/bin/python -I` import check from `/tmp` | All 128 backend modules and three console entry points load; template/static checkout root and migration directory resolve correctly |
| `uv run python scripts/document_queries.py` | Generated reference reflects the new source paths |
| `git diff --check`; `cmp AGENTS.md CLAUDE.md`; `cmp AGENTS.md Gemini.md` | Passed |
| Reference-file Git blob comparison and backend source comparison | Standards seed is byte-identical; backend differences are limited to module qualification and filesystem paths |

Pre-existing failing tests, deliberately left for a behavior-focused follow-up:

- `tests/test_import_lifecycle_edges.py::test_deleted_saved_review_does_not_claim_results_are_still_saved`: a saved review does not explain that its meet/results were deleted.
- `tests/test_import_lifecycle_edges.py::test_confirmation_rejects_a_meet_deleted_while_review_was_open`: confirmation returns 202 for a deleted target meet instead of rejecting it immediately.

The baseline reproduction used an isolated temporary extraction of `HEAD` containing original code, tests, presentation assets, migrations, and reference inputs, with the existing Python environment. It ran only the two node IDs above using `.venv/bin/python -m pytest ... -q`; no live database, credentials, or retained uploads were copied. No tests were weakened or removed. No local-search request counts or payload-size benchmarks were collected in this folder-only pass; those remain C04–C06 acceptance work. Full-suite status is not green because of the two confirmed baseline failures.

Deployment remains the existing source-checkout/`uv sync` workflow, with the standards reference now at `resources/standards.sqlite`. This work did not add standalone wheel asset distribution, change a schema, run a live migration, or deploy anything.

### Second-stage source organization: implemented

The folder consolidation is implemented as 11 direct source groups: `runtime`, `platform`, `api`, `access`, `admin`, `clubs`, `athletes`, `meets`, `imports`, `results`, and `shared`. See [the complete current source ownership map](source-layout.md).

| Package | Completed outcome |
| --- | --- |
| R01 | Captured 89 Flask route rules and nine query contracts from the pre-consolidation app; durable structural tests compare them with the current app using disposable SQLite. |
| R02 | Runtime and platform separated; tenant definitions live in `platform/tenants.py` to avoid feature-to-runtime imports. `shared/paths.py` owns checkout resources and paths. |
| R03 | Query boundary consolidated in `api`; every registered query has an explicit handler in its owning feature group. The former generic query application module is removed. |
| R04 | Access entry/account and family routes use common session/URL helpers; coach-management routes and diagnostics are in `admin`; dashboard reporting is in `clubs`. |
| R05 | Athlete reads/history, profile commands, roster imports, seasonal memberships, Archive, and canonical transfers have explicit owners within `athletes`. |
| R06 | Meet event/entry mutations and entry exports are in `meets`; Group Times, result exports, standards, and relays are in `results`. Common export formatting has one owner in `shared`. |
| R07 | HY3 and MDB adapters are `imports/formats/hy3.py` and `imports/formats/meet_manager.py`; durable job modules remain under `imports`. |
| R08 | Old source packages and bytecode-only directories removed; imports, test patch targets, CLI modules, scripts, and deployment references updated. The root data ignore rule is anchored so it cannot hide `src/swimresults/results`. |
| R09 | Current docs, generators, guide ownership maps, and this handoff updated to final paths. Historical snapshots and pinned source URLs retain their historical paths. |

The route rules, endpoint names, methods/defaults, and registered query contracts match the pre-consolidation capture exactly. No schema migration, live database mutation, deployment, new dependency, or compatibility import alias is part of this work. The three installed command names remain `serve-swimresults-web`, `swimresults-migrate`, and `export-standards`.

Consolidation verification (September 7, 2026):

| Check actually executed | Result |
| --- | --- |
| `uv run --no-sync pytest tests/ -q -ra` | 354 passed, 1 skipped, 2 failed, 150 subtests passed in 300.60 seconds. Includes Chromium workflows, real HY3/MDB and durable processing. Only the two baseline import-lifecycle failures listed above remain. |
| Source layout, authorization matrix and API contract tests | 12 passed, 117 subtests passed; all 89 route rules and nine query contracts preserved. Included again in the full suite. |
| `uv build --wheel --out-dir /tmp/swimresults-consolidated-dist` | Fresh build contains exactly all 146 current Python source modules, with no stale packages. |
| Installed `.venv/bin/python -I` from `/tmp` | All 146 modules and three console entry points load; checkout resource paths resolve. |
| Both documentation generators and active source-path audit | Generated reports refreshed; active Markdown source paths resolve. Historical reports and pinned links remain historical. |
| `uvx ruff check --isolated --select F401,F821,F811 src/swimresults`; `git diff --check`; guide comparisons | Passed; no added project dependency; all three guides identical. |
| Reference-file Git blob comparison | `resources/standards.sqlite` remains byte-identical to the original tracked seed. |

The two baseline import-lifecycle defects described above remain separate behavior work; the full suite is not green.

The consolidation itself did not resolve C01–C11. The subsequent authorized behavior pass is recorded below; the original specifications and pinned findings remain as historical evidence.

Current implementation targets (backend paths are relative to `src/swimresults/`; pinned evidence links below describe the original commit):

| Work | Current owners |
| --- | --- |
| C01 | `athletes/profiles/web.py`, `athletes/profiles/service.py`, `athletes/rosters/service.py`, `athletes/rosters/repository.py` |
| C02 | `tests/_query_helpers.py`, `tests/test_api_contracts.py`, query contract consumers in tests |
| C03 | `shared/roster_scope.py`, `athletes/service.py`, `athletes/repository.py`, `athletes/rosters/`, `results/groups/` |
| C04–C06 | `static/results.js`, `static/team_results.js`, `static/analysis.js`, `templates/index.html` |
| C07 | `api/dispatcher.py`, `api/http.py`, API contract tests |
| C08 | `api/access.py`, `api/query_service.py`, feature `queries.py` handlers, `meets/application.py`, `results/groups/options.py` |
| C09 | `athletes/service.py`, `athletes/repository.py`, `athletes/rosters/repository.py`, `results/groups/queries.py` |
| C10 | `athletes/profiles/service.py`, `athletes/profiles/repository.py`, `athletes/rosters/service.py`, `athletes/rosters/repository.py` |
| C11 | Active `docs/` references and the three identical assistant guides; source-layout paths are already updated |

### C01–C11 implementation

The user authorized C01–C11 after consolidation. The specifications below describe the original findings; this table records the resulting implementation.

| Package | Outcome |
| --- | --- |
| C01 | Singleton and batch use the shared championship scope predicate; membership/profile validation occurs inside the writer transaction before any deletion. Missing/forbidden batches and injected failures roll back. Removed the forwarding service. |
| C02 | The shared test helper requires a V1 success envelope, request ID and no-store, and returns only `data`. History and genuine non-V1/error callers select their actual contracts explicitly. Independent API searches remain covered. |
| C03 | Individual Times uses exact explicit roster membership; legacy implicit fallback consumers remain unchanged. Authorized detail results/options no longer reselect membership from the result season. |
| C04 | Name search is local literal substring filtering; hidden selected cards retain detail. Server scope changes still reload. |
| C05 | Latest list/detail request ownership, close/scope/destroy invalidation, shared initialization/navigation state interpretation, and accepted-scope reuse remove stale publication and duplicate detail loads. URL state is read before asynchronous startup work; delayed standards cannot reset newer filter choices. |
| C06 | Local event filtering uses canonical rows with attached insights and stable display keys. Desktop/mobile share those rows; server event search, PB/season/meet rules and independent analysis remain. |
| C07 | Success accepts keyword metadata, with server-owned request ID; dispatcher no longer decodes and reserializes its response. HTTP error normalization remains. |
| C08 | Effective read gender/age filters have one query-boundary owner. Detail object checks, family season and command scope survive. Options are built once for the authoritative season. |
| C09 | Scalar selected-membership age projection replaces full roster scans without multiplying aggregates. Known error/invalid historical age exits early; summary WHERE clauses are assembled explicitly. |
| C10 | Shared identity projection and seasonal profile persistence moved into the profile repository; duplicate/restoration/import policy and transaction ownership remain in services. |
| C11 | Active paths, V1 routes, local-search semantics, security, acceptance coverage and guides updated. Old worker/deployment narrative moved into `docs/history/`; current roadmap is a concise reference pointer. |

Measurements on disposable synthetic data: 1,001 authorized summaries produced 242,235 response bytes; the two-row detail produced 3,045 bytes. A historical detail performed seven traced SELECT/WITH statements and zero full-roster projection reads. These are fixture measurements, not production scale claims or a measured total-query reduction. No live database or private rows were used.

Final validation (September 7, 2026):

| Check executed | Result |
| --- | --- |
| `uv run --no-sync pytest tests/ -q -ra` | **373 passed, 1 skipped, 2 failed, 150 subtests passed in 326.73 seconds.** Both failures are the same original-HEAD import-lifecycle failures listed above. All Chromium workflows, new cleanup regressions, real HY3/MDB, authorization, exports, identity and startup/restart coverage passed. |
| Browser request counts | Selected direct/first dynamic load: one athlete-list and one detail request. Local name/event search and equivalent cached/history navigation add zero athlete requests. Delayed scope/detail/standards responses cannot overwrite newer choices or reopen closed detail. |
| `uv build --wheel --out-dir /tmp/swimresults-c01-c11-dist` | Wheel contains exactly 147 current Python modules; isolated installed imports from `/tmp` load all modules and three CLI entry points. Source-checkout assets remain the deployment model. |
| Static and documentation checks | Python undefined/duplicate/unused-import checks, JavaScript syntax, `git diff --check`, all active Markdown links and source paths passed; both documentation generators refreshed; all three guides identical. |

The full suite is not green: the two pre-existing import-lifecycle failures remain outside C01–C11. An intermittent import-runtime test read the heartbeat before worker startup; it now waits for the first persisted heartbeat before checking idle behavior. Integration also exposed an early-filter startup overwrite; synchronous URL-state initialization and a delayed-standards regression now protect that interaction. No tests were weakened, no live migration/deployment was performed, and the existing writable database was untouched.

### Evidence and limitations

This is a targeted architectural review, not an exhaustive repository-wide dead-code audit. It follows Individual Times through its template, JavaScript, V1 dispatcher, query application, swimmer service, and repository; checks related cached navigation and analysis consumers; and follows roster removal through authentication, HTTP, service, and persistence calls. Relevant feature, API, security, tenant, backlog, and test documentation was also inspected.

During the original read-only review, no application checkout was executed and no pytest suite or Chromium session was run; no production SQLite database was queried, and no latency or payload-size measurements were made. Test names below are either inspected existing tests, documented existing coverage, or explicitly proposed additions. Historical test counts and performance measurements in repository documentation are not results from this review.

The connected GitHub code-search tool searches the default branch. It was deliberately not used to establish caller absence on `release`. Concrete callers were followed in pinned files; a complete release-branch reference search is a mandatory implementation gate before deleting public/internal functions, parameters, compatibility branches, or shared helpers. **No standalone endpoint or shared function is certified globally unused by this document.**

Use these evidence labels throughout:

- **Verified:** the behavior or mechanism is directly present in the inspected code.
- **Code-derived risk:** the execution path permits the problem, but it has not been reproduced in a running application by this review.
- **Gated:** additional caller, contract, or runtime evidence is required before making the proposed change.

---

## 1. Repository findings

The highest-priority findings are not all performance problems. A cleanup that only removes search requests would leave two important inconsistencies in the same general ownership area.

| Finding | Evidence and significance |
| --- | --- |
| Bulk roster removal does not use the row-scope check used by single removal. | `roster_swimmers_remove_selected()` builds its purportedly scoped roster from `roster_swimmers()`, which does not itself apply coach scope. The authentication guard checks the feature capability, not each submitted swimmer's gender/age. This is a source-inspected authorization gap within a club, not a claim of cross-tenant exposure. [Web][s-swimmer-web] [Service][s-swimmer-service] [Auth][s-auth] |
| Roster removal can commit a subset of the requested set. | `remove_current_roster_swimmers()` reads membership before `BEGIN IMMEDIATE`, intersects requested and existing IDs, and commits the intersection. HTTP prevalidation reduces ordinary missing-ID cases, but the service is not an all-or-nothing operation for concurrent changes or other callers. [Roster service][s-roster-service] |
| Explicit roster selection and result filtering have conflicting responsibilities. | F21 promises exact roster membership without fallback. `active_swimmer_filter_sql()` can fall back to a prior roster even for an explicit key. Detail-result and meet-option queries also invoke that helper using the result-season filter, after the swimmer was selected through a separate roster key. [Feature contracts][s-features] [Scope helper][s-roster-scope] [Repository][s-swimmer-repo] |
| Name search repeats a distributed read unnecessarily. | The input debounces into `loadSwimmers()`, sends `search`, reruns summary queries, replaces `swimmers`, and can reload or clear the selected detail. `displaySwimmers` already exists but simply returns `swimmers`. [Template][s-index] [JavaScript][s-results] |
| Event search has a similar request, but a different presentation dependency. | It reloads detail, while deltas and sparklines live in `resultInsights`, a parallel array indexed by rendered row position. Filtering only the rows would misalign insights unless this relationship is corrected. [JavaScript][s-results] [Template][s-index] |
| Read scope is represented and applied more than once. | `AccessContext` has normalized scope fields and raw permission dictionaries. `execute_query()` applies gender/age restrictions, then application handlers repeat corresponding overrides. Some other checks have independent responsibilities and must remain. [Access][s-access] [Query service][s-query-service] [Application][s-query-app] |
| Read responses are serialized, decoded, modified, and serialized again. | The dispatcher calls `success()`, calls `response.get_json()`, adds effective scope, and calls `json.dumps()`/`set_data()`. The existing response helper can accept metadata before serialization. [Dispatcher][s-dispatcher] [HTTP helper][s-http] |
| Contract-test adaptation hides the actual response shape. | `response_data()` accepts unenveloped responses and automatically substitutes `data.history` for `data`. The analysis contract test therefore asserts a flattened projection rather than the actual outer V1 data structure. [Helper][s-test-helper] [Contract tests][s-api-tests] |
| Some read work retrieves considerably more than its caller needs. | Historical detail fetches the full season membership list to find one eligibility age. Restricted family Group Times options build an unrestricted options list and then build a second restricted list. [Swimmer service][s-swimmer-service] [Roster repository][s-roster-repo] [Query application][s-query-app] [Sheet application][s-sheet-app] |
| Active documentation contains obsolete instructions. | F22/F23 still name removed pre-V1 data routes. The older cleanup roadmap contains separate-worker/two-service promotion directions, while current architecture/API documentation describes integrated processing in one web-server lifecycle. [Features][s-features] [Old roadmap][s-old-roadmap] [Architecture][s-arch] [API][s-api] |

**Recommended direction:** fix authorization and domain-contract inconsistencies first; then remove presentation-only network interactions and redundant transformations. Do not replace Flask, Alpine, SQLite, the query registry, or the current navigation architecture.

---

## 2. Current flow and recommended target

### Individual Times name search

```text
CURRENT
Name input -> 200 ms debounce -> loadSwimmers()
  -> /api/v1/athletes?search=...
  -> authentication + query validation/scope
  -> swimmer summaries -> scoped SQLite aggregation
  -> replace swimmers -> possibly reload/clear detail -> render

TARGET
Roster/gender/age change -> server-authorized swimmer summaries -> swimmers
Name input -> search
swimmers + search -> displaySwimmers -> count, empty state, cards
```

The server continues to determine the authorized dataset. The browser derives which already-authorized cards are visible. The V1 API continues to support `search` independently of the browser.

### Swimmer-detail event search

```text
CURRENT
Event text -> debounce -> complete detail request
  -> result rows + options + per-result classification
  -> results array + separately indexed resultInsights -> render

TARGET
Swimmer/roster/result-season/meet/PB change -> authorized detail request
  -> canonical result rows with associated display insights
Event text -> derive visible rows -> desktop and mobile render
```

Only event-name presentation search moves locally. Season, meet, PB, historical age, standards, and permissions do not migrate to JavaScript in this plan.

### Roster removal

```text
CURRENT
Single removal -> row-scope check -> forwarding service -> batch removal
Bulk removal   -> membership-only check -> forwarding service -> batch removal
Batch service  -> read IDs -> intersect -> begin transaction -> commit subset

TARGET
Single ID or ID set -> same server-owned authorization and membership rules
  -> validate complete request within the transaction boundary
  -> remove exactly the authorized requested membership set, or remove nothing
```

### V1 read response

```text
CURRENT
Domain data -> jsonify -> decode response -> append scope -> encode response

TARGET
Domain data + response metadata -> existing success helper -> jsonify
```

These are contained changes to existing paths, not parallel replacement systems.

---

## 3. Work packages and execution order

The folder prerequisite and C01–C11 implementation are recorded above. The priorities below preserve the original implementation order, not measured production incident severity.

| ID | Priority | Outcome | Risk / sequencing |
| --- | --- | --- | --- |
| C01 | P0 | One authorized, atomic single/bulk roster removal operation | Security-sensitive; first |
| C02 | P1 | Contract tests expose the actual V1 envelope and history nesting | Before API/scope changes |
| C03 | P1 | Exact roster selection; result filters do not reselect membership | Shared-rule impact; before repository optimization |
| C04 | P1 | Name search makes no athlete-list or detail request | Small frontend change; keep server scope unchanged |
| C05 | P1 | One owner for list/detail/navigation requests; stale work cannot publish | Same frontend files; serialize with C04/C06 |
| C06 | P2 | Local event search without a parallel row-index insight array | After C05; preserve result-domain filters |
| C07 | P1 | Construct V1 read envelopes once | Small independent backend change after C02 |
| C08 | P2 | Apply effective query filter scope once; avoid discarded options work | Security-sensitive; after C02/C03 |
| C09 | P2 | Remove whole-roster reads for one historical swimmer and other avoidable work | After scope correctness is established |
| C10 | P2 | Restore SQL/service ownership in touched roster identity paths | Separate from C01's urgent behavior fix |
| C11 | P2 | Active documentation reflects the actual architecture; durable guide lessons | Update alongside changes, finish at integration |

### Orchestration rules

Use small vertical changes, each with its own failing regression, implementation, deletion pass, and acceptance evidence. Do not create one giant cleanup patch.

An appropriate merge sequence is:

```text
C01
  -> C02
  -> C03
  -> C04 -> C05 -> C06
  -> C08 -> C09 -> C10

C07 can proceed independently after C02.
C11 accompanies each behavior change and closes the integrated handoff.
```

The arrows are merge coordination, not a demand to wait unnecessarily between independent investigations. C04's source-only frontend design can be prepared while C03 is verified. However, do not let two agents edit `static/results.js` simultaneously, or independently redesign `src/swimresults/athletes/service.py` and its roster semantics. An integrator owns overlapping files and contract decisions.

Before every package, search only its relevant callers and tests, then expand if an actual dependency requires it. Do not preload imports, migrations, exports, and all historical documentation merely because they exist.

---

## C01 - Make roster removal scoped and all-or-nothing

### Repository findings

**Verified:** `src/swimresults/athletes/profiles/web.py:roster_swimmer_remove()` checks `scope_allows_form(existing, ...)` before removal. `roster_swimmers_remove_selected()` does not. Its `scoped_roster` variable is built from `roster_swimmers()`, whose responsibilities are roster selection and row preparation, not authorization. The roster page separately filters that same service output, so the service's name must not be interpreted as a security guarantee. [Web][s-swimmer-web] [Service][s-swimmer-service]

**Verified:** `src/swimresults/access/web.py` places both endpoints in the meet-management capability set. `coach_scope_allows_endpoint()` checks `can_manage_meets` for that set. It does not validate the submitted swimmer IDs against gender/age scope. The later removal service also has no such scope check. [Authentication][s-auth] [Roster service][s-roster-service]

**Verified:** the removal service computes `requested_ids & existing_ids`, starts a transaction after its reads, and commits those matching rows. **Code-derived risks:** a restricted coach can submit a different in-club roster member through the bulk path; a membership change between validation and mutation can produce a partial removal followed by an HTTP error. Neither scenario was executed in this review.

### Recommended target and concrete changes

Treat this as a correctness/security fix, not cosmetic deduplication. Preserve refreshed authentication and CSRF in the HTTP layer. Make single and bulk removal use the same scope predicate and the same all-or-nothing membership operation; a single removal is a singleton set.

First add a focused regression that submits a mixed authorized/unauthorized set through the bulk endpoint as a restricted coach with meet-management permission. The request must fail without changing any membership. Reuse the existing championship-age semantics, including DOB-based calculations, rather than replacing them with a simplistic numeric-age check.

For mutation, begin the transaction before reading and validating the membership set that will be changed. Validate every requested ID before the first deletion. If any requested member is missing or disallowed, remove nothing. Return a complete success set only after commit. Resolve scope-relevant row data consistently with that transaction where concurrent profile changes could invalidate the decision.

Do not make the domain service read Flask `g` or `request`. Pass only server-derived scope inputs through the existing ownership boundary. Search for a suitable shared scope predicate first. When extraction is needed, move the existing rule to one meaningful owner instead of creating a second rule or a generic authorization framework.

### Delete / consolidate

Consolidate divergent single/bulk row authorization. Remove intersection-as-partial-success behavior from this operation. After checking all callers, bypass and delete `swimresults.athletes.profiles.service.remove_roster_swimmers()`, which only forwards to `remove_current_roster_swimmers()`, unless the completed design gives that function a real responsibility. Do not keep a compatibility alias simply to avoid updating imports.

### Preserve

Remove only current roster membership. Preserve swimmer identity, USA ID, history, results, grants, entries, other rosters, owner Archive behavior, and audit meaning. Preserve established HTTP error distinctions where they are intentional; do not turn this into a V1 migration of HTML roster commands.

### Verification

Use real SQLite and Flask tests for authorized singleton and batch success; wrong gender; wrong championship age group; a mixed-scope batch; missing member; a member removed by another connection before the operation validates; absent current roster; and transaction rollback on failure. Verify protected rows from a fresh connection. Include a two-club fixture with overlapping local IDs. Verify CSRF and insufficient capability rejection separately.

The inspected browser bulk test opens the confirmation dialog and cancels; it does not itself prove mutation authorization. Keep its UI coverage and add mutation coverage rather than assuming the dialog is a security boundary. [Browser tests][s-browser-tests]

---

## C02 - Stop test helpers from concealing API contracts

### Repository findings

`tests/_query_helpers.py:response_data()` accepts both V1 and unenveloped responses, and returns `data.history` automatically whenever history exists. `test_swimmer_analysis_contract()` calls the current V1 endpoint but asserts the flattened history shape because of that helper. This does not prove the outer envelope or the coexistence of `data.results` and `data.history`. Other suites may already test envelopes; this finding concerns these specific assertions. [Helper][s-test-helper] [API tests][s-api-tests]

### Recommended target

```text
CURRENT: HTTP response -> permissive helper -> conditionally flattened payload
TARGET:  HTTP response -> assert V1 envelope -> explicitly select data or data.history
```

Search every `response_data()` caller. Update each to identify the actual contract it is testing. Prefer explicit envelope assertions in contract tests; a retained shared helper must enforce one V1 success shape and return `data`, not silently select a projection. Tests of errors should assert the error envelope intentionally, not inherit success-helper behavior.

For swimmer history, assert the actual outer data structure, then inspect `data['history']`. Verify its swimmers/results relationship and privacy restrictions as well as its existing chart fields. Preserve the detailed result-field assertions already present.

### Delete / consolidate

Delete automatic history flattening. Delete permissive acceptance of legacy unenveloped responses from V1-success assertions once callers have been migrated. Keep tests for genuine remaining HTML/non-V1 endpoints separate instead of forcing them through a renamed compatibility helper.

### Preserve and verification

Keep versioned input validation, exact public fields, error codes/status, request IDs, effective scope, and no-store headers. Add direct API tests proving `search` and `event_search` remain supported even after the browser stops sending them. Test an empty search and representative substring filtering within a populated authorized roster; include an out-of-scope swimmer whose name would otherwise match.

Do not delete the existing repository-mocked swimmer service tests merely because integration coverage is stronger for SQL. They are supplementary unit tests. Their injected `*_fn` arguments are actual test consumers, not proven obsolete parameters. [Service tests][s-swimmer-tests]

---

## C03 - Separate exact roster membership from result filters

### Repository findings

F21 explicitly says selected rosters are exact and do not silently fall back. However, `active_swimmer_filter_sql()` searches for a prior roster whenever it cannot find the requested season/course. It does this for explicit selections as well as defaults. `results_page()` also inserts the current roster option when it is not configured, making the unconfigured selection a real UI path. [Feature contract][s-features] [Scope helper][s-roster-scope] [Page adapter][s-swimmer-web]

There is a second responsibility conflict. `fetch_swimmer_detail()` validates the swimmer using `roster_key`, but `fetch_swimmer_detail_results()` and `fetch_swimmer_result_meets()` independently call the active-roster helper using `season_key`'s result-season values. With no result season, the helper uses the default current roster. **Code-derived risk:** a historical roster member or transferred athlete with visible historical results may lose rows/options because a presentation result filter silently imposes a different membership test. [Service][s-swimmer-service] [Repository][s-swimmer-repo]

### Recommended target

```text
Selected roster -> exact membership + coach/family object authorization
Authorized swimmer + scoped visible result facts
  -> result season/course/meet/event/PB filters -> rows and available options
```

Reproduce both issues with minimal real SQLite fixtures before changing shared code. Explicit missing/unconfigured roster selection must produce the documented empty list, and an invisible detail ID must retain the documented not-found behavior. Do not mask the inconsistency by removing the unconfigured option or changing the feature documentation to describe accidental fallback.

Inventory every caller of `active_swimmer_filter_sql()`. Separate explicit exact roster selection from any intentionally supported implicit-default fallback. Reuse existing roster lookup/predicate responsibilities; do not add an entire second roster service or an expanding set of Boolean compatibility flags.

For detail results, verify that object membership/authorization has already been established by the owning service and query path. Remove the result-season-driven membership re-selection from that path only after confirming direct repository consumers. Result season should filter result facts, not determine a second authorized roster. Keep result grants and the tenant-scoped logical views as the visibility boundary.

### Delete / consolidate

Remove silent prior-roster substitution for explicit Individual Times selections. Remove the second membership interpretation inside the authorized detail-result/options path when caller verification confirms it is redundant. Do not delete the shared helper wholesale: other domains and implicit selections need their own contract review.

The helper's no-connection/missing-table `1 = 1` branch is a separate **gated** compatibility investigation. Current architecture requires schema 30 and request-local aliases, but that alone does not prove offline/test callers are absent. This review does not establish a production fail-open exploit through that branch.

### Preserve and verification

Keep archive exclusions, zero-result roster members, historical eligibility ages, scoped 404s, and August/September/date distinctions. Do not confuse roster course type (`short`/`long`) with result course (`Y`/`S`/`L`, legacy `M`).

Add fixtures for configured empty roster; missing explicit roster with a populated previous roster; historical selected member absent from the current roster; visible results in a season with no corresponding membership; archived member; negative/missing eligibility age; and granted results after transfer. Assert result season changes never change the sidebar membership or selected swimmer. Existing browser tests for two configured rosters and All seasons remain necessary but do not cover these cases. [Existing browser coverage][s-browser-tests]

---

## C04 - Make Individual Times name search purely local

### Repository findings

The unsearched athlete-list request returns the selected, server-scoped summary list without pagination. Summaries include names and counts, not the full result history. The template already uses `displaySwimmers` for the count, empty state, and cards. The query service rejects oversized nested output rather than silently truncating it. [Repository][s-swimmer-repo] [Service][s-swimmer-service] [Query limit][s-query-service] [Template][s-index]

This establishes completeness for a successful response at this snapshot. It does **not** establish the largest production roster size or prove that 50,000 nested items is an appropriate interactive browser budget. Before release, record authorized row count and response bytes for representative large rosters without exporting private rows. The historical roster counts in old documentation are not a current benchmark.

### Concrete changes

In `templates/index.html`, replace the existing name input with:

```html
<input name="search" type="search" placeholder="Name" x-model="search">
```

In `static/results.js:swimmerQuery()`, remove only the `search: this.search.trim()` member. Keep `gender`, `roster_key`, and repeated `age_group` parameters and `SwimLib.clubUrl()`.

Replace the existing getter rather than adding a second array:

```javascript
get displaySwimmers() {
  const query = this.search.trim().toLocaleLowerCase();

  if (!query) {
    return this.swimmers;
  }

  return this.swimmers.filter((swimmer) =>
    String(swimmer.name || "").toLocaleLowerCase().includes(query),
  );
},
```

This is a proposed change against the inspected code, not an applied or browser-tested patch. There is no need for another search helper, provider, watcher, cache, request, or `filteredSwimmers` state variable.

### Explicit behavior decision

Recommended behavior: typing a name changes card visibility only. A selected swimmer remains selected when its card is hidden by search. Changing server-backed scope can still clear that selection when the athlete is no longer returned. This intentionally removes the old incidental selection loss caused by replacing the list with search results; record this expectation in the feature contract and browser test.

Search is trimmed, case-insensitive, literal name substring matching. Keep it name-only, consistent with this control's placeholder and existing server predicate. The separate Roster page's name-or-USA-ID search is a different feature. SQL `LIKE` treats `%` and `_` as wildcards; the proposed browser search treats them literally. Preserve API `LIKE` behavior and explicitly test/document the browser's literal semantics rather than pretending the two are identical for all Unicode and wildcard input.

### Delete / consolidate

Delete the input's search debounce/request handler and the browser's search query parameter. Delete any search-specific test expectations of an athlete fetch only after locating them. Do not add a debounce to the local getter.

There is no dedicated search-only AbortController in the inspected component. Do not claim one can be deleted. Its initialization and detail controllers still protect legitimate loads; C05 addresses their remaining ownership problems.

### Preserve

Keep server reloads for roster/gender/age, V1 `swimmer.list.search`, its validation/service/repository implementation, row cap, and contract tests. Keep search out of the URL and family-share scope. `applyNavigationUrl()` already resets transient search; do not create another navigation model. The API remains responsible for all future authorization checks; local filtering only operates on data already delivered under that authorization.

### Verification

Assert case-insensitive matching, surrounding whitespace, no matches, missing name robustness, clearing search, zero-result members, and selected-detail preservation. Count both athlete-list and selected-detail requests after initial loading has settled: typing and clearing must add **zero** requests. Change roster/gender/age while search is present and verify a legitimate server reload followed by local filtering of the newly authorized list. Exercise direct, dynamic, cached, mobile, and family/scoped-coach entry paths under actual CSP.

---

## C05 - Give real requests and navigation one clear owner

### Repository findings

`loadSwimmers()` uses the component's initialization/lifetime signal. Unlike `loadDetail()`, it has no per-replacement request identity or abort controller. Two real scope changes can therefore complete out of order and publish the older list. This is a code-derived stale-state risk, not evidence of cross-tenant access.

`closeSwimmer()` and `handleRosterSeasonChange()` clear state without invalidating an already-running detail request. A late response can repopulate detail state after the user closes or changes context. `destroy()` does invalidate detail work, but closing a detail is not component destruction.

`applyNavigationUrl()` reloads the list and then selects the URL swimmer. If a swimmer is already selected, `loadSwimmers()` can first load detail and `selectSwimmer()` can load it again. On a newly loaded Team Results root, the workspace starts Alpine initialization and then applies the navigation URL; `resultsApp` does not have the initialization-readiness coordination present in `spreadsheetApp`. These are duplicate/racing load opportunities to reproduce with request-count tests. [Results][s-results] [Workspace][s-team] [Sheet][s-sheet]

### Recommended target

Separate state transitions from their effects. List loading should own list retrieval and the validity of the selected ID, not automatically initiate another detail load every time a caller asks for a list. The action applying a new roster/age/navigation selection should decide once whether detail must be fetched, preserved, or cleared.

Use one latest-request ownership rule for list replacements and retain the existing detail ownership rule. A replacement request needs a narrowly scoped controller or identity check; it does not need a global request manager or cache. Capture the requested scope/ID and prevent stale success, error, and `finally` handlers from changing newer state. Closing/changing a selected swimmer must abort/invalidate pending detail and leave loading/error/insight state coherent.

Make URL application and initialization share the component's existing state interpretation rather than maintaining two subtly different parsers. Establish readiness once. A fresh component should not fetch from both initialization and navigation application for the same effective state. Cached activation should apply the destination URL once and issue only loads actually required by its changed server scope.

### Delete / consolidate

Remove implicit duplicate detail loads and duplicated URL-to-results-state assignments. Remove state resets that exist solely to repair those duplicate paths once the new transition is covered. Preserve response validation for genuinely invalid season/meet selections until the server's normalization contract is explicitly changed; do not silently delete the corrective reload branches.

### Preserve

Do not replace `static/team_results.js` or `static/dynamic_pages.js`. Preserve cached DOM roots, cross-view default resets, browser Back/Forward, modified-link clicks, selection links, share-context refresh, and unsaved meet-entry navigation guards. The shell replacement path deliberately updates history before initializing Alpine; retain that ordering. Preserve direct-page saved preferences versus deliberate cross-view filter resets in Group Times.

Do not remove Group Times' existing `activeResultsKey`, `loadedResultsKey`, virtualization, or request controls without tracing their consumers. This review did not inspect the entire grid generator. Its edited entries and `originalMeetEntries` baseline have genuinely different lifecycles and must not be collapsed merely because they resemble duplicate state.

### Verification

Delay two real responses so the older scope completes last. Assert only the newest scope controls the list, count, selection, detail, loading, and error UI. Close detail during a request and change roster during detail loading; verify late work cannot republish. Count requests on direct load, first dynamic entry, first cross-view entry, cached return, same-view URL change, and Back/Forward. A selected URL swimmer should cause one required detail fetch, not a duplicate caused by orchestration. Repeated equivalent state application must not create a redundant cascade.

---

## C06 - Move Event Search locally and remove positional insight coupling

### Repository findings

Detail returns all results matching the selected server-backed result filters, subject to the query response bound. `available_season_options` is computed separately; `available_meets` uses swimmer/result-season scope, not event text, selected meet IDs, or PB filtering. Thus those option lists do not inherently need another request when only event text changes. [Service][s-swimmer-service] [Repository][s-swimmer-repo]

However, the template renders `(result, idx) in results` in both desktop and mobile views, then looks up deltas and sparklines through `resultInsights[idx]`. `rebuildResultInsights()` constructs that separate array. Returning a filtered `results` list while keeping original insight indexes would attach the wrong values to some rows. [Template][s-index] [JavaScript][s-results]

### Recommended target and concrete changes

Keep `detail.results` as the canonical collection for the selected server scope. Associate each row's computed insight with that row once when a successful payload is accepted. Prefer enriching that canonical browser-owned row with a small display-insight field over maintaining a second positional array. Do not mutate persisted data or change the API response contract.

Adapt the existing coherent insight calculation to assign its output to those rows. Keep its chronological/round ordering and last-five-swims behavior. It should run once per accepted server dataset, not as an expensive getter separately for every template cell.

Add a derived `displayResults` getter that returns canonical rows matching trimmed, case-insensitive literal `event_name` text. Update both desktop and mobile loops and their empty states. Change insight accessors to receive the result row rather than the displayed index. Remove the event input's debounce/load handler and remove `event_search` from the browser's detail query.

Filtering an event name retains all rows of that matching event name. Nevertheless, prove that event/course grouping, PB scope, tied times, and round ordering retain the intended interpretation before merging. Avoid silently changing the existing definition of an insight group just because API PB partitioning uses a different identity representation.

### Delete / consolidate

Delete the local `resultInsights` state array, its clearing/synchronization assignments, and index-based row association once all consumers have migrated. Retain or rename the existing insight builder only as the one computation owner; do not add another competing implementation. Delete event-search-triggered requests, not the detail loading lifecycle.

### Preserve

Keep `event_search` in the V1 registry, schema validation, application, service, repository, and API tests. Keep result season, meet set, PB-only filtering, historical ages, canonical standards, server options, and authorized roster membership server-owned. PB SQL currently selects tied fastest positive times within the selected filtered scope; do not replace it with a new browser PB algorithm.

Do not remove the analysis panel's request by handing it the currently filtered result table. `analysis.js` requests `include=history,standards` and consumes an event-specific history/standards projection. The selected table may be narrowed by season/meet/PB and is not automatically an equivalent analysis dataset. [Analysis consumer][s-analysis] [API contract][s-query-doc]

### Verification

Use multiple events and courses with interleaved rows, same-day prelim/final results, missing/invalid times, PB ties, and historical ages. Search, clear, and change result filters. Assert every visible row keeps its correct delta, sparkline, badges, and analysis target in desktop and mobile layouts. Assert event text adds zero detail/list requests, while server-backed controls still issue the necessary requests. Record representative detail row counts/bytes; do not broaden server scope to force local search to work.

---

## C07 - Build read envelopes before serializing

### Repository findings and concrete change

The dispatcher currently serializes a successful response and immediately decodes it solely to add `effective_scope`. Extend the existing helper, preserving its positional `status` contract:

```python
def success(data, status=200, *, meta=None):
    response_meta = dict(meta or {})
    response_meta["request_id"] = g.api_request_id
    return jsonify(data=data, error=None, meta=response_meta), status
```

Then construct scope metadata in the dispatcher before calling it:

```python
data = execute_query(
    get_results_db(), query_type, inputs.arguments(), access
)
return success(
    data,
    meta={
        "effective_scope": {
            "club": access.club_slug,
            "gender": access.gender,
            "age_group": access.age_group,
            "season_id": access.season_id,
        }
    },
)
```

These are proposed snippets against the inspected helper/dispatcher. Search all `success()` callers before implementing to preserve status/header behavior. `request_id` remains server-owned and cannot be overwritten through caller metadata. [Helper][s-http] [Dispatcher][s-dispatcher]

### Delete / consolidate

Remove the dispatcher's `response.get_json()`, metadata mutation of an already-built response, `response.set_data(json.dumps(...))`, and now-unused `json` import. Add no new envelope class, adapter chain, or response wrapper.

### Preserve

Keep `api_response()`'s framework/authentication error normalization, X-Request-ID, no-store, and safe unexpected-error messages. `src/swimresults/access/web.py` actually returns unenveloped authentication errors, so error normalization is not a presumed obsolete compatibility shim. The after-request success-envelope inspection is a separate gated optimization: remove it only after an inventory of every V1 success producer proves it unnecessary. This first change removes the dispatcher's encode/decode cycle, not every JSON parse in the application.

### Verification

Run strict C02 assertions on list/detail/history and non-query success endpoints. Verify exact status, MIME type, envelope fields, effective scope, request-ID agreement, Unicode names, and headers. Run authentication, malformed-input, unsupported-method, missing-route, CSRF, size-limit, throttling, and unexpected-error contract coverage. Do not require byte-for-byte JSON key ordering unless it is explicitly a contract.

---

## C08 - Establish one effective query-filter scope

### Repository findings

`execute_query()` already overrides accepted gender/age inputs using normalized `AccessContext` fields. The swimmer-list, swimmer-detail age selection, Group Times, and relay application paths also inspect raw permission dictionaries and perform corresponding overrides. This duplicates policy knowledge and keeps several representations of the same effective restriction alive. [Service][s-query-service] [Access][s-access] [Application][s-query-app]

The responsibilities are not all duplicates. Swimmer detail has no `gender` input in its registry spec; its object-level gender check is still required. Family Group Times season authority, feature capabilities, family endpoint scopes, and meet-entry edit capability also remain separate obligations. `spreadsheet.application.scoped_meet_payload()` is used by both read and save paths, so it cannot be weakened merely because one query caller is already restricted. [Registry][s-registry] [Sheet application][s-sheet-app]

### Recommended target

For registered reads, let the query boundary own effective filter intersection, using the existing normalized access fields. Application handlers consume that validated effective selection rather than repeating raw-dictionary precedence rules. Keep object authorization explicit; where the parent and coach checks truly express the same normalized gender/age predicate, consolidate them into one check without deleting the check itself.

Do not introduce a new permission class, query strategy, or scope cache. Do not remove raw `AccessContext` fields until all command, HTML, and query consumers have been examined. Tightening the query path first is preferable to a cross-application access-model rewrite.

One directly removable call is in `spreadsheet_options()`: it builds unrestricted `season_options(connection)`, then replaces it with `season_options(connection, allowed_season_id=...)` for a restricted family link. Determine the authoritative family season first and call the existing function once. The function invokes `fetch_spreadsheet_season_courses()` on each call and rebuilds pairs/labels, so the first computation is discarded in that branch. Preserve the current allowed-season filtering and option semantics. [Query application][s-query-app] [Option builder][s-sheet-app]

### Delete / consolidate

Delete repeated gender/age overrides only where the dispatcher/normalized context provably guarantees the same restriction. Delete the discarded unrestricted options computation. Do not delete family season enforcement, scoped object 404s, command-side validation, or privacy serialization.

### Verification

Compare populated pre/post responses for owner, unrestricted coach, gender-scoped coach, age-scoped coach, pending/read-only coach, and each family scope. Supply conflicting client filters; authoritative restrictions must win exactly as before. Verify detail access with a forbidden gender even though detail has no gender parameter. Exercise entry saves and exports separately where they consume shared scope code. Use fresh requests after scope changes and family-link revocation; no scope may be cached across authorization changes.

---

## C09 - Remove unnecessary read work inside the corrected scope

### Repository findings

Historical `fetch_swimmer_detail()` calls `list_season_members()` and scans for one swimmer. That repository function selects every matching member's names, USA ID, profile fields, source URL, and membership metadata to answer a question that needs one eligibility age. The summary path also loads a full historical membership list to build an age map. [Service][s-swimmer-service] [Membership query][s-roster-repo]

The detail service retrieves results and option lists before rejecting a swimmer with an error status. `fetch_swimmer_summary_rows()` constructs two optional predicates by replacing whitespace-sensitive occurrences of `GROUP BY` in a SQL string. These are local avoidable-work/readability issues, not a reason for a generic query framework. [Service][s-swimmer-service] [Repository][s-swimmer-repo]

### Recommended target

After C03 establishes exact membership semantics, include the needed selected-membership eligibility age in the existing scoped swimmer-row projection, or use an existing appropriately bounded lookup if the caller search reveals one. Prefer extending the row already being loaded to adding another request, cache, or redundant repository layer.

For summaries, consider projecting the selected membership age in the existing query instead of separately retrieving all profile rows. Prove that any join is one-to-one in the selected roster; a naive join can multiply result/event/meet aggregates. Preserve counts exactly. A narrowly scoped subquery may be clearer than changing aggregate cardinality.

Move the known-error-status rejection before result/options retrieval once the swimmer row is available. Do not treat a zero-result swimmer as unavailable: that is an intentional visible roster member.

In the touched summary query, build an explicit list of WHERE clauses and bound parameters instead of inserting predicates using `query.replace('            GROUP BY', ...)`. Keep it local, consistent with the clause-list style already used by the detail-result query.

### Delete / consolidate

Remove the full-member lookup and Python scan/map only in paths that no longer need them. Keep `list_season_members()` itself for actual roster consumers. Remove late work for known-rejected swimmer rows. Remove whitespace-dependent SQL surgery; add no generic SQL-builder dependency.

### Preserve and verification

Preserve missing/negative historical eligibility behavior, current DOB-based ages, classification inputs, sorting, empty rosters, status rules, and private-field stripping. Verify identical counts and rows for swimmers with many results, multiple memberships, no results, archived status, and granted history. Use disposable real SQLite fixtures to count relevant reads and compare projections. Do not claim a total query-count reduction before measuring helper lookups and scoped-view behavior as well as the obvious SELECTs.

---

## C10 - Restore persistence ownership in touched identity paths

### Repository findings

The guide says SQL belongs in repositories. `swimresults.athletes.profiles.service._ensure_unique_identity()` directly selects swimmers, profiles, and Archive membership; `swimresults.athletes.rosters.service._all_identity_rows()` performs a related identity read. Both functions also participate in meaningful but not identical workflows. Manual creation, authoritative season correction, archived restoration, and result-import matching must not be collapsed into one policy merely because some SQL is similar. [Guide][s-guide] [Swimmer service][s-swimmer-service] [Roster service][s-roster-service]

### Recommended target

Move the directly touched SQL into the responsible repository while leaving identity decisions in the service. Search existing repository identity projections first; extend/reuse one only when its row contract and visibility match. A repository function that performs the actual persistence read earns its existence. A service wrapper that merely forwards to it does not.

Keep the existing mutation transaction owner clear. Do not add commits to newly extracted repository reads/writes, introduce a generic unit-of-work abstraction, or combine this structural extraction with an identity-matching redesign. C01's urgent fix should not wait for this package.

### Delete / consolidate

Delete inline SQL from the moved service path and unused imports. Consolidate truly identical row-selection knowledge only after verifying all fields, archive treatment, ordering, and callers. Do not create a common identity service that changes restoration or import rules by accident. Do not retain re-exports of moved functions after callers are updated unless a real contract requires them.

### Preserve and verification

Protect duplicate USA-ID rejection, name/gender/DOB collision rules, preferred-name behavior, current-roster requirements, owner-only restoration, and atomic profile/membership writes. Use real SQLite integration tests for each touched workflow. Characterize errors and rollback before extraction, then compare behavior after. Leave imports' D1/E2 identity handling and persisted source-path evidence alone.

---

## C11 - Remove documentation sediment and teach the durable lessons

### Repository findings

`docs/features.md` F22 and F23 still cite removed `/api/swimmers/...` routes, while the registry and current query reference expose V1 athlete endpoints. The earlier cleanup roadmap combines historical implementation narrative with now-obsolete separate-worker/two-service operation instructions. Current API/architecture documents describe processing owned by the web-server lifecycle. [Features][s-features] [Registry][s-registry] [Query reference][s-query-doc] [Roadmap][s-old-roadmap] [Architecture][s-arch]

The guide already requires unused-code deletion, progressive disclosure, scoped data, and lifecycle cleanup. It does not state the local-derived-presentation/no-unnecessary-network principle as explicitly as this task requires. [Guide][s-guide]

### Recommended changes

Correct active F22/F23 endpoint descriptions to the existing V1 contracts; distinguish the detail `results` projection from `include=history,standards`. Update F21/F22 with the decisions made in C03/C04/C06, not accidental implementation behavior.

Clearly label historical delivery reports and remove obsolete operational instructions from the active reference path. Prefer moving the old roadmap to the repository's established historical-document location after checking inbound links, with one concise current pointer, rather than writing a second competing active roadmap. Preserve useful migration history; do not rewrite old measured results as current evidence.

Keep generated `docs/query-api.md` derived from the registry using the existing script. A frontend search change does not justify deleting its documented API input. Update the acceptance matrix with actual new tests after implementation, not proposed names presented as existing coverage.

The generic unresolved CSP issue in `docs/bugs.md` must remain open unless a specific remaining interaction is reproduced and resolved. This review is not evidence that the issue is fixed. Update only relevant completed backlog items, following the guide's terse format. [Backlog][s-bugs]

### AGENTS.md improvement

Add the following concise guidance in an appropriate existing section of all three guides, without copying this document or recording task history:

> Prefer simplifying or replacing an existing execution path over adding a parallel one. When a change supersedes code, check callers and contracts, then remove obsolete handlers, requests, state, branches, and implementation-specific tests in the touched area.
>
> When the browser already holds the complete authorized dataset for a presentation-only interaction, derive search, sort, and display state locally. Preserve server-side scope and independent API contracts, and test that the interaction issues no unnecessary request across direct and dynamic navigation.

Verify `AGENTS.md`, `CLAUDE.md`, and `Gemini.md` remain byte-identical. Do not duplicate the existing security or offline-migration sections merely to make this addition longer.

---

## 4. What is unnecessarily complex, and what is not

The cleanup target is responsibility duplication, not every abstraction or state field.

| Remove or simplify in the reviewed boundary | Keep unless separately justified |
| --- | --- |
| Name/event text causing another authorized data fetch | Server authorization and server-backed roster/result-domain selection |
| Parallel row-index insight state | One computation of nontrivial per-row insights per accepted dataset |
| Implicit detail reloads from multiple callers | Abort/invalidation protection for real requests |
| Repeated query gender/age overrides | Object-level scope, family season authority, and command validation |
| Serialize/decode/reserialize just to append metadata | Shared V1 error normalization for Flask/auth/framework failures |
| A full roster identity read for one historical eligibility age | Roster-list queries used by actual roster workflows |
| Permissive legacy-shape adaptation in V1 tests | Intentional remaining HTML commands and downloads |
| Divergent single/bulk removal validation | Distinct domain rules for Archive, roster removal, identity correction, and grants |
| Stale active route and worker directions | Historical migration evidence clearly separated from live instructions |

The architecture already contains important simplifications. It uses one detail/history backend projection rather than a separate analysis backend; durable import review uses saved projections; the server owns its import-processing lifecycle; Group Times and exports have intentional shared eligibility rules. Preserve those accomplishments rather than reconstructing the older six-phase cleanup as new work. [Architecture][s-arch] [API][s-api]

---

## 5. Gated deletion inventory

These are investigation targets, **not authorized blind deletions**.

| Candidate | Evidence available | Gate before deletion |
| --- | --- | --- |
| `swimresults.athletes.profiles.service.remove_roster_swimmers` forwarding function | Definition and web callers inspected | Search all release callers/tests; update them or give the function a real boundary responsibility |
| Raw scope dictionaries on `AccessContext` | Duplicate normalized/raw representations inspected; sheet command consumer exists | Migrate all relevant read/command/HTML consumers before dropping fields |
| `active_swimmer_filter_sql` schema-availability/no-connection bypass | Branch verified | Enumerate runtime, offline-upgrade, and test callers; prove supported schemas and failure contract |
| `api_response` successful-envelope repair | Branch verified, producer completeness not established | Inventory every V1 success producer and framework behavior; retain error normalization |
| Additional frontend storage/URL compatibility | Some legacy saved-selection and alias handling inspected in `sheet.js` | Establish current bookmark/storage/product requirements; browser/server same-release policy does not erase persisted browser state |
| Tracked root `.coverage` | Git tree records a coverage file | Inspect tracked references and ignore policy without reading private artifacts; untrack only if it is generated output, not a required fixture |
| Old documentation paths | Specific stale route/worker text verified | Check inbound links and active-reference status; archive history, do not erase supported-upgrade knowledge |

Do not delete `src/swimresults/platform/legacy_namespace.py`, historical migrations, canonical result sources/grants, private saved parser artifacts, or import retry state as part of this plan. Their documented responsibilities are independent of the obsolete browser interactions being removed. Do not inspect or copy credentials, databases, retained uploads, or source evidence into this handoff.

---

## 6. Implementation investigation and deletion checklist

The following are commands for the receiving agent's release-based checkout. They were **not executed during this review**. Preserve unrelated worktree changes and do not switch a dirty checkout destructively.

```bash
# Confirm the intended baseline and read the current guide first.
git branch --show-current
git rev-parse HEAD
cat AGENTS.md

# Targeted frontend consumers and navigation ownership.
rg -n 'swimmerQuery|loadSwimmers|displaySwimmers|eventSearch|resultInsights|applyNavigationUrl' \
  static/results.js static/team_results.js static/sheet.js \
  templates/index.html tests/test_browser_workflows.py

# Roster mutation and scope ownership.
rg -n 'remove_roster_swimmers|remove_current_roster_swimmers|scope_allows_form' \
  src/swimresults/athletes src/swimresults/access tests

# Shared roster predicates and direct detail-query consumers.
rg -n 'active_swimmer_filter_sql|fetch_swimmer_detail_results|fetch_swimmer_result_meets|list_season_members' \
  src/swimresults/shared src/swimresults/athletes src/swimresults/meets src/swimresults/results src/swimresults/imports tests

# Query contracts, scope consumers, and test adaptation.
rg -n 'swimmer\.list|swimmer\.detail|event_search|effective_scope' \
  src/swimresults/api src/swimresults/athletes docs/api-v1.md docs/query-api.md tests
rg -n '\bresponse_data\b' tests
rg -n 'parent_permissions|coach_scope|execute_query|scoped_meet_payload' \
  src/swimresults/api src/swimresults/meets src/swimresults/results src/swimresults/access tests
rg -n '\bsuccess\(' src/swimresults/{api,athletes,meets,imports,results,access} tests
```

For every removal, record: the responsibility being removed; the callers checked; the surviving independent contract, if any; and the test proving the desired behavior rather than the old call sequence. Expand searches beyond the listed directories when imports, registrations, scripts, or tests reveal an additional consumer. A zero-result limited search is not proof of repository-wide absence.

Before deleting an API input or endpoint, also inspect the registry, generated query reference, route registrations, access matrix, and external-consumer documentation. An intentionally documented V1 capability remains a responsibility even when no current browser caller uses it.

Do not convert all checks into a large new static-analysis framework. Existing `rg`, real SQLite tests, Flask integration tests, and browser request observation are sufficient for these packages.

---

## 7. Verification plan

### Existing coverage to preserve

The following specific tests were inspected in source: `ApiContractTests.test_swimmers_contract`, `test_swimmer_detail_contract`, and `test_swimmer_analysis_contract`; the small `SwimmerServiceTests` suite; and these browser tests:

```text
test_individual_times_filters_entry_gender_and_upload_navigation
test_individual_times_zero_result_swimmer_and_roster_navigation_are_isolated
test_individual_times_all_seasons_applies_on_first_change
test_individual_times_roster_selector_changes_exact_membership
test_switching_team_result_views_resets_page_filters
test_filters_accessibility_and_mobile_results_reset_across_cached_views
test_mobile_team_results_switch_hides_previous_view
test_roster_table_filters_continuous_scroll_and_bulk_confirmation
```

Additional relevant suites and test names are mapped by `docs/feature_test_matrix.md`, including registered-query family access, championship ages, saved-history consistency, removal/history preservation, and populated analysis. Their bodies were not all inspected in this review. Confirm current collection before relying on exact node IDs. [Acceptance matrix][s-matrix]

### New regression requirements

| Area | Required proof |
| --- | --- |
| Removal authorization | Restricted coach cannot remove a wrong-gender/wrong-age member through bulk submission; a mixed set removes nothing |
| Removal integrity | All requested current memberships are removed or none are; identities/history/other clubs remain unchanged |
| Exact roster selection | Missing/empty explicit roster never substitutes a populated prior roster |
| Independent result scope | Historical result filtering does not impose a second roster-membership selection |
| Name search | Correct local matching/count/empty state/selection behavior, with zero list and detail requests |
| Event search | Correct visible events and insight association, with zero search-triggered detail requests |
| Request ownership | Reordered responses and close/navigation transitions cannot publish stale data or loading state |
| API compatibility | Direct V1 `search` and `event_search` still work, within unchanged authorization |
| Envelope contract | Actual outer envelope and explicit history nesting, with privacy fields excluded |
| Scope consolidation | Owner/coach/family matrix and conflicting client filters produce unchanged effective restrictions |
| Frontend lifecycle | Direct loads, dynamic shell replacement, cached view switching, history, mobile, and actual CSP work |

Names such as `test_individual_times_name_search_is_local` or `test_bulk_roster_removal_rejects_mixed_scope_atomically` are sensible **proposed** additions, not claims about existing tests.

### Network assertions must observe the architectural property

Attach the browser request recorder before the tested interaction, but take a baseline after legitimate initialization requests and loading states have settled. Match the athlete-list pathname exactly, so `/api/v1/athletes/123` is not accidentally counted as the list. Record detail requests separately.

Type several changes, use the native clear behavior where supported, and verify visible output. Allow a bounded observation window longer than the old 200 ms debounce; an assertion made immediately after input could miss a still-scheduled legacy request. Assert the request count remains unchanged. Do not use only a DOM assertion or only absence of loading indicators.

For a server-backed control change, prove both the expected scoped response and the resulting UI. Do not assert zero requests for actual roster/gender/age/season/meet/PB transitions. For races, delay responses deterministically while using real server/SQLite data rather than mocking the database.

### Suggested test commands

Run only the relevant subset during a package. Confirm node collection as needed; do not repeatedly collect or run everything without a change.

```bash
uv sync --extra dev

# Backend contract and roster packages: select the relevant tests first.
uv run pytest tests/test_api_contracts.py tests/test_swimmer_service.py -q
uv run pytest tests/test_seasonal_roster.py tests/test_routes_auth_matrix.py -q

# Existing frontend regression slice, plus newly added tests selected by name.
uv run pytest tests/test_browser_workflows.py -q \
  -k 'individual_times or switching_team_result_views or filters_accessibility or mobile_team_results_switch or roster_table_filters'

# Cross-domain age/contract protection where the changed scope requires it.
uv run pytest tests/test_championship_age_integration.py tests/test_cleanup_workflows.py -q

# One broader integration run after the related packages are integrated.
uv run pytest tests/ -q

# Final source/document hygiene.
git diff --check
cmp AGENTS.md CLAUDE.md
cmp AGENTS.md Gemini.md
```

Never pass `--timeout` to pytest. Do not run `swimresults-migrate` against a live database as a routine cleanup check. None of these packages should require a schema migration. Use disposable initialized SQLite fixtures and the existing browser/runtime test infrastructure.

If registry/documentation generation is touched, use `uv run python scripts/document_queries.py` and inspect the resulting diff. Do not hand-edit generated query inputs to make documentation agree with a browser-only deletion.

### Acceptance evidence to record

Report exact commands and outcomes, including skipped/unavailable tests, rather than copying historical suite counts. Record before/after request counts for name/event search and selected navigation cases; row/payload sizes for the local-search gate; and targeted query counts only where measured. State remaining uncertainties.

The success measure is fewer unnecessary mechanisms with stable behavior, not a promised millisecond improvement or a net line-count target.

---

## 8. Definition of done and stop conditions

A package is done only when its behavior and architectural regression are tested, old mechanisms in its touched path are removed, independent consumers/contracts are preserved, and active documentation reflects the actual change. The final integrator should be able to explain each new flow in two sentences.

Stop and reassess the design when it adds another persistent cache, mirrored filtered array, generic request manager, parallel API, compatibility wrapper, dependency, or synchronization listener without a demonstrated responsibility. Do not hide repeated work with a larger debounce.

Stop a deletion when caller ownership is uncertain, a supported migration needs the code, an API contract independently promises the feature, or a security/domain rule would be moved into the browser. Keep the verified smaller improvement and record the unresolved gate rather than expanding the refactor until it becomes a rewrite.

Required final agent handoff:

```text
Baseline and resulting commit/worktree reference:
Packages completed and packages intentionally deferred:
Current -> target flow for each completed package:
Deleted/consolidated requests, state, rules, wrappers, and tests:
Preserved API/security/domain contracts:
Tests actually executed and results:
Browser/CSP/request-count evidence:
Remaining risks or unverified checks:
Documentation and identical-guide verification:
Deployment or database action required: expected none beyond normal code release.
```

No automatic production operation is implied. In particular, do not re-run the historical six-phase migration roadmap, restart import services based on old instructions, or perform global orphan/result deletion as part of this cleanup.

---

## Source index

All links below are pinned to the inspected commit, so another agent can distinguish this evidence from later `release` changes. Function names in the work packages are the preferred navigation anchors; the original files can move after implementation.

### Guidance and contracts

- [AGENTS.md][s-guide]
- [Architecture][s-arch]
- [API V1][s-api]
- [Generated read-query contract][s-query-doc]
- [Feature contracts, especially F12 and F21-F26][s-features]
- [Acceptance matrix][s-matrix]
- [Security model][s-security]
- [Multi-club isolation][s-tenant]
- [Earlier cleanup roadmap and historical delivery narrative][s-old-roadmap]
- [Active user backlog][s-bugs]

### Frontend paths

- [Individual Times template][s-index]
- [Individual Times component][s-results]
- [Cached Team Results workspace][s-team]
- [Dynamic shell navigation][s-dynamic]
- [Group Times initialization and URL handling][s-sheet]
- [Analysis history consumer][s-analysis]

### Backend ownership and persistence

- [Query registry][s-registry]
- [Query HTTP dispatcher][s-dispatcher]
- [Query input schema][s-schemas]
- [Query execution service][s-query-service]
- [Query application handlers][s-query-app]
- [Access context][s-access]
- [API HTTP envelopes][s-http]
- [Swimmer page/mutation adapters][s-swimmer-web]
- [Swimmer service][s-swimmer-service]
- [Swimmer repository][s-swimmer-repo]
- [Shared active-roster predicate][s-roster-scope]
- [Seasonal roster service][s-roster-service]
- [Seasonal roster repository][s-roster-repo]
- [Authentication and endpoint capability checks][s-auth]
- [Shared sheet application and season options][s-sheet-app]

### Tests and snapshot

- [API contract tests][s-api-tests]
- [Response adaptation helper][s-test-helper]
- [Swimmer service unit tests][s-swimmer-tests]
- [Browser workflows][s-browser-tests]
- [Pinned repository tree][s-tree]

[s-tree]: https://github.com/boatflyer/fmc-swim-tracker/tree/176707c561cd46e9d087bcb698e877c26fdd2d39
[s-guide]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/AGENTS.md
[s-arch]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/architecture.md
[s-api]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/api-v1.md
[s-query-doc]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/query-api.md
[s-features]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/features.md
[s-matrix]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/feature_test_matrix.md
[s-security]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/security.md
[s-tenant]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/multi-club.md
[s-old-roadmap]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/cleanup-roadmap.md
[s-bugs]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/docs/bugs.md
[s-index]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/templates/index.html
[s-results]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/static/results.js
[s-team]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/static/team_results.js
[s-dynamic]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/static/dynamic_pages.js
[s-sheet]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/static/sheet.js
[s-analysis]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/static/analysis.js
[s-registry]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/registry.py
[s-dispatcher]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/dispatcher.py
[s-schemas]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/schemas.py
[s-query-service]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/service.py
[s-query-app]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/application.py
[s-access]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/queries/access.py
[s-http]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/api/http.py
[s-swimmer-web]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/swimmers/web.py
[s-swimmer-service]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/swimmers/service.py
[s-swimmer-repo]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/swimmers/repository.py
[s-roster-scope]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/shared/roster_scope.py
[s-roster-service]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/seasonal_roster/service.py
[s-roster-repo]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/seasonal_roster/repository.py
[s-auth]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/auth/web.py
[s-sheet-app]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/spreadsheet/application.py
[s-api-tests]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/tests/test_api_contracts.py
[s-test-helper]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/tests/_query_helpers.py
[s-swimmer-tests]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/tests/test_swimmer_service.py
[s-browser-tests]: https://github.com/boatflyer/fmc-swim-tracker/blob/176707c561cd46e9d087bcb698e877c26fdd2d39/tests/test_browser_workflows.py
