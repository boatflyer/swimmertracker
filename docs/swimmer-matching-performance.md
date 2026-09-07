# Swimmer matching performance

## Plan

Completed: baseline, implementation, regression coverage, and before/after measurement.

1. Measure the current preview on an isolated real SQLite database with 500 synthetic roster swimmers and 300 incoming swimmers. Cover saved decisions, USA IDs, exact names, fuzzy-only names, and a mixture. Warm up once and record five runs with `process_time_ns` (CPU) and `perf_counter_ns` (elapsed), excluding database setup and file parsing.
2. Build normalized-name and identity lookup tables once per preview. Resolve saved decisions and USA IDs before name matching; use an exact-name index before fuzzy matching. Preserve existing identity precedence, archive exclusions, gender/DOB name filters, and explicit unaffiliated review. Keep fuzzy suggestions for unresolved cases. Resolved rows no longer need unrelated fuzzy alternatives.
3. Add SQLite regression coverage for saved matches/ignores, IDs, preferred names, duplicate names, conflicting name candidates, archived swimmers, and fuzzy suggestions. Verify that reliable matches avoid fuzzy comparisons.
4. Rerun the identical benchmark and the broader import tests. Report median CPU milliseconds, elapsed milliseconds, and limitations. Keep measurements separate from the import worker's elapsed-time stage metrics.

This change targets preview matching shared by HY3 and MDB imports. Parsing, result application, and Excel generation are outside this benchmark.

## Measured results

Measured September 6, 2026, on Linux aarch64 with Python 3.12.3, using the same deterministic workload before and after the change. Values are medians of five runs after one warmup per case. Database setup, Python startup, file decoding, artifact serialization, result application, and Excel export are excluded; roster/alias queries and complete preview construction are included. Each run processes 300 incoming swimmers against 500 roster swimmers. The mixed case contains 75 of each matching type.

| Case | Before CPU ms | After CPU ms | CPU reduction | Before elapsed ms | After elapsed ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Saved match | 653.773 | 12.166 | 98.1% | 653.995 | 13.251 |
| USA ID | 646.817 | 8.585 | 98.7% | 648.183 | 8.847 |
| Exact name | 653.669 | 11.913 | 98.2% | 656.643 | 12.280 |
| Fuzzy only | 678.087 | 674.457 | 0.5% | 700.522 | 694.812 |
| Mixed | 660.084 | 176.860 | 73.2% | 661.458 | 176.921 |

Reliable-match cases use about 98% less CPU in this workload. The mixed case uses 73% less. Fuzzy-only work is essentially unchanged; its 0.5% difference is too small to claim an improvement. CPU milliseconds measure processor work, not a utilization percentage.

Synthetic names are deterministic random strings with a two-character alteration for fuzzy-only inputs; half the roster is each gender and birth dates are unknown. Real name distributions, roster size, known DOBs, SQLite storage, and the proportion of unresolved swimmers affect the result. These figures are not an end-to-end production import benchmark. Existing persisted reviews retain their saved candidates; newly built previews use the faster lookup order.

Raw runs: [before](benchmarks/swimmer-matching-before.json), [after](benchmarks/swimmer-matching-after.json).

Reproduce the current implementation from the repository root:

```bash
uv run python -m scripts.benchmark_swimmer_matching --output /tmp/swimmer-matching.json
```

The baseline was measured before editing the matching implementation in the existing worktree. The script creates and closes its own in-memory SQLite database using the repository's test schema setup; it does not read or mutate the application database. It checks review counts and automatic-match counts on every run.

## Validation

- All 21 matching regression cases passed across the focused run and the archive-case rerun. The archive fixture was corrected to commit setup before invoking the service's transaction.
- Both Chromium import-review workflows passed, including direct loading, dynamic review navigation, persisted result/history assertions, and captured CSP/page errors.
- The broader non-browser suite initially reported 322 passes, one skip, two archive-fixture failures (subsequently fixed and passed), and two existing lifecycle failures. Those two lifecycle failures reproduce with the original preview matching function restored in memory: `test_deleted_saved_review_does_not_claim_results_are_still_saved` and `test_confirmation_rejects_a_meet_deleted_while_review_was_open`. They concern deleted-meet review messaging and confirmation validation, respectively.
- `git diff --check` passed.
