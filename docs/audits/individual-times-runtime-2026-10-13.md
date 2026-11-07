# Individual Times rendering and SQLite runtime — October 13, 2026

This release removes repeated roster HTML parsing, quadratic insight-list copying and complete result-document serialization. It preserves live presentation edits, exact authorized data, scoped database aliases and the existing browser workflows. The local uncached 500 ms goal remains unmet; these measurements do not establish a whole-page speed gain.

## Implementation

`static/results.js` parses one cached roster template, clones it for new cards and retains direct child references. Existing keyed nodes, focus and cancellable frame batches remain intact. Insight aggregation appends to event lists, builds one insight object per result and assigns it once. Presentation caches use compact result identity plus comparisons of the fields actually rendered, nested achievement appearance and insight values. This preserves in-place text/style updates and independently cached desktop/mobile markup without serializing complete result documents.

`configure_sqlite_runtime()` sets `temp_store=MEMORY` on each new connection and uses `synchronous=NORMAL` only when the returned journal mode is WAL. Non-WAL connections retain their synchronization level. This keeps temporary storage in memory; it does not imply that every temporary view definition previously required a disk write. WAL/NORMAL retains database consistency but recent commits can be lost after an operating-system crash or power loss. Scoped aliases are still installed after runtime configuration.

The release includes linked-meet display, darker analysis standards and live-link parent sessions. Migration 39 is committed with `shared/meet_context.py` and its regression tests. The local database was backed up, migrated offline with `uv run swimresults-migrate`, checked for integrity/FK errors and unchanged counts across 45 existing tables, and migrated again with zero changes before the development server restarted. Production deployment uses the strict backed-up offline migration workflow.

## Desktop measurement

Three serial visits per scenario used `scripts/benchmark_individual_times.py` against an isolated SQLite backup with only desktop scenarios selected. Every visit started fresh application and Chromium processes, disabled HTTP caching, blocked service workers, supplied authentication outside timing and used a 1440 × 1000 viewport with no CPU/bandwidth throttling. Test suites had finished; unrelated shared-host scheduling and operating-system filesystem caches remained uncontrolled. Source fingerprints were unchanged throughout. Chromium: 145.0.7632.0. Schema: 1.15.1, ledger 39. Application build: `55633d2ecdfff73ad4da`.

Selected-result readiness means all 82 result rows attached with loading finished, followed by two animation frames. Full-roster paint is tracked separately after all 284 swimmers enter the DOM.

| Scenario | Full-result median | Full-result range | Full-roster paint median |
| --- | ---: | ---: | ---: |
| Desktop, unthrottled | 845 ms | 818–1,262 ms | 852 ms |
| Desktop, 50 ms latency | 889 ms | 873–2,483 ms | 873 ms |

Every visit verified the exact result projection and all authorized roster IDs, made exactly one roster and one detail request, preserved private/no-store responses and reported zero page/CSP/request errors. The small sample and wide ranges cannot establish a speed improvement. These are local cold-load measurements, separate from the user's reported approximately 400 ms production desktop average; production speed was not re-measured and mobile was deferred. Raw non-private measurements: `/tmp/swimresults-rendering-ledger39-desktop.json`.

## Verification

All 68 existing Chromium workflows passed with the real response CSP. The broader backend run passed 452 tests and 157 subtests; nine fixture failures were corrected and verified in focused runs, preserving original behavior/assertions. Settings migration tests now derive the exact pending migration count from ledger 37, and relay fixtures use the current scoped SQLite schema while retaining their original times and the full 5,000-row history (5,008 total results). Across these runs, all 461 selected backend tests were verified. Focused database/linked-meet checks passed 23 tests. Rendering regressions cover retained nodes, cancellation, insights, malicious text escaping, in-place nested appearance edits, responsive layouts and zero extra reads. The three assistant guides remain identical.
