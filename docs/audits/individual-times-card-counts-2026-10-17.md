# Individual Times swimmer-card count experiment — October 17, 2026

Follow-up: the [corrected no-history-summary experiment](individual-times-no-roster-history-2026-10-17.md) removes the lookup itself and measures a 38.5 ms reload improvement. The numeric-only controls below did not remove history reads and cannot answer that question.

Hiding the results/events/meets numbers or skipping only their numeric aggregation did not demonstrate a consistent improvement in selected-swimmer detail readiness. The combined reload difference was 4.2 ms (0.9%), reversed between the two batches, and had overlapping ranges. This does not measure removing all roster result lookups: the experiment retains result presence, latest meet and course metadata. The latter still require scoped result/participation work.

This answers the clarified card-count question in [#55](https://github.com/boatflyer/fmc-swim-tracker/issues/55), separately from the existing [#6](https://github.com/boatflyer/fmc-swim-tracker/issues/6)/[#7](https://github.com/boatflyer/fmc-swim-tracker/issues/7) delivery gate. The working application continues to show its counts. No production behavior or database was changed.

## Metric and controls

The primary metric is **selected swimmer complete-result readiness, milliseconds**: navigation or target-card click to all result rows being present, followed by two browser frames. Reload includes initial page/roster startup; selection starts on the loaded roster. Full-roster DOM completion is separate and does not assert off-screen painting.

`scripts/benchmark_individual_times_counts.py` creates a private SQLite backup and temporary source copies, then launches the existing warm benchmark in isolated worker processes. The three variants are:

- `with_counts`: the unchanged current application.
- `hidden_counts`: remove all three count elements from card DOM; retain identical SQL/API data.
- `without_totals`: remove those elements, replace the roster result total with boolean result presence for the same ready/empty status, and replace numeric event/meet totals with zero. The values are experimental placeholders, never displayed. Keep latest-meet/course aggregates, scoped membership, ordering and the entire detail endpoint unchanged.

Only roster numeric count fields may differ in the cross-variant API comparison; all other list metadata and complete detail data must match. Every visit validates complete API data within its variant, result collection and result markup/appearance, ordered complete roster DOM, count-element presence/absence, two/one API reads on reload/selection, private/no-store policy and absence of CSP/page errors. Source substitutions fail if the expected code contract has changed. The private input is opened read-only for backup and is not migrated by this tool; supply an already-compatible snapshot.

Two blocks of ten measured reloads and ten selections per variant ran in forward/reverse order, after warmup in each batch. Each batch reused its browser/server; processes restarted between batches. Chromium 145.0.7632.0, desktop 1440×1000, 50 ms simulated latency, CPU rate 1, eight Waitress threads. HTTP cache was cleared/disabled between visits and service workers blocked. Standards cache was warmed; OS/SQLite caches and host scheduling were uncontrolled. No tests ran concurrently with the measured batches. An earlier one-visit smoke run established correctness only and is excluded from these results.

Dataset: private production-shaped snapshot with 254 roster swimmers and 88 selected-swimmer results, roster `30:short`, schema ledger 40, including the pending #7 cache/index changes. This is local snapshot evidence, not deployed production or a fresh-process result. Source fingerprint `4beca06c8b062b7e4f27e6e4e706aead53f1a59d1b8f7cb074dc8f04f3cd430d`; benchmark fingerprint `b56322e2853060ac3618481d91cd082e5be73ebe20f81aed6a47bb01012f1bad`. Builds were `d84dfddf7edfe3288dc0` (current), `dbf5534d2187a2d4968a` (hidden), and `7a31a0c260dc95dc1b50` (without totals).

## Results

Each entry is median (minimum–maximum), in milliseconds, with twenty samples per cell.

| Variant | Reload to complete results | Selection to complete results | Reload to full-roster DOM |
| --- | ---: | ---: | ---: |
| With counts | 488.8 (460.1–585.9) | 161.2 (144.9–223.2) | 565.5 (530.4–663.0) |
| Hidden counts, same query | 494.8 (461.2–701.8) | 169.4 (157.7–233.2) | 572.9 (536.7–791.6) |
| Without numeric totals | 484.6 (457.5–541.5) | 165.1 (145.8–223.5) | 563.1 (536.6–621.3) |

The per-block reload medians show the direction change:

| Variant | Block 1 | Block 2 |
| --- | ---: | ---: |
| With counts | 494.1 | 488.1 |
| Hidden counts | 490.8 | 511.5 |
| Without numeric totals | 480.6 | 494.0 |

Flask test-client handler measurements include request/scoped-connection setup, service work and serialization, excluding HTTP/Waitress queueing. Each cell below has twenty samples.

| Variant | Isolated roster | Isolated detail | Concurrent roster | Concurrent detail |
| --- | ---: | ---: | ---: | ---: |
| With counts | 64.9 (63.7–82.6) | 44.0 (42.9–47.9) | 107.0 (91.5–132.9) | 84.0 (59.1–122.9) |
| Hidden counts | 66.3 (64.1–76.7) | 43.9 (42.4–51.2) | 105.6 (101.5–165.3) | 85.2 (78.6–139.6) |
| Without numeric totals | 64.8 (63.2–69.1) | 44.7 (43.2–53.5) | 105.1 (101.1–139.7) | 84.5 (71.2–122.6) |

Roster thread-CPU medians by block were 64.4/64.7 ms with counts, 65.3/65.5 ms hidden, and 64.4/64.3 ms without numeric totals. Skipping numeric totals alone did not eliminate the roster handler's remaining work. This experiment supplies no performance justification for removing the visible numbers. A larger change to drop currently unused list metadata or redesign roster status reads would need a separate query/API experiment; these results do not answer that counterfactual.

All variants retained the complete 254-swimmer roster and 88 results. Complete detail hash `8c4f027fd532ff8ddc3ea4ce4eda50fa937c1a7698756f6eeadfc2018f7e1561` and comparison hash excluding only the three roster count fields `43adb985d8653e31eaf1106e6b5bf3da4a7d110fe77e7a2bec6c219379ab7d68` matched across all six batches. Result markup matched across variants. Request counts, no-store and CSP/page-error checks passed throughout all 120 measured browser visits. Two focused real-SQLite/contract tests passed, including zero-result and DQ-only status preservation and rejection of source drift. Compilation and whitespace checks passed.

The current-app medians happen to be below 500 ms in this run; previous same-source #6/#7 evidence included a 501 ms combined median and a 512 ms repeated batch. Do not use this card-count experiment to erase that variability or close those issues.

## Reproduction and artifact

```bash
uv run python scripts/benchmark_individual_times_counts.py \
  --database /private/compatible-snapshot.sqlite --club fmc --roster 30:short \
  --athlete 72 --account-id COACH_ACCOUNT_ID --runs 10 --blocks 2 \
  --scenario target --variants with_counts hidden_counts without_totals \
  --output /tmp/individual-times-counts.json
```

Machine-local report: `/tmp/swimresults-card-counts-target.json`, containing raw timings, CPU summaries, variant builds, verification hashes and browser settings. It contains no private API documents. Temporary source/database copies are removed when the process exits. The test is reusable with other authorized swimmers/rosters; default selection requires a swimmer with results and another swimmer on the roster, as in the underlying warm benchmark.
