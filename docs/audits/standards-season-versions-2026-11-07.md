# Standards season versions — November 7, 2026

The original 52.10-second fixture exposed a policy mismatch: current club cuts could change, while historical badges always used archived published cuts. Explicit corrections now apply to inclusive September–August result seasons. Every producer uses recorded swim age/date/course for historical classification; current competition comparisons remain separate. Swim facts and the published archive stay unchanged.

## Storage and migration proof

Migration `1.18.0+042` adds nullable season bounds, an indexed club/series lookup, overlap guards and an append-only revision ledger. Existing cuts and preferences retain their exact values. New versions close earlier ranges atomically; updates, application changes and deletion retain full snapshots with actor and timestamp. Conflicting existing applied copies cause migration preflight to fail for review.

A private backup of the working ledger-41 database upgraded to ledger 42 while retaining every original value in 59,629 rows across 47 existing tables, excluding the advancing schema ledger. Two baseline revisions were added. An injected SQL failure rolled back both schema and data; successful migration passed foreign-key/integrity checks and a second run applied zero migrations. The working database was not migrated. Deployment requires stopped writers and the normal strict audit; restore source and the full database backup together for rollback.

## Read path and browser tests

Compiled club snapshots retain at most eight complete season views, 32 correction indexes and 1,024 historical context/event lookups. The existing transactional standards epoch invalidates them across workers. Historical classification indexes corrections by season and event without compiling a whole reference catalog for every swim. Result reads do not load revision history or issue per-swim SQL. A Group Times selection carries its prepared standards snapshot, preserving SQL-free projections and empty selections. No SQLite connection is stored in that snapshot.

Chromium launches once per pytest session. Every test creates and closes isolated browser contexts; storage, cookies, pages and viewport settings do not carry between tests. Held cancellation-test requests are explicitly released before route/context cleanup. A stale import-review test pins its original client revision so background panel refresh cannot erase the condition being tested. No application exception was added for tests.

A small two-workflow harness sample measured 9.21 seconds before and 8.40 seconds after browser reuse. This is not a full-suite speedup claim. Desktop/mobile editing, direct/dynamic navigation, range persistence, new versions, overlap errors, corrected qualification appearance and actual CSP/page errors are covered by Playwright. Screenshots use synthetic fixture data.

## Server measurements

Baseline source is `3634a31`; after is the uncommitted implementation. Two alternating ten-request blocks per source used separate processes and matched private ledger-41/42 backups. Each endpoint warmed before timed samples; no tests ran concurrently. Measurements include Flask authentication, tenant connection setup, SQL, classification and JSON serialization, without HTTP caching or browser/network delay. Source fingerprints stayed unchanged throughout.

The local snapshot contains 284 authorized roster rows and 82 detail results, preserving the exact recorded-result projection hash in all blocks. This is the older local dataset, separate from the deployed 254/88 measurement.

| Endpoint | Before median [range], ms | After median [range], ms |
| --- | ---: | ---: |
| roster | 64.91 [63.75–66.61] | 64.30 [63.26–67.16] |
| detail | 43.86 [42.58–72.93] | 47.13 [45.74–88.70] |
| group | 82.94 [80.12–141.88] | 91.42 [87.73–169.66] |

Warm detail requests add approximately 3 ms and Group Times approximately 9 ms in this sample; roster timing is unchanged within sample variation. This is a feature-cost measurement, not a speedup claim. First detail requests with an uncompiled catalog cost 193–198 ms before and 263 ms after; first selected-season Group Times costs 93–96 ms before and 188–198 ms after. Compilation adds work on a cache miss, then reuses the bounded season/event lookups. New result-season reference selection also uses the archived edition instead of borrowing current cuts.

OS/SQLite caches and unrelated host scheduling are uncontrolled. Handler timing does not measure full-result paint or satisfy the uncached warm-browser 500 ms gate. No production deployment or new production readiness measurement was performed.

Source fingerprints:
- After: `d2e1875d4792266445d24cd5b06bb1b8d2988937b0c85392c3226afdfcdfed50`
- Before: `ea12b7948585975e43c29a63b84252d19319e00635e9029f310c332bf7abdc87`

## Final verification

The complete collection contains 713 test cases: 710 passed, one skipped, and two test-harness callback registration failures. After replacing those callbacks with normal functions, the failed-case rerun passed both; all 712 non-skipped cases therefore have passing outcomes across the complete run and focused reruns. All 160 subtests passed. A further stale-review case and held-request cleanup workflows passed on the final harness. No browser warning was reported in the complete run or final failed-case rerun.

Focused checks also passed 152 standards/API/export/direct-service cases and 54 migration/tenant-history cases. The final new deletion regression confirms that disabling, reapplying and deleting a correction switches the 52.10 fixture between AA and the published AAA classification while retaining its revision ledger and exact facts. Desktop/mobile screenshots were inspected under the actual response CSP with zero page errors or security-policy violations. No source was committed, pushed or deployed for this change.
