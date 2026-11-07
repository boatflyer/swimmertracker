# Tenant connection setup — October 17, 2026

Implementation and proof for [GitHub #56](https://github.com/boatflyer/fmc-swim-tracker/issues/56). This is local backend evidence against the existing pending-work baseline; it does not establish deployed performance or complete #6/#7.

## Implementation

Every tenant connection previously constructed 63 TEMP mutation triggers alongside 23 scoped views, even for query reads. Each schema check also enumerated and parsed release migration filenames. `NamespaceAccessMode` now keeps every read alias while skipping all trigger builders for registered queries and the separately audited meet list/detail API reads. The route policy is server-owned and runs before authorization opens its connection; GET alone does not select read mode. SQLite `query_only` is enabled after setup. Commands, jobs, provisioning and unreviewed routes retain the full writable default. Dropping a view replaces its attached triggers without three additional DROP statements.

The expected migration sequence/labels are derived once at module initialization from validated immutable release files. Actual schema/version rows, numeric club lookup and retirement state still come from each connection. Live account revisions, permissions and family-link checks remain on every protected request. There are no persistent schema changes, globally shared connections, database-validation caches or metadata caches in this change.

## Controlled handler comparison

- Frozen private SQLite backup of the existing local database, migrated offline on that backup only to the existing pending schema 1.16.0 / ledger 40. Aggregate dataset: 2 clubs, 451 club-athlete relationships, 9,890 result facts, 9,202 sources, 9 rosters, 1,193 memberships, 27 planned meets. This differs from the larger dataset in the original issue audit and is not substituted for its production/browser target.
- Normal signed coach session, live database authorization. Dashboard query, paginated meet list, default roster list and CSRF/idempotency/revision-protected PATCH of an existing meet. PATCH writes fixed notes on the isolated backup; every response verifies the exact committed value. Each block starts from the same frozen input snapshot, with a warmup per route.
- Alternating blocks: after-1, before-1, after-2, before-2; ten samples per block, twenty samples per condition. Same harness and data, no simulated network/CPU throttling. Warm process and uncontrolled OS/SQLite caches and host scheduling. No browser rendering is included in these handler measurements.
- Complete dashboard, meet-list and roster JSON data match across every sample and all four blocks (SHA-256 comparisons, with no payloads retained in the aggregate reports). Each successful response remains private/no-store. Source fingerprints are checked before/after each block.

Before source (`src`, `static`, `templates`, `migrations`): `85f67b7d232c8e9965d1b9932dd789903bc47ae0be40136ab38fef61db48cb85`. After: `b40b8477118930b374dad5377a3b994aad1e2c31e98ef0d26c2177dcb7f50200`. Both blocks for each condition used the same fingerprint. Existing unrelated work is included in both baselines.

All timings below are milliseconds, median (minimum–maximum). Stages nest/overlap and must not be added. Instrumentation measures construction and execution together for namespace setup, and SQL execution separately for views/triggers/metadata.

| Request | Complete handler before | After | Connection before | After |
| --- | ---: | ---: | ---: | ---: |
| dashboard | 18.71 (18.06–19.87) | 11.11 (10.41–14.44) | 11.79 (11.42–12.68) | 4.46 (4.30–4.77) |
| meets | 14.56 (14.21–16.58) | 6.99 (6.59–16.45) | 11.82 (11.56–13.79) | 4.49 (4.23–7.37) |
| roster | 72.42 (70.76–101.25) | 65.95 (63.55–93.74) | 12.23 (11.80–35.92) | 4.71 (4.50–12.83) |
| mutation | 18.57 (17.69–21.98) | 17.17 (16.46–20.19) | 12.00 (11.55–13.20) | 10.77 (10.54–14.25) |

| Dashboard setup stage | Before | After |
| --- | ---: | ---: |
| SQLite file open | 0.09 (0.08–0.12) | 0.08 (0.07–0.09) |
| Runtime PRAGMAs | 0.98 (0.91–1.03) | 0.97 (0.92–1.16) |
| Live schema validation | 0.36 (0.34–0.39) | 0.11 (0.10–0.22) |
| Complete namespace construction | 10.34 (9.96–11.24) | 3.28 (3.13–3.53) |
| Table metadata execution | 0.33 (0.30–0.38) | 0.26 (0.24–0.32) |
| View SQL execution | 1.78 (1.70–1.90) | 1.60 (1.47–1.71) |
| Trigger SQL execution | 4.87 (4.75–5.77) | 0.00 (0.00–0.00) |
| TEMP DROP statements | 0.41 (0.39–0.50) | 0.13 (0.12–0.17) |

| Work per request | Before | Read after | Mutation after |
| --- | ---: | ---: | ---: |
| Scoped request connections | 1 | 1 | 1 |
| TEMP views | 23 | 23 | 23 |
| TEMP write triggers | 63 | 0 | 63 |
| Metadata inspections | 21 | 21 | 21 |
| Release migration directory scans | 1 | 0 | 0 |
| Explicit TEMP DROP statements | 86 | 23 | 23 |

Read routes invoke zero write-trigger builders. Connection creation and handler reuse are structurally asserted against real SQLite. Mutation audit logging retains its existing separate short-lived unscoped connection; the one-connection invariant refers to the request-local domain connection, not the independent audit sink. File-open instrumentation on mutations includes that audit connection.

## Remaining work and limits

After splitting triggers, metadata inspection is about 0.26 ms, while view SQL execution is about 1.60 ms and runtime PRAGMAs about 0.98 ms. These measurements do not justify a metadata cache keyed by file/schema/ledger identity; introspection remains live. Remaining namespace time includes numeric club lookup, column/view-string construction and Python/SQLite overhead. Most remaining roster handler time lies outside connection setup. The original [cross-page audit](request-compute-2026-10-17.md) and issues #57–#62 cover separate report/repository/serialization work; this change does not claim to fix them.

The backend savings are not full-page readiness measurements. Direct and dynamic Individual/Group Times and family-preview workflows run in Chromium with the real CSP; see verification below. No 500 ms target, mobile speed, off-screen paint or deployed-production gain is inferred from handler timings.

## Reproduction

Use `scripts/benchmark_connection_setup.py --database /private/frozen.sqlite --club CLUB --account-id ID --runs 10 --output /tmp/setup-block.json`. It always backs up the input before app startup and mutations, and writes only aggregate timings, work counts and hashes. To compare frozen releases, point `PYTHONPATH` at each checkout’s `src` and run the same harness in alternating blocks. The release must already include the input snapshot’s schema head.

Local aggregate artifacts: `/tmp/swimresults-56-before-{1,2}.json` and `/tmp/swimresults-56-after-{1,2}.json`. They are temporary diagnostics, not required runtime files.

## Verification

- Existing infrastructure/API/transfer/cleanup baseline and implementation checks: 54 passed on each source condition.
- Four Chromium workflows passed (17.68 seconds): Individual Times filters/entries/navigation; cached views, accessibility and mobile reset; stale Group Times request cancellation; scoped family preview direct/dynamic navigation with CSP capture.
- Full backend run: `uv run pytest tests/ -q -k 'not real_hy3 and not browser_workflows'` — 491 passed, 79 deselected, 157 subtests passed (229.71 seconds). It includes the 14 initial connection-access checks plus account/family scope matrices, link expiry/revocation, transfer grants, commands, schema and tenant isolation.
- Two additional focused guards passed (1.42 seconds): live account credential revision rejects the next query; a mistaken query write fails with exactly one read-only request connection, no writable retry, and intact roster rows.
- New real-SQLite checks compare every alias in both modes and both clubs (including exact granted times/source redaction), overlapping club-local IDs, zero read-mode triggers/builders, blocked view/main/TEMP writes, missing/duplicate/outdated ledgers, retired clubs, no release-file rescans, connection reuse/closure, writable command persistence and failed setup/teardown recovery.
- `git diff --check`, Python compilation and a one-sample benchmark harness smoke check passed. The harness also verifies committed mutation notes using a separate read after measurements.

## Warm-browser verification

After backend tests finished, four sequential blocks (before-1, after-1, before-2, after-2) measured ten reloads and ten loaded-roster selections each: twenty visits of each kind per condition. Each block reused an already-running Flask/Waitress server and Chromium browser/context after warmup. HTTP cache was cleared before each measured visit and disabled; service workers were blocked. Desktop viewport 1440 × 1000, 50 ms simulated network latency, no CPU/bandwidth throttle, eight server threads. OS/SQLite caches and host scheduling remain uncontrolled. Chromium 145.0.7632.0.

The frozen **local** dataset has 284 authorized roster swimmers and 82 selected the benchmark athlete results (`30:short`, swimmer `72`), not the production 254/88 workload. Each block checks complete API projections against the same private baseline, ordered roster IDs, exact result values and rendered markup/appearance. Reloads issue exactly two athlete reads; selections issue one. Every response is private/no-store, and all visits have zero page/CSP/request errors.

Readiness waits for complete selected results and two animation frames; full-roster DOM readiness is separate and does not establish off-screen paint. Milliseconds, median (minimum–maximum):

| Readiness | Before | After |
| --- | ---: | ---: |
| Reload, full results | 495.7 (459.8–577.5) | 480.4 (439.5–644.0) |
| Reload, full roster DOM | 591.6 (557.7–682.9) | 572.7 (537.4–743.7) |
| Selection, full results | 159.3 (143.7–249.0) | 150.2 (142.1–178.0) |

Before browser source fingerprint (`src`, `static`, `templates`): `4beca06c8b062b7e4f27e6e4e706aead53f1a59d1b8f7cb074dc8f04f3cd430d`.
After browser source fingerprint (`src`, `static`, `templates`): `3e3e0f423a3247df2b41fb1e8959ad927d356f62b70c7ddd27cff4d1789512b3`.

All four blocks retain API projection `9f6ed3c058b8d4491462af303197f28d65384ddc18c392e7ef32dbe51f7d9d6c` and rendered markup `06d3bba3d98c5d1f991ba8a06956c8d4c55f79ca9acd7b3aaacc3f3078c27ec6`.

These samples support unchanged complete local rendering and a modest local readiness improvement. Their variation and dataset boundary prevent a production target claim; #6/#7 remain independent. The scoped API/DOM correctness checks, direct/dynamic navigation workflows and structural setup assertions carry the regression proof.

Local aggregate reports: `/tmp/swimresults-56-browser-{before,after}-{1,2}.json`. Reproduce with the existing `scripts/benchmark_individual_times.py --warm --scenario target --runs 10`, the same private snapshot, `--roster 30:short --athlete 72`, and complete `--save-expected`/`--expected` comparison. Alternate frozen source checkouts.
