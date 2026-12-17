# API V1 implementation

Club API base: `/club/{club_slug}/api/v1`. Browser and server must run the same release. There are no adapters for the removed `/api/query`, `/api/imports`, `/api/share-links`, `/api/spreadsheet/meets`, POST `/upload/`, POST `/upload/confirm`, or POST `/upload/jobs/...` endpoints. HTML GET pages remain available.

Official athlete results and history swims expose historical ratings and qualifications in their main standard fields. `standards_basis` records the swim date, recorded age, seasonal group and its saved or derived basis, archived edition provenance, and applicable club version IDs/revisions under `club_versions`. Standard-set save commands accept nullable integer `applies_from_season` and `applies_through_season` (inclusive result-year IDs). `copy_from`/`copy_revision` with `new_version=true` creates a later club version and atomically closes the source range; overlapping applied siblings fail with `overlapping_seasons` (409). Corrections reclassify matching recorded-date swims without rewriting facts. Athlete results carry live evaluations separately under `current_comparison`, including `club_achievements` for current club badges. Group Times cells expose one comparison directly in their standard and qualification fields. It uses the selected sheet’s applicable cuts and saved roster age groups for both meet times and Previous Bests. `standard_seconds` gives the achieved cut, and `next_standard` gives the nearest strictly faster cut when available. Analysis reference arrays remain current cuts; historical point grades do not change those arrays. Undated manual previous bests have `standards_basis.kind=current_comparison`. See [historical standards](historical-standards.md).

## Scope and ownership

This pass establishes the shared API boundary and migrates the existing JSON APIs, meet creation/editing, and the complete meet-result submission workflow. It does not introduce withdrawal, meet archiving, personalized visibility, canonical identity changes, or result deletion rules. Existing tenant permissions, family scopes, transfers/grants, roster archive, classification, season rules and meet deletion remain in force.

Authentication/account management, roster edits, transfers, meet deletion and download forms still have their existing HTML workflows. They are not compatibility adapters for migrated APIs. Moving those remaining HTML commands and binary exports into API clusters is subsequent work; this document does not claim that every application feature is already API-driven.

```mermaid
flowchart TD
    Browser[Browser] --> HTTP[Versioned HTTP adapters]
    HTTP --> Commands[Application commands and queries]
    HTML[HTML presentation adapters] --> Commands
    Worker[Durable import worker] --> Apply[Import application service]
    Commands --> Services[Domain services]
    Apply --> Services
    Services --> Repositories[Repositories]
    Repositories --> SQLite[Tenant-scoped SQLite storage]
```

`src/swimresults/api/query_service.py` applies query authorization and serialization, dispatching to `queries.py` handlers owned by athletes, meets, imports, clubs, and results. HTTP routes never invoke other Flask handlers or mutate `request.args`. `src/swimresults/imports/commands.py` owns submission transitions and typed review decisions; `src/swimresults/imports/application.py` owns atomic result application. `src/swimresults/meets/commands.py` owns meet updates and revisions. `src/swimresults/meets/application.py` shares entry filtering and save commands between presentation and API adapters. The [source ownership map](source-layout.md) lists all 11 groups.

## Response contract

Success: `{ "data": ..., "error": null, "meta": { "request_id": "..." } }`.

Failure: `{ "data": null, "error": { "code": "...", "message": "...", "details": {} }, "meta": { "request_id": "..." } }`.

The request ID also appears in `X-Request-ID`. Read projections additionally return `meta.effective_scope`. Responses are private/no-store except authenticated standards reference responses (private/no-cache with ETag revalidation). Authentication, malformed JSON, CSRF, route/method, size-limit, throttling and unexpected errors use the same V1 error envelope. Existing binary downloads remain outside this JSON response contract.

The API success constructor marks valid envelopes with a private Python response attribute, so the response hook applies headers without decoding them again. Unmarked successes and errors still normalize through the hook. Public serialization removes restricted fields and enforces each query's row budget in one traversal; only public list/tuple entries count, including nested sequences. Commands use the same redaction without a query budget.

Standards reads encode the sanitized, bounded data once with the configured JSON provider and deterministic keys. That fragment supplies both the content ETag and the 200 body; live request metadata is encoded separately. Authorization and data resolution precede conditional handling, and a matching validator returns 304 before success-body construction. No complete response, metadata, session or encoded-data cache crosses requests. Gzip retains a weak ETag and private revalidation; HEAD retains the corresponding headers without a body.

All versioned mutations accept JSON except submission creation, which accepts multipart. Send `X-CSRF-Token` from the session's page meta token. Mutations also require `Idempotency-Key` (8–128 ASCII letters, numbers, dots, underscores or hyphens). Keys are scoped by club, principal and command; repeat input returns the recorded result, changed input returns 409. Authorization runs before replay. Records are retained without automatic expiry in this release.

## Meet commands

| Method | Relative path | Contract |
| --- | --- | --- |
| GET | `/meets?cursor=0&limit=50` | Ascending ID cursor, 1–100 rows, `meets` and `next_cursor` |
| POST | `/meets` | Create; 201, ETag and Location |
| GET | `/meets/{id}` | Details and ETag |
| PATCH | `/meets/{id}` | Partial update; required `If-Match`; 200 |
| POST | `/meets/entries` | `{changes: [{planned_meet_id, swimmer_id, event_key, entered}]}` with 1–10000 distinct cells and boolean `entered`. One transaction returns `saved` and `planned_meet_ids`. A rejected cell cancels the batch. |
| POST | `/meets/{id}/entries` | `{entries: [{swimmer_id, event_key}], gender?, age_groups?}`; preserves entries outside the authorized selection. Linked meets reject saves with 403 |

Meet fields: `name`, `start_date`, `end_date`, `venue`, `course`, `entry_deadline`, `notes`, `status`. Unknown fields and non-text/non-null values are rejected. Name and start date are required on creation. The representation exposes `id` and `revision`, not physical table names. Missing revision is 428; stale revision 412. Revision comparison and the write occur in one transaction. Deleting a meet remains the existing explicit HTML operation; V1 does not redefine it.

## Meet-result submissions

| Method | Relative path | Contract |
| --- | --- | --- |
| POST | `/meet-results/submissions` | Multipart `files` (repeated HY3/MDB/ZIP), optional `planned_meet_id` and `create_meet=1`; 202 with submission IDs, browser location, worker readiness; Location points to the first submission |
| GET | `/meet-results/submissions` | `cursor`, `limit` (1–100), optional repeated `id`; `submissions`, `next_cursor`, `worker` |
| GET | `/meet-results/submissions/{id}` | Status, filename, timestamps, permitted actions, safe failure message and last completed run ID |
| GET | `/meet-results/submissions/{id}/review` | Structured review and revision/ETag; no server file path |
| POST | `/meet-results/submissions/{id}/confirm` | JSON review decision plus required `If-Match`; 202 |
| POST | `/meet-results/submissions/confirm` | `{submissions: [{id, revision, decision}]}`; 1–100 files, one idempotency key, atomically validates and queues all reviewed files; stale input rolls the entire batch back |
| POST | `/meet-results/submissions/{id}/retry` | Empty JSON object; retry a failed job |
| POST | `/meet-results/submissions/{id}/cancel` | Empty JSON object; cancel before application starts |
| POST | `/meet-results/submissions/{id}/reprocess` | Empty JSON object; review a completed, failed or cancelled submission again |
| POST | `/meet-results/submissions/{id}/reopen` | Empty JSON object; reopen a completed submission from its retained artifact and remembered choices without parsing |

Confirmation fields:

```json
{
  "mode": "club",
  "planned_meet_id": null,
  "create_meet": true,
  "decisions": { "source-identifier-from-review": "match:123" }
}
```

A decision value is empty (leave unresolved/use normal matching rules), `ignore`, `create`, or `match:<club-swimmer-id>`. The application applies existing identity-resolution safeguards. Existing meet selection and creating a meet are mutually exclusive. Review reads the saved matching snapshot without parsing or rematching. Confirmation checks a revision covering that snapshot, submission state, and current club identity/profile/alias/archive data; identity changes while the review is open invalidate confirmation. Reopening uses the same saved suggestions with a refreshed revision; application validates selected identities against current data. HTML field indexes and filenames are not command identifiers.

Review rows flag a conflicting roster and meet-file birthdate with `birthdate_conflict`. The review API omits the dates themselves. An explicit match retains the roster birthdate and imports the recorded swims.

States retain explicit execution stages: `uploaded → parsing → needs_review → ready → importing → completed`. `ready` means confirmed and queued for application. Failures and cancellation are separate terminal states with explicit actions. These are submission-processing states, not canonical-performance lifecycle states.

File hash/parser deduplication and request idempotency are separate: retrying the same HTTP command returns its recorded acceptance. A new upload command for a cancelled identical file restarts that submission. An already completed identical file returns the existing submission. Changing review decisions reopens its retained normalized artifact without parsing; explicit reprocessing is reserved for parser changes and requires the retained source. Retrying, reopening, and reprocessing preserve prior accepted results until a new application commits. Individual parsing/application attempts are recorded separately in `import_attempts`, including abandoned leases and cancellation.

The runtime keeps its next heartbeat deadline in memory and persists its heartbeat every 20 seconds; active processing renews leases every 20 seconds. Committed upload, confirmation, retry and reprocess commands signal a database-specific in-memory event. The runtime drains ready work, then sleeps; a read-only 60-second safety poll recovers missed or external notifications. A child starts only when runnable work exists. A heartbeat younger than 45 seconds is reported available. This is evidence of recent activity, not a guarantee that a particular file will succeed. Long SQLite write transactions can delay heartbeat writes. Web `/health` remains a web/database probe, not worker readiness.

Starting `serve-swimresults-web` automatically starts import processing for its configured database. The processor retries infrastructure failures and resumes queued work; no second command or systemd service is required. Upload and confirmation remain asynchronous API operations. Browser code reports processing recovery when heartbeat freshness is lost. HTTP upload/confirmation keys are retained for retry while the page remains open; a refreshed page reads persisted submission state.

## Manual personal bests

| Method | Relative path | Contract |
| --- | --- | --- |
| POST | `/personal-bests` | Coach/admin only; `{season_id, course, swimmer_id, event, time_text}` or an atomic `updates` batch; creates or replaces the selected sheet's previous-season manual unlinked result |

The swimmer must belong to the exact selected course-season roster and remain within the coach's data scope. `course` is the result pool course (`Y`, `S`, or `L`), not the roster's calendar label. `event` is an individual Group Times event such as `50 FR`; relay events are rejected. Times accept seconds or colon notation and are persisted in canonical display form. The command requires CSRF and an idempotency key.

The saved value is a first-class `origin='manual'` result belonging to exactly one club swimmer. Its effective season, actual pool course, event and elapsed time are result facts; meet, swim date, imported source and result URL are null. Audit timestamps and actors remain separate source metadata. It appears in Group Times Previous Best cells and in Individual Times only while Personal Bests is enabled. For each target season, the latest applicable manual effective season wins even when it is slower than an older edit. It carries forward until an eligible same-course official swim is equal or faster; slower and DQ swims do not supersede it. Relay Builder consumes the active manual result. Ordinary result history, analysis, meet filters, result counts, imported provenance, source deletion and transfer grants exclude it.

## Reads and access

See [query-api.md](query-api.md) for the exact athlete, standards, dashboard, Group Times, relay, entry-sheet and completed-run read contracts. These retain existing scoped projections. Meet/submission collections are paginated in SQL; existing analytical projections remain bounded responses rather than paginated computations.

`POST /access/family-links` accepts structured JSON and uses the existing sharing rules. Login, global owner administration and transfer workflows retain their existing routes and permissions; the API migration does not grant wider access to canonical data.

## Verification and operation

The web server owns processing through `src/swimresults/imports/runtime.py`; only one systemd unit is installed. `tests/test_import_runtime.py` exercises the actual server command and HTTP upload, then verifies queued confirmation resumes after server restart. Browser tests use the same runtime instead of a separate test-only worker loop. No database migration is needed for this lifecycle change.

Each parse/apply stage now runs in a short-lived child owned by the backend, so its parser/application heap is returned to the OS on exit. The parent holds the processor lock, passes it to the child, and waits for completion; systemd still manages one service. Saved artifacts remain on disk for retry and provenance. Status polling and history lists select metadata rather than artifact/review blobs.

Memory rehearsal on disposable copies of the 25-file local queue: parsing observed 25 child processes, largest sampled RSS 51.2 MiB; application completed all 25 files with largest sampled child RSS 41.2 MiB and supervisor RSS 31.9→32.6 MiB. All children exited. These are sampled processing measurements, not a guarantee for arbitrary file sizes or the total web-service footprint. Live results were not applied by this rehearsal.

The upload page presents a count and one review action. The active jobs view excludes completed/cancelled files, offers pane-by-pane review of ready files, and keeps completed history in Past result files. Unknown swimmers carrying the club's configured team code default to creating an identity; existing matches and remembered exclusions take precedence, while unaffiliated swimmers still require decisions.

Integrated-processing validation: **19 tests passed**, covering actual server startup/restart, durable import stages, API contracts, server configuration and browser multi-file upload. The localhost server was restarted with the integrated runtime and resumed its existing 25-file queue. Production services were not changed.

Schema 1.11.1 (`+034`) guards result-source athlete and meet ownership, and startup validates the complete migration ledger. Schema 1.11.0 (`+033`) verifies and backfills the former 1.9.0 manual PB rows into club-owned unlinked result facts, then removes the obsolete table. Schema 1.10.0 (`+032`) removes persisted offered-event programs and adds true non-expiring family links. Schema 1.8.0 (`+030`) added API command receipts, processing attempts, worker freshness, and persisted-review translation. Upgrade using `swimresults-migrate` with the web service stopped, then restart it. Processing starts automatically with that service. Never rely on runtime schema changes or old endpoint fallbacks.

`tests/test_submission_api.py` exercises real SQLite and an ordinary Flask client, including stopped-worker acceptance, separate worker processes, lease recovery, reprocessing rollback, idempotency, stale review/edit rejection, isolation, migration and error contracts. Feature helpers explicitly perform API and worker steps; no test client secretly drains the worker. Browser tests exercise the actual frontend against the new API.

Validation on September 6, 2026: full suite **306 passed, 1 skipped, 150 subtests passed** (227.92 seconds), including browser and populated HY3/MDB workflows. After final malformed-command and private-field filtering changes, the API/authorization suites passed **18 tests and 117 subtests**. A disposable backup rehearsal migrated schema 29 to 30 with 36 unaffected tables / 17,152 rows unchanged and no foreign-key violations. No live database migration or deployment was performed.

Review CPU improvements: all 19 pending local snapshots read in 0.047 seconds in a repository-level measurement (HTML rendering excluded). Opening review performs no fuzzy matching or artifact decoding. Matching precomputes normalized roster names, rejects incompatible birth dates before fuzzy comparison, and uses SequenceMatcher upper bounds before calculating full scores. Application no longer builds an unused pre-write preview merely to select import mode.

`is_approved` is a submission projection of persisted confirmation decisions and processing state, including approved application failures. It is not a flag on canonical performances: pending submissions have no applied performances, and a performance can have multiple sources. The active queue includes unapproved files and approved files still saving or requiring retry; completed/cancelled files stay out. No extra schema migration is needed.

Matching equivalence measurement: all 874 athletes in one real queued file produced identical candidate lists, scores and order before/after optimization; unprofiled matching time fell from 5.772s to 0.249s (23.2×). These are local measurements, not latency guarantees.

CPU/review validation: **274 non-browser/non-real-HY3 tests and 150 subtests passed**; focused import/API/runtime/MDB and multi-file browser checks passed **28 tests**, including the three-click/one-request regression. Final transition/projection checks passed 14 tests. The broader combined run was terminated before completion and is not counted as a full-suite pass. Localhost was restarted; pending files remain unapproved.

The review UI confirms only the current pane through the individual submission confirmation endpoint. Add and skip share one request handler with an in-flight guard and idempotency key. Skipping invokes the submission cancel command, preserving already applied result history. Other panes retain their choices until acted on. The batch API remains available for API consumers.

Re-upload after meet deletion: a completed submission whose latest import run is deleted returns to unapproved review when its file is uploaded again. The upload command refreshes the source location and meet context, reuses the saved parser artifact, and clears prior approval. Intact completed imports remain deduplicated; reviewing does not restore a meet until confirmation.

Individual Times browser name/event search is local, but the V1 `search` and `event_search` inputs remain supported, including SQL `LIKE` wildcard behavior. Browser text matching is literal instead. History consumers explicitly select `data.history`; `data.results` remains the detailed table projection. Read success metadata is assembled before serialization; the shared HTTP hook still normalizes authentication/framework errors and other V1 producers.


## Settings HTML workflows

Settings retain progressive Flask forms through the shared dynamic page navigator and add no V1 JSON commands. Relative to `/club/<slug>`, manager-only POSTs are `/manage/branding`, `/manage/branding/reset`, `/manage/club-details`, `/manage/invitations`, and `/manage/invitations/{id}/cancel`, all requiring CSRF. GET `/branding/logo` serves a public PNG identity asset. GET/POST `/invite/{token}` validates a recipient-bound seven-day invitation and atomically creates a verified full-scope coach. POST `/share/preview/return` requires retained coach/admin identity and CSRF.

GET `/account` is a self-account settings page. POST `/account/profile`, `/account/password`, `/account/email`, and `/account/email/cancel` require refreshed coach/owner identity and CSRF. Password/email changes require the current password. GET/POST `/confirm-email-change/{token}` is a public bearer workflow: GET previews, POST requires CSRF and atomically updates the same club-bound account. Email confirmation preserves role/scopes and bypasses signup-domain restrictions.

Standards editor HTML workflows use stable opaque IDs, with create/update/apply/delete commands under `/manage/standards`. The standards query carries canonical achievement appearance and qualification/category metadata; the generated [query reference](query-api.md) defines its response.

Standards collections expose `scope` (`global` or `club`) and common inclusive `applies_from_season` / `applies_through_season` fields. Global scope rejects edits to the collection, including ranges submitted through an apply command; club-owned application/hide preferences remain available. Historical edition provenance uses the same bounds rather than separate date fields.
