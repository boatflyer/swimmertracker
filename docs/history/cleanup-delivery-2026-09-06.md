# Historical cleanup delivery — September 6, 2026

This is a historical delivery record. Its removed endpoints, worker-service commands and deployment steps are not current instructions. Use [hosting](../hosting.md), [architecture](../architecture.md), and [API V1](../api-v1.md) for current operations. Measurements below belong to that delivery.

# Cleanup implementation roadmap

The subsequent API pass is described in [API V1](../api-v1.md): resource endpoints, structured commands, idempotency, revisions, worker readiness and explicit regression coverage. Earlier `/api/query` and upload mutation routes below are historical and have been removed. New archive/withdrawal and user-specific visibility design remains deferred.

Phases 1–3 were approved and delivered first. On September 6, the user approved phases 4–6 and requested moving the owner unlinked-source review link to Home. This roadmap now covers all six phases. The Flask/Jinja/Alpine deployment remains; phase 4 adds a separate durable worker and phase 5 replaces physical tenant tables. Production promotion is separate from this local implementation.

Illustrated current structure, flows, API and full schema catalog: [structural-reform.html](../structural-reform.html).

## Baseline and protection

- Source baseline: `a7b48f1`; local and the deployment host schema head: 26.
- Read-only the deployment host aggregate baseline: 823 swimmers, 12,456 results, 44 planned meets, 75 import runs, 1,639 roster memberships. No private rows or credentials copied into documentation.
- Baseline integration run: 230 passed, 36 deselected, 124 subtests passed.
- Preserve the user's local database changes and both HTML documents.
- Rehearse migrations on disposable SQLite copies. Verify populated results, identity, rosters, entries, sharing and exports; empty-page smoke tests are insufficient.

## Phase 1 — Correctness, persisted review and transaction boundaries

1. Split tenant provisioning from request-local aliases. Provision during offline migration or explicit club creation/bootstrap; normal connections validate and install only temporary objects. Validate standards on startup without schema writes.
2. Add migration 27 for versioned completed-review snapshots, timings and source-result evidence. Backfill only facts present in the database; never guess discarded cross-format provenance or reparse historical uploads during a normal request.
3. Put each confirmed source file in a single application-owned transaction, including identity decisions, new planned meet, result/evidence writes, roster membership, link and successful summary. Roll back a failed file completely; record its safe failure independently. Earlier successful files in a batch remain committed.
4. Render completed review and completion summaries from persisted state even after source removal. Old imports without detailed snapshots show an honest aggregate-only review. Pending uploads may still parse synchronously; the durable parse-once queue belongs to phase 4.
5. Delete a planned meet's exact linked source contributions, entries, program and participation/eligibility ghosts atomically. Preserve durable identities and historical roster membership. Preserve sources also linked to another planned meet and results supported by other retained source evidence. Store a bounded audit count summary.
6. Add owner-only orphan preview with provenance limitations and no automatic deletion. Never delete solely by derived meet ID.
7. Add real SQLite rollback, source-removal review, two-club deletion, duplicate-source and populated derived-view tests. Preserve upload limits, CSRF and source-path restrictions.

Exit: failed imports leave no partial feature rows; completed reviews require no source parsing; linked deletion removes only the intended visible times; ordinary request connections issue no persistent DDL.

## Phase 2 — A registered read boundary

1. Add `src/swimresults/api/` with immutable server-derived access context, declarative query specs, validated parameters, one dispatcher and a consistent `{query, data, meta}` response envelope.
2. Declare capability, allowed family scopes, accepted inputs, bounded output, sensitivity and cache policy for every query. Reject unknown query types, unsupported inputs, malformed IDs, and client attempts to assert authority.
3. Reuse existing row-scope and championship/roster rules. Intersect client filters with refreshed coach/family restrictions. Missing and out-of-scope object IDs return 404.
4. Migrate all browser read APIs to `/club/<slug>/api/query/<query_type>` and remove old read routes. Keep explicit POST mutations and download routes. Add dashboard summary and persisted import status projections.
5. Generate API documentation and access-matrix cases from the registry. Test anonymous, inactive coach, scoped/full coach, owner and all family scopes across populated clubs. Preserve bare-tenant fail-closed behavior.

Exit: every browser data query passes the same access/validation dispatch boundary; old GET API paths are gone; mutations retain their existing security contract.

## Phase 3 — One scoped swimmer-history contract

1. Merge the analysis history projection into swimmer detail with `include=history,standards`; move SQL into the swimmer repository and projection code into the results ownership area within `src/swimresults/athletes/`.
2. Make Individual Times and charts share scoped historical rows and event/course selection. Maintain roster selection independently from result filters.
3. Compute chart-only cumulative PB/age-change guides once in the browser. Keep authoritative eligibility, historical ages and standards on the server. Preserve PB ties, missing times, SCM aliases, goal lines and event selection.
4. Remove the backend `analysis/` package and old analysis endpoint; retain the frontend chart. Move relay SQL into its repository without changing the four-candidate medley bound.
5. Update populated F21–F28 API/browser tests and the architecture, schema, security, multi-club, feature and coverage references.

Exit: the chart consumes swimmer detail; no separate analysis backend/API remains; populated filters, standards, PBs and exports retain their intended behavior.

## Validation and handoff

Run focused suites during changes, then the full suite once after integration. Include browser navigation/caching and real HY3/MDB fixtures. Rehearse the upgrade using a private disposable copy and compare protected row counts and representative feature payloads. Report test results, remaining limitations, deployment commands and rollback requirements. Production promotion is a separate action after this reviewable local implementation.

## Phase 4 — Durable normalized imports

1. Extract shared parsed models and normalization from the HY3 adapter. HY3 and MDB now feed one result writer while retaining their intentional roster-participation differences.
2. Securely receive files and persist jobs keyed by stable namespace, SHA-256 and parser version. Duplicate delivery returns the original job; its redundant source copy is removed.
3. Run one worker per database with an OS lock, lease token and heartbeat. Parse outside the writer transaction; persist a versioned private artifact and matching preview.
4. Persist reviewed decisions and reviewer identity. Apply each file, completed review and job completion atomically. Rollback/retry preserves previously committed files.
5. Render saved status across navigation/reload. Measure upload bytes and count completed/ready files; keep internal parsing indeterminate when no reliable total exists.
6. Support explicit cancellation, failed-work retry and re-review. Same-version re-review reuses the artifact after source removal; changed parser versions require the source and a new job.
7. Install/stop/start/restore the worker alongside the web service in deployment tooling.

Exit evidence: `tests/test_import_worker.py`, real HY3/MDB suites, and the populated multi-file browser workflow. Source artifacts and decisions never enter status JSON.

## Phase 5 — Canonical facts and scoped club relationships

1. Add schema-29 shared storage: canonical athletes/identifiers, meet facts/keys, result facts, source contributions and visibility grants; club-owned profile/planning/roster/import/sharing relations.
2. Preserve every club-visible swimmer/meet/roster ID through temporary views and triggers. Enforce parent relationships with composite foreign keys and indexed lookups.
3. Merge trusted USA identifiers only when unambiguous profile facts agree. Preserve conflicts separately with an explicit report. Do not merge meets from name coincidence; prefer trusted source provenance or complete parsed metadata.
4. Inventory old columns and counts, archive unmodeled data privately, copy through the runtime constraints and reconcile populated rows. Drop old physical tenant tables and mark head 29 in one cutover transaction.
5. Consolidate national/Illinois reference dimensions into `time_standards` in the result database without changing classification logic. Keep reference refresh offline.
6. Retire club control rows instead of breaking historical foreign keys. Scope all ordinary views to server-derived numeric ownership; owner repositories are the only global data boundary.

Exit evidence: disposable migration rehearsal, populated upgrade/idempotency/failure-retry tests, trusted/conflicting identity cases, cross-club deletion and derived feature suites. A failed cutover leaves version 28 and its old tables intact; restore the backup to undo the entire earlier upgrade chain.

## Phase 6 — Transfers and generic ownership

1. Add a system-owner transfer preview and confirmation page with explicit origin, destination seasonal roster, effective date and history policy.
2. Link destination membership to the existing athlete; snapshot result grants only when requested. Record actor/policy and effective periods. Preserve origin history and saved rosters; create no athlete/result copies.
3. Keep future results outside the grant. Reject future-dated transfers rather than implementing an implicit scheduler.
4. Move import web orchestration into `src/swimresults/imports/web.py`, parsing into format adapters, and shared SQL into repositories. Rename source identity evidence fields/tables to remove FMC/HY3-specific ownership. Retain historical opaque keys/URIs and source-directory configuration so remembered decisions and retained files continue to resolve.
5. Add global email-first sign-in and club-first registration while keeping password validation, approval, family scopes and existing club URLs.
6. Move owner unlinked-source review to Home and update current docs, diagrams, schema catalog, query reference and tests.

Exit evidence: no-copy transfer assertions, membership-only versus historical grants, owner/CSRF tests, global entry tests and the existing populated web/browser/export suites.

## Historical decisions in the phases 1–3 delivery

- Keep source-result evidence tenant-local in phase 1; do not introduce global facts/visibility grants before phase 5. Migration 27 backfills only the surviving result sources; older discarded provenance remains unknowable without an explicitly approved reprocess.
- Keep completed snapshots read-only; a corrected upload is the explicit correction path. Legacy imports without snapshots show aggregate totals. Pending sources still parse on preview/confirmation until phase 4.
- Preserve the existing domain HTTP adapters behind the registry to minimize rule drift. The gateway provides a single access/validation/serialization boundary while existing handlers continue to own domain-specific request adaptation. Further extraction into fully transport-independent use cases remains future modularization work.
- Choose `results.read` for meet entry-sheet reads to preserve the previous view permission contract; edits still require the existing meet-management capability and visible-swimmer validation.
- Limit nested returned list items to 50,000 per query and return a clear 422 instead of silent truncation. This is a response bound; database-side execution budgets/pagination require separate measured design.
- Historical age and standards come from the same swimmer detail rules, while chart-only PB milestones and age-change guides stay in JavaScript. `src/swimresults/athletes/history.py` is a projection, not a second backend domain.
- Provision new clubs explicitly, including initial bootstrap. Existing-club startup and normal request aliases do not materialize persistent schemas. New-club provisioning is transactional with its control row.
- Expose a read-only owner unlinked-source candidate report; automatic ghost cleanup is deliberately absent because missing links alone do not prove an orphan is erroneous.
- Capture hash, parse, database-wait and application/review times on reviewed imports. Streaming/extraction/render instrumentation and real background percentage progress remain part of phase 4.

## Phases 1–3 migration rehearsal

A private disposable copy of the user's schema-26 database was migrated to 27. All 43 pre-existing protected table counts were unchanged. The live local database and the deployment host database were not migrated by this implementation. Production read-only inspection confirmed version 26 with populated feature data before work began.

## Phases 1–3 delivery map

| Phase | Implementation anchors | Reviewable outcome |
| --- | --- | --- |
| 1 | `src/swimresults/imports/application.py`, `src/swimresults/imports/repository.py`, `src/swimresults/platform/transactions.py`, `src/swimresults/platform/club_namespace.py`, `src/swimresults/meets/service.py`, migration 27 | Atomic reviewed imports; saved review without source; source-aware meet deletion; owner-only unlinked-source preview; explicit provisioning |
| 2 | `src/swimresults/api/registry.py`, `src/swimresults/api/access.py`, `src/swimresults/api/schemas.py`, `src/swimresults/api/dispatcher.py`, `src/swimresults/api/query_serialization.py` | Nine registered read queries, effective scope, validated inputs, standard envelopes, generated reference and family matrix |
| 3 | `src/swimresults/athletes/history.py`, `src/swimresults/athletes/service.py`, `static/analysis.js`, `src/swimresults/results/relays/repository.py` | Shared swimmer/history rows, chart-only PB and age guides, no separate analysis backend, relay SQL extracted |

Original proposal: [cleanup-architecture-plan.html](../cleanup-architecture-plan.html). Baseline atlas: [current-project-structure.html](../current-project-structure.html), explicitly marked historical. Current descriptions: [architecture.md](../architecture.md), [db_schema.md](../db_schema.md), [query-api.md](../query-api.md), [security.md](../security.md), [multi-club.md](../multi-club.md), [features.md](../features.md), [feature_test_matrix.md](../feature_test_matrix.md), [hosting.md](../hosting.md).

## Validation results — September 5, 2026

- Final full suite: `uv run pytest tests/ -q --tb=short` — **285 passed, 1 skipped, 124 subtests passed**, 163.34 seconds. Includes browser workflows and real HY3/MDB coverage.
- Additional populated upgrade/idempotency regression added after full-suite collection: `test_cleanup_workflows.py::test_populated_version_26_upgrade_preserves_rows_and_backfills_evidence` — **1 passed**.
- Private local database-copy rehearsal: version **26 → 27**, all **43** existing protected table counts unchanged.
- Source checks: compile checks and `git diff --check`; `AGENTS.md`, `CLAUDE.md`, `Gemini.md` remain identical; generated query reference matches the registry.
- Production: read-only inspection only; no deployment, migration, service restart or private-data export. Local application database also remains at the user's version 26. To run this changed application, apply migration 27 offline after backup, or use a migrated disposable copy.


## Phase 4–6 rehearsal and handoff

A fresh private copy of the user's schema-27 database was upgraded to 29. The cutover inventoried **40 legacy tables and 6,600 rows**, with no foreign-key violations or identity conflicts in that copy. The live local database was not migrated. Read-only the deployment host inspection confirmed **schema 26** and two clubs; no production service changes were performed.

The current implementation includes conservative boundaries: ambiguous historical identities stay separate, missing discarded provenance is not guessed, internal parser progress is indeterminate, grants cover existing results only, and transfer scheduling is not implemented. These are explicit product/data rules, not unfinished hidden background work.

Final validation:

- `uv run pytest tests/ -q --tb=short`: **298 passed, 1 skipped, 123 subtests passed**, 198.77 seconds. Includes browser workflows, real HY3/MDB, rosters, sharing, populated charts, Group Times and exports.
- After final import timing instrumentation: focused worker/MDB suite **13 passed**; owner dashboard/retirement checks **2 passed**; browser multi-file import **1 passed**. Final canonical/worker/rollback/re-review regressions: **32 passed**. The new owner-link regression was added after the full-suite collection.
- Migration row-level rehearsal: all **36 scoped tables and 6,600 rows** have identical sorted row digests before/after cutover. The larger **40-table inventory** also records obsolete table shapes. No foreign-key errors.
- HTML report: **11 diagrams, 75 tables**, expandable schema details, valid unique anchors, no remote runtime dependencies, and no page-wide overflow at desktop/mobile widths.
- Shell syntax, Python compilation, generated query contract and `git diff --check` pass; the three assistant instruction files match.
- No commits, pushes, deployment, local database upgrade or production writes. Apply the backed-up offline migration and start both services when promoting this implementation.
