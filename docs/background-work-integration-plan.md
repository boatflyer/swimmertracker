# Background work and CPU isolation: integration plan

Status: proposed implementation plan; no runtime, database, dependency, or production changes have been made by this planning task.

Prepared September 17, 2026 against the current working tree, including existing uncommitted work. Paths below are relative to `/home/boatflyer/projects/swimresults`. This plan is not evidence that the proposed limits or performance targets have been validated on production.

## 1. Decision and intended behavior

Use the existing SQLite-backed durable processing as the foundation for a small shared scheduler. Keep one backend-owned supervisor and short-lived job processes. Give those processes a separate Linux cgroup with an aggregate CPU budget. Move result and meet-entry exports into that executor.

When a coach requests expensive work, the app validates and records the request, returns a saved status location, and continues serving other users. Queued work survives navigation and server restarts. Clubs take turns receiving processing slots. Download files become available only after successful generation and a fresh access check.

Three independent mechanisms are required:

1. A durable queue controls admission, ordering, recovery, and fairness.
2. Separate processes prevent heavy Python work from sharing the web process's interpreter and heap.
3. OS resource controls enforce an aggregate CPU ceiling; database transaction design separately limits writer contention.

A queue library alone does not enforce CPU isolation. One worker alone can still consume a full core. HTTP rate limits and upload bandwidth limits do not constrain CPU after acceptance. Increasing Waitress threads is not the solution to these CPU-bound workloads.

Recommended initial scope: HY3/MDB parse and application, Group Times XLSX/CSV/CSV ZIP, and meet-entry XLSX/CSV. Upload extraction/hashing and roster import are explicitly measured follow-up work in section 14. Do not advertise that every operation in the app is CPU-capped after the initial release.

## 2. Repository findings and constraints

| Evidence | Current behavior | Integration consequence |
| --- | --- | --- |
| `AGENTS.md`, `CLAUDE.md`, `Gemini.md` | Identical guides; 11 backend groups; offline migrations; one request-local database connection | Keep the groups, domain ownership, and migration model; update all three guides identically only when describing delivered behavior |
| `src/swimresults/imports/runtime.py` | Supervisor thread owns a filesystem lock, wakes on commands, launches one child per stage | Generalize this executor; do not install an independent export processor beside it |
| `src/swimresults/imports/worker.py` | Claim, heartbeat, scoped connection, parse/apply, fenced completion | Reuse domain operations; move execution ownership into shared infrastructure |
| `src/swimresults/imports/repository.py:claim_job` | Globally selects smallest runnable `job_id` | Replace ordering with persisted club rotation and within-club priority aging |
| `src/swimresults/imports/application.py:confirm_import` | Writes and completed review construction occur within the atomic application transaction | Measure and shorten lock ownership without exposing partial results |
| `src/swimresults/results/groups/web.py` | Builds Group Times payloads and complete export sheets inside POST requests | Move both data preparation and rendering into the job |
| `src/swimresults/meets/entries_web.py` | Reads scoped entries and renders CSV/XLSX inside POST requests | Queue the saved meet/filter request; render from a worker snapshot |
| `src/swimresults/imports/api.py:submission_create` | Stores/extracts uploads and hashes retained files before queuing | Initial CPU protection does not cover all upload intake |
| `src/swimresults/runtime/server.py` | Waitress defaults to eight threads; server owns import lifecycle | Keep automatic startup, debug-reloader behavior, and stop/restart ownership |
| `scripts/install_systemd_service.sh` | One user service, watchdog, `MemoryMax=768M`; removes the former imports service | Keep one installed service for the recommended design; add delegation, not the obsolete worker unit |
| `src/swimresults/platform/runtime_metrics.py` | `time.process_time()` and `/proc/self/statm` measure the web process | Add worker cgroup metrics; existing CPU values cannot demonstrate worker isolation |
| `src/swimresults/clubs/repository.py` | Club retirement directly cancels imports and clears import leases | Migrate this path to invalidate all affected execution envelopes atomically |
| `scripts/rsync_deploy-host.sh` | Offline migration, protected row counts, source/unit/database rollback | Explicitly reconcile renamed attempt/status tables; exclude new private artifact directories |

Relevant contracts reviewed: runtime/setup, architecture/source layout, hosting, schema/multi-club, API/query API, security, feature/design/acceptance docs, timing and matching performance, active backlog, coach audit, and import incidents. The September 2 incident describes an older synchronous implementation; do not mistake its already-fixed causes for current behavior. It recorded two logical CPUs at that time, not a verified current hardware allocation.

Preserve these outcomes throughout: exact imported times and history; current source-path identity evidence; canonical identity versus visibility grants; per-file atomic writes; saved review after source removal; idempotency; family restrictions; Group Times/export eligibility parity; current workbook formatting; the bounded medley solver; no frontend build step.

## 3. Comparison of the four choices

All four need the same application-specific authorization, export artifacts, UI, CPU isolation, database lock work, and acceptance tests. The comparison below assesses the queue/execution layer, not an exemption from those tasks.

| Criterion | Extend existing durable queue | Huey with SQLite | RQ with Redis/Valkey | Celery with a broker |
| --- | --- | --- | --- | --- |
| New runtime infrastructure | None beyond cgroup support | Separate queue SQLite storage and Huey consumer | Redis/Valkey service plus RQ worker | RabbitMQ or Redis plus Celery worker |
| New Python dependency | None required | `huey` | `rq` and its Redis client dependencies | `celery` and selected transport dependencies |
| Fit to current import transactions | Strong: enqueue and domain changes share the application transaction | Separate storage introduces a delivery boundary | Database/broker delivery boundary | Database/broker delivery boundary |
| Recovery after abrupt worker loss | Extend current durable leases and fenced effects | Needs application reconciliation; Huey documents no at-least-once guarantee or completed-task acknowledgement | Configure retries and reconcile abandoned jobs; abandoned work can enter FailedJobRegistry | Configure acknowledgement/retry semantics; worker-loss behavior requires explicit settings |
| Short-lived processing heaps | Existing design already does this | Configure/rehearse worker recycling or use a per-job child | Standard worker uses a separate workhorse process | Prefork worker with `worker_max_tasks_per_child=1` |
| Per-club fairness | Implement directly in claim query | Task priorities do not supply club fairness; add admission dispatcher | Multiple queues/order options do not establish this app's fairness policy; add dispatcher | Routing/priorities/prefetch do not establish club fairness; add dispatcher |
| CPU percentage cap | Linux cgroup | Linux cgroup | Linux cgroup | Linux cgroup |
| Operator tooling | Extend existing owner diagnostics | Consumer logging/signals; application dashboard still needed | Worker/queue inspection tools plus application dashboard | Rich worker/event tooling; optional monitoring services |
| Multi-host processing | Significant redesign | SQLite queue is not the target for cross-host shared execution | Transport supports remote workers; application data/files still need redesign | Strong distributed transport/workflow support; application data/files still need redesign |
| Operational burden here | Lowest service count; custom scheduler code to maintain | Small library, but overlapping durability and storage | Additional durable network service and outage handling | Most infrastructure/configuration and behavior to tune |
| Best reason to choose | Reuse this application's existing working durability model | Greenfield/simple jobs with acceptable or separately handled interruption semantics | Standard queue tooling and an already-supported Redis/Valkey service | Distributed execution, substantial task graphs, or an established Celery deployment |
| Assessment for this app | **Recommended** | Viable, but does not remove the difficult existing work | Sensible future alternative if queue infrastructure is desired | Defer until requirements justify the additional system |

The library statements above are based on official documentation: [Huey storage/API](https://huey.readthedocs.io/en/latest/api.html#SqliteHuey), [Huey consumer and interruption behavior](https://huey.readthedocs.io/en/latest/consumer.html#consumer-shutdown), [RQ overview](https://python-rq.org/docs/), [RQ workers](https://python-rq.org/docs/workers/), [RQ exceptions/retries](https://python-rq.org/docs/exceptions/), [Celery introduction](https://docs.celeryq.dev/en/stable/getting-started/introduction.html), [Celery task acknowledgement](https://docs.celeryq.dev/en/stable/userguide/tasks.html), and [Celery optimization](https://docs.celeryq.dev/en/stable/userguide/optimizing.html). The recommendation and relative maintenance assessments are judgments specific to this repository.

Do not implement a four-backend abstraction. Choose one path. Pin and lock any selected dependency using `uv`; the currently installed app has none of these queue libraries.

## 4. Recommended runtime and resource policy

```text
swimresults-web.service (existing lifecycle and aggregate memory protection)
  web/       Waitress + lightweight supervisor + watchdog; no worker CPU ceiling
  jobs/      at most one short-lived job process and its descendants
              CPU ceiling shared by every heavy job type

HTTP command -> validate + short SQLite transaction -> saved job -> 202/303
supervisor -> fair claim -> isolated child -> atomic domain completion/artifact
browser -> status polling -> authenticated file download
```

### 4.1 Production preflight, before choosing a final CPU setting

Add `scripts/check_job_isolation.py`, a read-only capability report. Check logical CPUs, effective affinity/cpuset, ancestor CPU quotas, available memory, systemd version, unified cgroup v2, delegation permissions, and `cpu`, `memory`, and `pids` controllers. Report resource facts only, not secrets, environments, database content, or file names from uploads.

Require systemd 254 or later for the preferred `DelegateSubgroup=web` configuration. This avoids moving an already multithreaded web process between cgroups. If the deployment cannot provide that version/delegation, stop this packaging path before release and select the paired-service alternative in section 15. Do not silently run production heavy work without the advertised limit.

Validate this in a disposable service first. Do not infer user-manager delegation merely from the installed systemd version. Read back effective limits and exercise a CPU-burning child. [systemd delegation](https://systemd.io/CGROUP_DELEGATION/)

### 4.2 Exact service and startup changes

Update `scripts/install_systemd_service.sh` to include `Delegate=cpu memory pids`, `DelegateSubgroup=web`, accounting settings, and explicit `OOMPolicy=continue` so a worker OOM does not itself instruct systemd to stop the web service. Set `jobs/memory.oom.group=1` to contain a worker OOM to the complete job subtree and verify the web remains responsive in a real OOM test. Keep the existing secret source, loopback binding, watchdog, private permissions, aggregate `MemoryMax=768M`, and control-group shutdown. Do not set `CPUQuota` on the whole web service.

Before creating background threads or accepting HTTP, initialize delegated children in `platform/jobs/resources.py`: enable the available requested controllers on the delegated service root, create `jobs/`, and set/read back its limits. Touch only the service's delegated subtree. Keep the process in `web/`. Give `web/` a higher CPU weight than `jobs/`. On configuration failure, record executor-unavailable status, start the ordinary web service, and reject new heavy commands with 503; leave saved jobs intact and launch no child. Fixing configuration and restarting restores processing. The proposed unit settings follow the [systemd resource-control specification](https://raw.githubusercontent.com/systemd/systemd/main/man/systemd.resource-control.xml).

Each worker starts through a small standard-library bootstrap. It moves its own PID into `jobs/cgroup.procs`, verifies membership, then imports and invokes the domain handler. Heavy module loading and execution must follow successful placement. Use `subprocess.Popen`, `pass_fds`, and argument arrays; do not use `preexec_fn` in the multithreaded web server. Remove `NOTIFY_SOCKET`/watchdog notification variables from child environments so workers cannot represent web readiness.

Keep one lock per resolved database path; pass its descriptor to the child. A surviving child must prevent a replacement supervisor from starting overlapping work. Normal shutdown stops claiming, gives the active child a bounded grace period, terminates its process group if necessary, waits for exit, and releases the lock. Configure systemd's stop timeout longer than that grace/termination sequence. Use a 20-second grace plus 5 seconds for termination within a proposed 40-second service stop timeout; recover interrupted jobs durably.

### 4.3 Initial configurable values

These are concrete rehearsal defaults, not measured production sizing. Final deployment values must be recorded with the load-test report.

| Setting | Rehearsal default | Meaning |
| --- | --- | --- |
| `SWIMRESULTS_JOB_ISOLATION` | `required` in production; explicitly `off` in local tests/dev | Required mode does not start heavy work without verified isolation |
| `SWIMRESULTS_JOB_CPU_CORES` | `0.75` | All job descendants combined may use 0.75 core on average over quota periods |
| `SWIMRESULTS_JOB_CPU_PERIOD_US` | `100000` | Write `75000 100000` to `jobs/cpu.max` for the default |
| Worker concurrency | `1`, fixed for initial release | Global across imports and exports, not one per job type or club |
| CPU weights | web `100`, jobs `20` | Relative preference during contention; not a substitute for quota |
| `SWIMRESULTS_JOB_MEMORY_HIGH_MB` / `MAX_MB` | `256` / `384` | Worker pressure threshold and hard worker cap; test largest permitted files |
| Worker `pids.max` | `32` | Includes heartbeat threads and descendants; validate against real handlers |
| Heartbeat / lease | 20 / 120 seconds | Lease is failure-recovery metadata, not permission to overlap a living child |
| Idle safety poll | 60 seconds | In-process committed commands wake the supervisor immediately |
| Stage wall-clock limit | 15 minutes, configurable per handler | Includes CPU throttling; establish measured limits before production |
| Transient attempts | 3 total | Backoff after failures: 2 and 10 seconds with bounded jitter |
| Export artifact expiry | 24 hours from completion | Job metadata retained longer; downloads stop after expiry |

On an otherwise unrestricted two-core machine, 0.75 core corresponds to 37.5% of total core capacity; on one core it is 75%. It is not an instantaneous percentage of whole-host CPU. Ancestor quotas can make the effective budget lower. Cgroup quota and weight semantics come from the [Linux cgroup v2 documentation](https://docs.kernel.org/admin-guide/cgroup-v2.html).

The aggregate 768 MB service limit remains a final safeguard and can still kill the whole service if web plus workers exceed it. Measure the combined peak and web headroom; worker memory isolation reduces that risk but does not guarantee web survival under arbitrary memory load.

## 5. Data model: one scheduling authority

Use the next free results migration number, currently `031_background_jobs.sql`. Preserve import submission IDs, hashes, parser versions, source paths, artifacts, reviews, decisions, results, grants, and history.

### 5.1 Tables and indexes

| Table | Required fields and constraints |
| --- | --- |
| `background_jobs` | `job_id INTEGER PRIMARY KEY`; numeric `club_id` FK; `kind` allowlist (`import.parse`, `import.apply`, `export.results`, `export.entries`); `state` enum (`queued`, `running`, `waiting`, `completed`, `failed`, `cancelled`); `generation INTEGER NOT NULL`; `priority INTEGER`; `created_at`, `queued_at`, `updated_at`, `available_at`; `requested_by_type`, `requested_by_id`; nullable unique `lease_token`, `lease_until`; `attempt_count`, `cancel_requested`; safe `error_code`, `error_message`; originating `request_id` |
| `background_job_attempts` | `attempt_id` PK; job FK; generation, kind/stage, unique lease token, start/end, outcome, safe error code, wall/CPU durations, peak RSS, database-wait and write-lock duration; preserve historical import attempt IDs and values |
| `background_worker_status` | worker ID PK, heartbeat time, active job ID, isolation mode/effective CPU budget; replace import-only heartbeat storage |
| `background_club_schedule` | club ID PK and monotonically increasing last-dispatch sequence; dispatcher increments sequence in the claim transaction |
| Existing `import_jobs` | Add unique `background_job_id` FK. Retain public import status as a domain projection. Remove scheduling lease columns after data migration; only the shared queue owns claims |
| `export_jobs` | internal export ID PK; unique random public ID (at least 128 bits); unique background job FK; club ID; creator type/ID; mode and format; validated filter JSON; saved effective scope JSON; nullable planned-meet ID; policy version; snapshot timestamp and club access revision; private relative artifact key, MIME, safe download filename, bytes, SHA-256, expiry; reserved bytes; expired/revoked marker |
| `club_export_revisions` | club ID PK/FK; monotonically increasing visibility/scope revision, default zero; conservative invalidation of retained exports when club data access can change |

Store large import artifacts in their existing domain storage. The scheduler selects metadata, never parser/review blobs. Export filter and scope payloads must be bounded JSON (proposed 16 KiB each), with no executable functions, pickles, cookies, tokens, or client-selected filesystem paths.

Indexes: runnable work on `(state, available_at, club_id, priority, queued_at, job_id)`; per-club active counts; export creator/list pagination; artifact expiry; job attempts by job/generation; unique submission-to-envelope and export-to-envelope links. Use a unique partial index allowing at most one `running` job for this database as a second guard in addition to the inherited process lock. Add `UNIQUE(club_id, job_id)` on envelopes and composite references from export/domain links so an inconsistent job/club pair cannot be inserted. Import links must likewise validate the stable namespace resolves to the envelope's numeric club within the migration and command transaction.

Represent new tenant relations in `table_specs.py` and `shared_schema.py` with numeric club scoping and matching mutations. Internal scheduling/attempt/status relations need explicit infrastructure ownership declarations in those files, not exposure through tenant aliases. Keep these additions version-aware: do not accidentally add new tables to the historical migration-29 cutover inventories. Domain export repositories use scoped names; only the scheduler repository may enumerate all clubs' runnable metadata.

### 5.2 Offline transition from schema 30

1. Stop the service and prove its child cgroup is empty. Back up database, source, unit, and private inputs as the deployment contract requires.
2. Create one background envelope for each existing import submission, resolving numeric club ID from its stable namespace. Fail migration on an unresolved club; never assign a default club. Preserve historical actor strings as an explicitly typed legacy import actor when they cannot resolve to a stable account; never fabricate an account. Existing accepted import commands retain their current authorization semantics. New export commands require a stable current principal.
3. Map `uploaded` to queued parse, `needs_review` to waiting parse, `ready` to queued apply, and terminal states to corresponding terminal envelope states. Interrupted `parsing`/`importing` become queued parse/apply with the domain projection reset to `uploaded`/`ready` because no worker survives the offline stop.
4. Preserve artifact reuse and accepted decisions. Do not auto-confirm pending reviews or reinterpret completed/deleted/reprocessing submissions.
5. Copy existing attempts into the generalized attempt table, map their job IDs, retain stage/outcome/history, and mark genuinely unfinished attempts interrupted by migration. Then remove the old attempt table. Rename/rebuild heartbeat storage without carrying a stale available-worker signal into startup.
6. Remove import-only lease columns and pending-claim index. The old claim/heartbeat implementation must not remain runnable after cutover.
7. Validate all foreign keys, exact submission/artifact/decision preservation, attempt counts/mappings, and unchanged domain row counts and representative result projections.
8. Update deploy reconciliation specifically for these table replacements and intentionally recovered statuses. Do not disable protected-count checks globally.

Use the existing migration transaction conventions; if a Python data step is needed, integrate it in the offline migration path with rollback tests. Never create these tables on request/worker startup. Restore matching old code and database to roll back; old code cannot safely process the new queue schema.

### 5.3 Domain state versus execution state

The shared envelope is the only runnable-work and lease authority. `import_jobs.status` retains its existing user/API meaning and is updated with the envelope in the same transaction.

| Event | Envelope | Import projection |
| --- | --- | --- |
| Upload accepted | queued, `import.parse` | uploaded |
| Parse claimed | running | parsing |
| Preview saved | waiting, lease cleared | needs_review |
| Confirmation accepted | generation incremented, queued, `import.apply` | ready |
| Apply claimed | running | importing |
| Results and completion committed | completed | completed |
| Retry/reprocess accepted | generation incremented; appropriate kind queued | existing documented retry/reprocess target |
| Cancellation accepted | cancelled; lease invalidated | cancelled |

Existing auto-confirm behavior queues application atomically after parse. A generation changes whenever new accepted work replaces an earlier stage/request, fencing late work even when a submission ID is reused. Attempts belong to one generation. No second queue selects work from import status.

## 6. Scheduling, admission, and recovery algorithms

### 6.1 Deterministic claim

Within one short `BEGIN IMMEDIATE` transaction:

1. Confirm no active execution lease/child can overlap this claim. Recovery of expired work requires the old child to be gone, not merely an old timestamp.
2. Select clubs with eligible queued work (`available_at <= now`), ordered by oldest last-dispatch sequence; break ties by oldest queued job then numeric club ID. New clubs receive a turn before already-recently-served clubs.
3. Within the chosen club, use base priorities export `0`, confirmed import apply `1`, parse `2`. Effective priority is `max(-2, base - floor(wait_seconds / 60))`; smaller wins. Break ties by `queued_at`, then job ID. Waiting time begins at this stage's queue entry, including retry backoff; do not reset it every claim.
4. Claim one job with a new token and lease, insert its attempt, update domain projection, and advance that club's sequence. Commit before heavy imports, artifact decoding, or payload construction.

This provides club turns and aging within a club. It is fairness per bounded stage, not equal CPU seconds. A large running stage can delay the next club until completion/timeout. Do not display an exact queue position or ETA that priority changes can invalidate.

Example: club A submits 25 files while club B requests a workbook. If A is already parsing, that stage finishes; B then receives the next turn before A starts its next file. Both use the same CPU budget and never run concurrently in the initial release. A user opening an ordinary results page does not join this queue.

### 6.2 Admission and duplicate requests

Proposed initial ceilings: 1,000 outstanding jobs globally; 200 per club; three unfinished exports per principal and ten per club. Count queued/running/waiting envelopes; waiting-for-review submissions consume storage/admission capacity but no processing slots. Existing migrated backlogs may exceed new ceilings and must drain normally; reject only new work.

Check capacity and enqueue in the same transaction, after checking request idempotency. Existing submission/receipt replay and retry of an existing envelope do not consume new slots. A multi-file upload either queues the accepted batch atomically or returns a controlled capacity error and cleans up newly retained files. Preserve the existing 100-file/100-MB transport bounds.

Use `429` with `Retry-After` for principal/club admission ceilings, `503` for global/storage/executor unavailability, and bounded user-facing messages. Do not automatically resubmit indefinitely. Confirmation of an existing waiting envelope does not allocate another envelope and remains possible when new-work admission is full.

Retain `api_commands` idempotency. Export browser actions keep one idempotency key across network retries; a new explicit export action gets a new key. Do not reuse a completed workbook based only on filters: result data or permissions may have changed. Cross-user or cross-club artifact reuse is out of scope.

### 6.3 Worker lifecycle and failure semantics

The supervisor claims through an injected handler registry, then launches only that job ID/generation/token. The child opens its own scoped connection; neither SQLite connections nor Flask request objects cross process boundaries. Runtime composition supplies domain handlers; platform code does not import feature modules to discover them.

Lease renewal uses short-lived connections. A busy write transaction can delay heartbeat persistence; it must not cause a living child to be duplicated. The parent tracks child liveness and starts no next child until the current one exits. The inherited database process lock prevents a second supervisor while an orphan child lives. Supervisor heartbeat freshness and active-child liveness are distinct diagnostics.

Retry transient infrastructure failures at most three total attempts, then mark failed with an explicit Retry action. Parser validation errors, access failures, unsupported inputs, missing source files, and reproducible memory/size limits fail immediately with appropriate safe copy. Do not retry a deterministic poison job forever.

After worker loss, inspect the committed state before retrying: committed completion wins; otherwise reclaim using a fresh token. At-least-once execution can occur; accepted effects must be idempotent and fenced. Do not claim generic exactly-once delivery.

Parse/export cancellation may terminate a child, invalidate its token, and discard unpublished output. Preserve the existing rule that active `importing` application is not user-cancellable; return 409 for that request. Unexpected process termination must still roll back an uncommitted file. Club retirement cancels uncommitted work atomically; if an import committed first, preserve that completed history and then retire the club.

During a database outage, keep the web available where possible, back off supervisor operations, and show executor recovery. In required-isolation mode a configuration failure is visible and blocks heavy execution; it never falls back to uncapped work. Admission may retain imports during an ordinary worker restart as today, but new heavy commands return 503 when isolation itself is known unavailable. Receipt replays still return the original accepted job without executing it again.

## 7. Import integration and database lock work

Replace `imports/runtime.py` with shared runtime infrastructure and remove its old wake-event registry after all callers move. Move execution orchestration out of `imports/worker.py`; retain domain handlers in `imports/jobs.py`. Remove the old standalone worker command/module path once tests and operational references use the new execution entry point; no compatibility re-export.

Update `imports/commands.py`, `imports/api.py`, and `imports/repository.py` so enqueue, confirmation, retry, reprocess, cancelled-upload restart, and batch confirmation change domain state and scheduler envelope atomically. Signal the shared wake event only after commit. Preserve existing submission URLs, public states, response envelopes, approval projection, and actual reviewer identity. Adapt the existing `worker` readiness field to the shared executor with additive safe fields only.

Measure actual write-lock duration starting at successful `BEGIN IMMEDIATE`, separately from time waiting to acquire it. Current `db_wait_ms` is not that measurement. Record both in attempt diagnostics.

Refactor application in this order:

1. Decode artifact and normalize source-only values before obtaining the writer lock.
2. Profile identity lookup, result writes, roster/entry reconstruction, and completed-review generation separately.
3. Hoist pure calculations out of the transaction. Batch equivalent SQL operations and reuse indexed lookups without changing matching rules.
4. For anything derived from mutable database state outside the lock, recheck its version/identity assumptions after `BEGIN IMMEDIATE` before applying. Do not replay stale precomputed identity decisions blindly.
5. Build the completed snapshot from authoritative applied outcomes where equivalent, replacing redundant work only with exact regression proof.
6. Keep identity updates, current-path evidence, results, participation, entries, domain completion, and scheduler completion in one transaction.

Do not sleep, wait for scheduling, or perform export rendering while holding an import write transaction. Quota throttling still slows code inside it; validate the write latency under the actual quota. If acceptable lock durations cannot be reached for supported large files, stop release and design staging plus atomic publication, or a database migration, as separate work. Do not quietly split committed results into partially visible chunks.

SQLite WAL permits reader/writer overlap but still has a single writer; long read snapshots can also delay checkpoints. Close export read transactions before workbook rendering. [SQLite WAL documentation](https://www.sqlite.org/wal.html)

## 8. Export behavior, authorization, and artifacts

### 8.1 Request and snapshot semantics

Queue all supported export formats initially, including CSV; this prevents a supposedly small format from becoming an uncapped large read/render path. Preserve direct screen reads and existing presentation-only browser filtering.

Validate format, scalar IDs, selected groups, tenant, role, capability, CSRF, and idempotency in the web request. Do not call `build_spreadsheet_payload`, `build_export_sheets`, or a renderer in the enqueue transaction. A cheap object/scope existence check is allowed; authoritative dataset construction occurs in the worker.

Persist explicit export mode: `results.current_csv`, `results.group_workbook`, `results.group_csv_zip`, `entries.xlsx`, or `entries.csv`. Keep current CSV-versus-CSV-ZIP behavior explicit; do not infer it differently on retry. Extract current form normalization into domain services shared by HTML and JSON adapters.

Snapshot policy: use saved data at the start of execution. Open one read transaction, resolve permissions, validate the original saved filter scope, read all required export data, record `snapshot_at`, and close the transaction/connection before rendering. Never hold a read transaction while writing a workbook. Meet exports use saved entries, not unsaved browser selections. A retry that has no published artifact takes a new snapshot; show its actual timestamp.

Filter allowed/requested groups before constructing export sheets, avoiding the current full-sheet-build-then-filter cost. Preserve the same reusable eligibility/projection rules and exact formatted output. Do not add a separate standards classifier or change relay candidate bounds.

### 8.2 Authorization contract

Use a stable principal type/ID plus numeric club ID. Factor a non-request authorization resolver under `access/` that reuses current account/scope rules; `AccessContext.from_request()` cannot be called in a subprocess without a real request. File-backed owner membership must use the same current configured owner source, not a cached session assertion.

Result exports retain current view permissions; entry exports retain their current object and view scope. Do not accidentally require meet-edit permission for read-only entry export unless the existing contract already requires it. Family users remain unable to create, list, cancel, or download export jobs because current exports are coach-side POST workflows; adding family exports is not part of this task.

Check access at submission, worker execution, metadata/status access, cancellation/retry, and download. Initial policy: jobs belong to their requesting principal; global owners may inspect safe operational metadata, but cannot bypass the artifact's data-scope checks through a diagnostics URL.

If permissions narrow so the original dataset is no longer authorized, fail the job or deny its artifact and require a fresh export. Do not silently broaden or silently regenerate a different scope. Broadened permissions never expand a saved job. Revoked/inactive accounts and retired clubs cannot retrieve files. A conservative authorization fingerprint change may invalidate an artifact even when some rows remain viewable; document that behavior.

Account checks alone do not detect removed result grants or changed roster visibility. Increment `club_export_revisions` in the same transaction as result/source removal, transfer/grant changes, roster replacement/removal, profile changes affecting gender/age scope, and club retirement. Include successful import application conservatively because it can alter identity/roster membership. Implement this through a small infrastructure repository helper called by the owning command services, with a mutation inventory and regression tests for every listed path. Save the revision in the export read snapshot and compare it before publication and every download. A mismatch makes the artifact unavailable and requires a fresh export; a cheap revision read avoids rebuilding the dataset during downloads. This intentionally invalidates some still-safe exports rather than serving potentially withdrawn data. Account-role/scope checks remain separate and fresh.

### 8.3 Artifact storage and publication

Use `results/job_artifacts/<numeric-club-id>/<opaque-export-id>/<generation>/` outside static files, resolved through `shared/paths.py`. Directories 0700, files 0600. Reject symlinks and traversal; server-generated keys only. Keep source upload paths and worker filesystem paths out of status JSON.

Refactor renderers to write to a supplied file-like output/path rather than return a complete bytes buffer, updating callers and content tests together. Reuse existing layout/style/CSV-escaping logic. Openpyxl may still hold workbook objects in memory; worker memory limits and populated measurements remain necessary.

Write to a generation-specific temporary file, enforce output-size limits while writing where possible, close/flush it, compute size/hash, and atomically rename it within the same filesystem. In a short transaction check the current lease/generation and cancellation, then publish artifact metadata plus completed state. If rename succeeds but the database transaction fails, the unreferenced file is an orphan, not a downloadable completed job; reconciliation deletes or validates it before any retry publication.

Initial ceilings: 64 MiB per export, 512 MiB retained artifacts per club, 2 GiB globally, plus a minimum free-space reserve measured against uploads/database/deployment needs. These are distinct from existing upload retention limits. Reserve artifact capacity transactionally before generation; release unused reservation on completion/failure. Reject jobs before consuming reserved disk headroom. Validate these defaults against supported populated exports.

Provide an authenticated file response without loading the whole artifact into web memory. Preserve safe filenames, Content-Disposition, private/no-store caching, and correct MIME types; disable response recompression for already-compressed XLSX/ZIP. Authorization occurs before opening/streaming the file. A download already started cannot be recalled after subsequent revocation.

Expiry cleanup runs as bounded maintenance between jobs/on idle wake, with a maximum deletion batch and a persisted next deadline so it also runs during sustained load. Check expiry on every download; return 410 to the authorized owner for expired artifacts even before cleanup. Use file streaming that opens the descriptor after authorization and handles cleanup races cleanly. Retain safe job metadata for 30 days initially; retain import audit history under its existing policy. Reconcile stale temporary files and orphan completed artifacts after crashes.

## 9. HTTP and browser contracts

### 9.1 New routes

All routes below require `/club/<slug>` and central endpoint authorization. JSON responses follow the existing `{data, error, meta}` envelope; binary downloads are the explicit exception.

| Method and path suffix | Contract |
| --- | --- |
| `POST /api/v1/exports` | JSON kind/mode/format/filter input, CSRF and idempotency key; 202 `{id, status, status_url, page_url}` and Location pointing to metadata |
| `GET /api/v1/exports` | Requesting principal's exports only; cursor and limit 1–100; metadata only |
| `GET /api/v1/exports/<id>` | queued/running/completed/failed/cancelled/expired; safe stage, timestamps, expiry, retry eligibility, download URL only when available |
| `POST /api/v1/exports/<id>/cancel` | CSRF + idempotency; queued or running export cancellation; 200 accepted/current state; race-safe completion semantics |
| `POST /api/v1/exports/<id>/retry` | CSRF + idempotency; 202 for retryable failure, same resource/new generation; no artifact reuse after scope changes |
| `GET /api/v1/exports/<id>/download` | Fresh authorization, completed/unexpired artifact; streamed file; 409 not ready, 410 expired, 404 for foreign/missing resource |
| `GET /exports` | Reloadable export history/status page for the current principal |
| `GET /exports/<id>` | Server-rendered job status and Download/Retry/Cancel controls |

Implement HTTP adapters under `results/exports/web.py`; result export services remain there, while entry rendering/selection stays in `meets`. Register runtime handlers explicitly in runtime composition. Implement export job reads as direct command-resource reads following the established submission-resource pattern, using the common API envelope/access machinery. Leave the existing nine query registry contracts unchanged; update the route snapshot and document export resources separately.

Keep the existing two export POST URLs and endpoint names as supported progressive HTML forms, changing their implementation to enqueue and return 303 to `/exports/<id>`. They are presentation adapters to the same enqueue service, not another renderer. Include a server-issued form idempotency key. When JavaScript is available, submit through the JSON API and show the accepted job without navigating away. Honor the clicked submitter's `formaction`/`formmethod` when translating existing forms.

This intentionally changes old binary POST response behavior; update API/feature documentation and tests. Repository inspection found browser form callers; check any external clients before release. Do not retain an unbounded synchronous export fallback.

Status responses contain no artifacts, review JSON, raw errors, private source paths, or other users' jobs. Use opaque public export IDs, but do not treat unguessability as authorization. Errors preserve request IDs. Existing submission API URLs and import states remain unchanged.

### 9.2 Frontend implementation

Add `static/exports.js` and `templates/exports.html`/`export_job.html`; register Alpine components on `alpine:init` through the existing workspace asset loading path. Update `static/sheet.js`, `templates/spreadsheet.html`, and relevant navigation/help copy. Reuse current dialog, pending-state, request-owner, and notification patterns.

Show Queued, Preparing spreadsheet, Ready to download, Failed with safe reason, Cancelled, or Expired. Use indeterminate progress unless a handler reports a measured denominator. Display snapshot and expiry timestamps. Do not show CPU quotas, cgroup names, or scheduling internals to ordinary users.

Poll active visible jobs every 2 seconds, backing off to 10 seconds for long waits and pausing when the page is hidden. Resume with an immediate refresh when visible. Stop on terminal states. `destroy()` aborts fetches and clears timers/listeners; stale responses cannot update a different job or club. Polling never reads artifact/review blobs. Completed downloads require a click; do not rely on delayed automatic downloads that browsers may block.

Provide a persistent Exports link so completion does not depend on the original tab staying open. HTML status pages remain usable by manual refresh if scripting fails. Browser coverage must test direct and dynamic entry, actual CSP, click deduplication, failed network retries, submitter format selection, reload, and navigation away/back.

## 10. Observability and acceptance targets

Extend owner diagnostics instead of introducing a new monitoring service. Report web process metrics separately from job cgroup CPU usage/throttled time, worker memory current/peak/events, queue counts by state/kind, oldest runnable wait, active stage, attempt/retry counts, processing/writer-lock durations, artifact bytes, and isolation health. Label CPU units as core-equivalents or percent of one core; do not mix host percent with per-process percent.

Log job ID, generation, club ID, kind, attempt, safe error code, request ID, and durations. Do not log payloads, roster names, artifact contents, source paths, credentials, or broker URLs with secrets. Reuse existing audit redaction.

Add `scripts/benchmark_background_work.py` using disposable populated data and actual HTTP requests. Measure baseline and competing-work runs on equivalent resources. Exercise two clubs, a 25-file mixed batch, the supported maximum upload scenario, workbook exports, and representative read/write requests. Use synthetic or explicitly private disposable fixtures; never apply these tests to live results.

Proposed release targets, to be confirmed during baseline rather than presented as achieved:

| Check | Gate |
| --- | --- |
| Actual worker CPU cap | Over sustained 30-second windows, aggregate worker CPU time stays within configured quota plus documented measurement tolerance (initially 10%); inspect kernel throttling counters |
| HTTP reads under background load | p95 no worse than `max(1.5 × baseline p95, 750 ms)` for the representative route set; report each route separately |
| Ordinary writes under background load | p95 no worse than `max(1.5 × baseline p95, 1500 ms)`; no unhandled SQLite busy/500 errors |
| Export acceptance | p95 under 500 ms at target load, excluding upload/network transfer; no workbook/data construction before acceptance |
| Write lock | Measure all stages; target p95 below 250 ms and flag any hold above 1 second for analysis; interactive-write gate remains mandatory |
| Fairness | With both clubs runnable, no club receives a second turn before the other receives one; waiting jobs age ahead of continually arriving higher-priority jobs |
| Recovery | Restart at parse, apply, render, and publication boundaries; jobs recover or visibly fail within the lease/retry policy; no duplicate domain effects |
| Content correctness | Exact imported times/history/source evidence and workbook/CSV data/style parity |
| Resource safety | No web restart/OOM, orphan executing child, leaked SQLite connection, or permanently growing temp/artifact store |

A full CPU quota test requires a real cgroup-enabled Linux test service. Unit tests that assert configuration strings are necessary but insufficient. If that environment is unavailable, report the unverified deployment gate; do not claim CPU isolation from ordinary pytest results. Do not tune pass criteria after a failing run without documenting the change and its product impact.

## 11. Implementation work packages and file map

Execute in this order; each package has a concrete exit condition. These are implementation steps, not permission checkpoints.

| Package | Files/actions | Exit condition |
| --- | --- | --- |
| P0 Baseline and capability | Add `scripts/check_job_isolation.py`, `scripts/benchmark_background_work.py`; extend `platform/runtime_metrics.py` where needed; inspect real host capabilities read-only | Saved baseline report, supported cgroup topology, final rehearsal limits selected |
| P1 Isolate existing import execution | Add `platform/jobs/resources.py`, `config.py`, and worker bootstrap; update server startup, import launcher, installer and server tests | Actual import children capped; web uncapped by worker setting; shutdown and missing-isolation behavior proven |
| P2 Shared durable scheduling | Add migration, `platform/jobs/models.py`, `repository.py`, `service.py`, `runtime.py`, `worker.py`; add `runtime/jobs.py` for explicit handler composition; update schema metadata and deploy reconciliation | One authoritative scheduler; migrated states/attempts preserved; deterministic fairness/recovery |
| P3 Move imports completely | Add `imports/jobs.py`; update commands/API/repository/application and club retirement; delete old runtime/worker/claim/heartbeat paths after callers move | Existing import API and exact result/history tests pass through shared execution |
| P4 Shorten import writes | Refactor measured preparation/snapshot/query costs in import service/application/repository, maintaining transaction boundaries | Supported imports meet interactive read/write gates under quota |
| P5 Export backend | Extend `results/exports/models.py`, `repository.py`, `service.py`; add `jobs.py`, `web.py`; update `meets/exports.py` and add `meets/export_jobs.py`; add non-request access resolver | Async generation, scope checks, private artifacts, publication/recovery/expiry proven |
| P6 Export browser flow | Add exports JS/templates; update sheet JS/templates, workspace assets/navigation, form keys, endpoint authorization | Direct/dynamic/CSP workflows pass; legacy HTML forms enqueue via the same service |
| P7 Operations and delivery | Extend admin diagnostics, cleanup, deployment exclusions/smokes/rollback; update listed docs; run mixed-load and full regression | Documented CPU and latency results, fresh/upgrade/rollback rehearsal, deploy-ready package |
| P8 Remaining measured workloads | Follow section 14's explicit decisions and scope changes | No undisclosed heavy request path in the supported protection claim |

Shared infrastructure imports no domain web adapters. Runtime composition registers handler functions and any transition callbacks; domain modules may import platform jobs but never runtime. After the standard-library cgroup bootstrap, worker startup invokes `swimresults.runtime.jobs`, which composes handlers and calls `platform/jobs/worker.py`; the platform executor does not import runtime to find handlers. Keep one process connection per handler, fresh heartbeat connections, and no cached SQLite connections.

P1 may use the existing import queue as an independently shippable improvement. P2/P3 form one schema/code release; never deploy a migrated database with both old and new claim loops. P5/P6 likewise ship together so export UI and response contracts agree.

## 12. Required test coverage

Use real SQLite and Flask fixtures. Add targeted new files only for distinct contracts; retain observable tests and remove tests that solely assert deleted import-specific wiring.

| Test location | Required cases |
| --- | --- |
| `tests/test_background_jobs.py` (new) | Atomic admission and receipt replay; single running slot; club rotation; aging; generation fencing; retry/backoff/exhaustion; waiting review excluded from execution; capacity counts; retired clubs |
| `tests/test_job_resources.py` (new) | Configuration validation; delegated subtree only; child-before-heavy-import placement; inherited lock; missing controller behavior; limit readback; actual Linux quota/memory tests with explicit skip reason when unavailable |
| `tests/test_export_jobs.py` (new) | No rendering in request; scope preservation/revocation; processing snapshot; all five modes; byte limits; file publication crash windows; cancellation; expiry/cleanup/download races; metadata redaction; owner restrictions |
| `tests/test_import_runtime.py` / `test_import_worker.py` | Actual server startup/restart/wakeup, graceful/forced shutdown, no overlapping child after lease expiry, heartbeat connection closure, shared-worker readiness |
| `tests/test_submission_api.py` / `test_import_lifecycle_edges.py` | Existing submission states/actions, atomic batch review, repeat commands, changed source path on cancel/re-upload, reprocessing rollback, deleted-meet restoration |
| `tests/test_webapp.py` / `test_championship_age_integration.py` | Read generated async artifacts and assert exact same cells, references, styles, CSV escaping, selected groups/rosters/eligibility and meet entries |
| `tests/test_routes_auth_matrix.py` / `test_api_contracts.py` | Every new endpoint, bare tenant paths fail, foreign IDs, family denied, revoked access, CSRF/idempotency, API envelopes, 202/303/binary contracts |
| `tests/test_browser_workflows.py` | Both export entry points/formats, one request on repeated click, reload/history/navigation, cancel/retry, delayed completion, request cleanup, CSP/page errors, accessibility |
| `tests/test_infra_database.py` / `test_server_config.py` | Populated upgrade/failure rollback, older supported upgrades, attempt mapping, no request DDL, installer/deploy exclusion and precise reconciliation changes |
| `tests/test_source_layout.py` and fixture | Keep 11 groups and dependency rules; deliberately update route/query snapshot only for intended routes |

Run focused suites while implementing, then the broader appropriate integration suite once near handoff, including real HY3/MDB and browser coverage. Tests must use temporary databases and `SWIMRESULTS_ENV_FILE=/dev/null` where the existing fixtures require it. Never pass pytest `--timeout`. Do not claim a full pass from a terminated run.

## 13. Documentation and rollout

Update delivered behavior in `docs/README.md`, `architecture.md`, `source-layout.md`, `hosting.md`, `db_schema.md`, `api-v1.md`, `query-api.md`, `security.md`, `features.md`, `design.md`, and `feature_test_matrix.md`. Keep historical incidents intact; link them as rationale rather than rewriting their chronology. Update all three agent guides identically for the new general processor and ownership. Do not mark unrelated backlog entries complete.

Deployment rehearsal must include:

1. Current source/worktree review; locked dependencies; no production data tests.
2. Capability/isolation probe on an equivalent user service.
3. Populated schema-30 backup containing every import state and historical attempts; migrate offline and compare protected facts.
4. Stopped web service and confirmed stopped child before production-style backup/migration. Preserve new artifact directories during source rsync and exclude them from source releases/logs.
5. Deploy matching code/schema/service, start only the normal backend, confirm worker isolation from effective cgroup state, and verify inherited aggregate memory/shutdown behavior.
6. Smoke actual authenticated import and export on a staging club/database, ordinary views/writes, permission revocation, expiry, restart, and current `/health` behavior. Health remains a minimal web/database probe; owner diagnostics report worker health.
7. Observe mixed-load p95, CPU quota, writer waits, memory, queue age, and artifact disk use for a sustained run. Record exact configuration and dataset sizes.
8. Rehearse restoration of matching old source, database, and unit. New export artifacts are private orphan files after rollback and may be cleaned separately; never delete retained uploads or restore only code across a schema change.

Roll out the import-isolation-only package first if it meets its gates independently. Roll out the shared queue and async exports after content/security/recovery tests. Do not release a bypass flag that runs failed background work synchronously in web requests. Emergency operation may pause new claims while keeping the web and saved queue available.

## 14. Remaining CPU-heavy intake: explicit follow-up decisions

The initial release does not move archive extraction/hash work or roster parsing automatically. P0 benchmarks these paths at documented size/count limits. P8 is required before claiming comprehensive protection for all imports.

| Path | Trigger for further work | Exact next design |
| --- | --- | --- |
| Meet ZIP extraction/hashing | Violates interactive latency/CPU goals during concurrent uploads | Persist bounded raw uploads first; create a durable upload-batch receipt and queued `upload.prepare` job; worker validates/extracts/hashes, then atomically creates per-file submissions; add batch status API/UI because submission IDs cannot exist until extraction finishes |
| Roster CSV/XLSX preview | Violates goals at supported row/expansion limits | Retain private source and validated target roster; queue `roster.preview`; publish saved scoped preview; preserve existing review/confirmation UX and identity validation |
| Roster application | Long transaction breaks ordinary-write goals | Queue the accepted durable roster command; preserve all-or-nothing membership and identity rules; apply version checks and the same bounded transaction investigation |
| Large Group Times/read queries | Still degrade latency after background isolation | Profile and optimize existing scoped projections and response construction; only introduce asynchronous reports if a measured workload requires them |
| Relay builder | No measured regression | Keep the current exact-roster selection and top-four-per-stroke solver; no solver redesign |

For `upload.prepare`, keep path/count/compression/expanded-byte protections intact even though full archive validation becomes asynchronous. The request still bounds raw bytes and validates safe storage, and rejected archives never create results. Admission must bound raw staging disk and queue capacity before extraction; file-count limits enforced during extraction roll back the whole batch. This changes the current submission-create response/workflow and requires its own versioned API contract review, migration, and browser tests; do not smuggle it into the initial export change.

Email is I/O-heavy and can be considered separately; do not make verification/reset delivery wait behind the same single CPU slot merely because it is background work.

## 15. What changes if a different queue is selected

These are alternative implementation paths, not four components to install together. Sections 4, 7–10, and the domain/security/rollout tests still apply.

For any library alternative, add a private `background_dispatches` outbox table in the offline migration: dispatch ID, envelope FK, generation, allowlisted task name, unique `(job_id, generation)`, publication state, attempt count, next-publish time, published time, delivery deadline, and safe error code. Only IDs/generations cross the transport. Domain acceptance and outbox creation commit together. Publication occurs outside that transaction; a crash after publish but before marking sent is handled as duplicate delivery. A sent row is not proof of execution or completion.

The fair dispatcher reserves at most one outstanding execution delivery for the initial global slot. The consumer atomically claims that exact envelope/generation when it starts, not while the publisher is waiting on the broker. Expired delivery reservations are reconciled against live execution before republishing. Stale/duplicate messages exit without effects. Retry/reprocess creates a new generation and dispatch row. This keeps the application ledger authoritative and makes queue reconstruction possible; do not also allow the custom executor to run those envelopes.

The backend may supervise the Huey/RQ/Celery consumer child in the delegated `jobs/` subtree to retain automatic lifecycle ownership. The consumer and all process workers share the aggregate quota; brokers are separate managed services with separate resource budgets. Extend the process lock, stop/restart logic, and watchdog separation to cover the complete consumer tree. If using separate consumer units instead, use section 15.4's lifecycle design. Library-specific startup scripts must never fork workers before resource placement.

### 15.1 Huey alternative

Add/pin Huey; use `SqliteHuey` in a separate private queue database, not implicit runtime tables in the results schema. Provision its storage through the offline setup/migration path and verify the pinned library does not need schema-changing startup against provisioned storage. Run one process worker and disable unused periodic scheduling. Rehearse supported worker recycling, graceful signal, and timeout options against the pinned version. Keep the same aggregate job cgroup.

Retain application execution envelopes and an atomic outbox in the results database. A publisher reads committed outbox rows, sends only an envelope ID/generation, and marks delivery; duplicate delivery is harmless because the handler claims/fences the envelope. Reconcile runnable envelopes without live executions after interruptions. A signal callback alone cannot recover SIGKILL or host loss. Huey explicitly does not acknowledge completed tasks or guarantee at-least-once delivery. [Huey consumer documentation](https://huey.readthedocs.io/en/latest/consumer.html#consumer-shutdown)

Club fairness still requires application admission before dispatch; send at most one selected job into the consumer at a time. Huey priority is not a tenant policy. Configure private storage backup, orphan detection, queue reconstruction from envelopes, and consumer lifecycle. Failure tests include results-DB commit before queue publish, publish before receipt update, and interrupted work missing from the queue.

This keeps much of the custom durability layer while adding another store/consumer, which is the principal reason it is not recommended here. Do not try to make Huey's internal SQLite connection share an application transaction through unsupported internals.

### 15.2 RQ alternative

Add/pin RQ with a supported Redis or Valkey deployment. Configure loopback/private access, credentials where applicable, persistence policy, disk/memory monitoring, and no eviction of queue keys. Budget broker memory separately from the web and job cgroups. Broker loss is a deployment failure mode even if the web/results database remains healthy.

Use one standard RQ worker/workhorse slot, explicit task timeouts and bounded retry intervals. Enqueue only allowlisted handler IDs and JSON-safe envelope IDs/generations; avoid a public arbitrary-function/pickle interface. Verify the chosen RQ serializer and worker configuration together. Keep authoritative user status in the results database rather than copying RQ exception tracebacks into API responses.

Use a transactional outbox plus dispatcher/reconciler as described for Huey; results SQLite and Redis cannot commit atomically. Configure exception/abandoned-job handling explicitly: RQ documents abandoned work being moved to its failed registry, which is not equivalent to automatic safe recovery of this application's command. [RQ exception documentation](https://python-rq.org/docs/exceptions/)

Implement club turns before sending work, and keep broker pre-dispatch small enough that new high-priority jobs are not trapped behind a whole import batch. Preserve application effect fencing even when RQ job-ID deduplication is enabled. Test broker restart, data loss/rebuild from envelopes, publisher crash, duplicate delivery, worker loss, and persistence restore order.

Choose this if the team values RQ's standard worker tooling enough to operate Redis/Valkey. It does not by itself permit workers on another host: SQLite and private source/artifact paths still reside on the application host. [RQ architecture](https://python-rq.org/docs/), [worker behavior](https://python-rq.org/docs/workers/)

### 15.3 Celery alternative

Add/pin Celery and select one supported production broker. For a new dedicated deployment, evaluate RabbitMQ durable queues; if Redis is already operated, explicitly size/configure persistence and visibility behavior. Avoid introducing a result backend when the application's own job tables already provide user-facing status.

Use prefork concurrency 1, `worker_prefetch_multiplier=1`, and `worker_max_tasks_per_child=1`. Use JSON-only accepted task serialization and allowlisted handlers. Configure `task_acks_late` for idempotent handlers and evaluate `task_reject_on_worker_lost` with bounded poison-job handling; acknowledgement settings must be verified with kill tests. Late acknowledgement alone does not guarantee redelivery for every worker-loss case. [Celery tasks](https://docs.celeryq.dev/en/stable/userguide/tasks.html), [worker optimization](https://docs.celeryq.dev/en/stable/userguide/optimizing.html)

Keep transactional outbox, application effect fencing, club-fair admission, and broker reconstruction/reconciliation. Do not use Celery task rate limits as a CPU cap or a global per-club fairness promise. Avoid scheduling unrelated periodic work/Beat until required. Add broker/worker health, credentials, persistence, shutdown order, and failure-mode testing to deployment and rollback.

Choose Celery when distributed execution, established Celery operations, or substantial dependency workflows are concrete requirements. Multi-host execution still requires moving application data/storage access beyond a shared local SQLite file. Its general capabilities are useful, but do not remove that architectural constraint.

### 15.4 If delegated single-service cgroups are unavailable

Use a separate worker service with its own CPUQuota/CPUWeight/MemoryMax and an application target tying web/worker lifecycle together. This is an explicit alternative to the current single-service contract, not the default plan. Disable the in-web executor in that deployment; never start both claim loops.

Update installer/deploy/rollback to manage web, worker, and target together, stop both before migration, restore matching units, and test restart/stop dependencies. The current in-process wake event will not cross that boundary: add a private local notification socket or a bounded read-only worker poll, with durable queue state authoritative. Preserve one supported start/stop command for operators. Validate user-manager CPU-controller availability here too; separate units cannot manufacture a controller the host does not delegate.

## 16. Definition of done and unresolved facts

The implementation is complete only when ordinary browsing and writes meet the agreed load targets while heavy jobs run, actual worker CPU usage is bounded, supported imports/exports preserve exact content and access scope, restart/cancellation/publication failure tests pass, and production deployment/rollback are rehearsed.

Facts still to establish during P0: current deployment host CPU allocation/systemd/controller availability; measured largest supported import/export memory and transaction durations; external consumers of the old binary POST responses; and whether upload/roster intake needs the P8 extension to satisfy the desired protection scope. These are named investigation tasks with release gates, not assumed answers.

Recommendation remains the custom extension because the app already owns durable domain commands and recovery. Reconsider RQ or Celery if operational requirements change; reconsider Huey for simpler independent jobs. Do not replace proven import semantics solely to obtain a queue decorator.
