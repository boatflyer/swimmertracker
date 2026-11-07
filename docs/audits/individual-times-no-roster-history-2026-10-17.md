# Individual Times without roster history summaries — October 17, 2026

Skipping the roster's history-summary lookup reduced isolated roster-handler median time from 65.6 to 21.7 ms and selected-swimmer complete-result readiness on reload from 492.7 to 454.2 ms (38.5 ms, 7.8%). The reload gain held in both reversed-order blocks. Clicking the selected swimmer after loading the roster remained approximately 160 ms. This is the corrected experiment for the results/events/meets numbers beneath each swimmer's name in [#55](https://github.com/boatflyer/fmc-swim-tracker/issues/55).

The [earlier numeric-only experiment](individual-times-card-counts-2026-10-17.md) retained the same roster history reads for latest meet, courses and result presence, so its small 4.2 ms difference did not answer the cost of dropping that lookup. It remains evidence about label rendering/numeric aggregation only. The current query calculates roster summaries in one bulk query; it is not a separate full-database scan/request for every card.

## Corrected control and proof

The default `scripts/benchmark_individual_times_counts.py` comparison is now `with_counts` versus `without_history_summary`. Temporary source copies contain the experimental changes; the working application and its API remain unchanged.

The history-free roster query retains the original identity/profile, selected-roster membership, age, gender and search predicates, including historical eligibility. It removes selected-results/participation aggregation and all history-derived roster fields: results/events/meets totals, latest meet, courses and ready/empty status. These fields are unused by the remaining card UI. Error exclusion still uses the same `last_error` condition. The experiment omits unavailable summary fields rather than inventing zero counts or an empty/ready status. The selected swimmer's detail query, complete API response, standards and all result markup remain unchanged.

This intentionally changes the *experimental list* contract. It does not establish permission to remove fields from the public API or omit status/history where other consumers require them. A production implementation would need an explicit lean projection scoped to this UI, with independent full-summary contracts preserved and appropriate access/navigation/empty-state coverage. Equal-name ordering ties and broader scopes also need their own contract review; the measured roster's complete order matched exactly.

An untimed validation installs a SQLite authorizer after request connection/scoped-view setup. It denies reads of `results`, `result_facts`, `result_sources`, `result_grants` and `swimmer_meets`; the experimental list request must still succeed. Allowed reads were identity/profile, club, roster/membership and SQLite schema metadata only. No authorizer runs during timing samples. This proves the roster query does not read result/participation rows; it does not remove required schema/view setup or the selected detail's own history read. A real SQLite regression also verifies that the original query is rejected under the same history-read prohibition while the experimental service returns the same visible swimmers, including a swimmer with no results and excluding an errored swimmer.

Cross-variant comparisons preserve complete detail API data, result markup/appearance, all roster identity/age metadata, membership and order. They allow only the documented roster summary fields to be omitted. Numeric-only controls retain their earlier stricter comparison. Each visit verifies all cards/results, count-element presence/absence, two API reads on reload/one on selection, private/no-store responses, and no CSP/page errors.

## Protocol

Private production-shaped SQLite backup, 254 roster swimmers/88 selected results, roster `30:short`, schema ledger 40 with the pending #7 cache/index changes. No live database changes. Unchanged application source fingerprint `4beca06c8b062b7e4f27e6e4e706aead53f1a59d1b8f7cb074dc8f04f3cd430d`. Benchmark fingerprint `8bafe781a6f1796721c384b6e9fc3aad9272ef035872914dea037591e408b404`. Builds: current `d84dfddf7edfe3288dc0`, experimental `e58b0b9f932985d4ad2b`.

Chromium 145.0.7632.0, desktop 1440×1000, CPU rate 1, 50 ms simulated latency, eight Waitress threads. Each batch reused a warmed browser/server, with processes restarted between batches. HTTP cache was cleared/disabled and service workers blocked. Standards were warmed; OS/SQLite caches and scheduling were uncontrolled. Two blocks reversed variant order, each with ten reloads and ten selections per variant, after warmup. Tests ran before the measured batches. A preceding one-visit smoke run is excluded.

The primary metric is navigation/click to complete selected-result DOM plus two browser frames. Full-roster DOM is separate and does not claim off-screen paint. Handler measurements include Flask routing, scoped connection, service and serialization, excluding HTTP/Waitress queueing. This is a local warm snapshot comparison, not deployed production or a fresh-process measurement.

## Results

Twenty samples per cell; median (minimum–maximum), milliseconds.

| Metric | Current roster with counts | Roster without history summary |
| --- | ---: | ---: |
| Reload to complete selected results | 492.7 (463.0–601.0) | 454.2 (428.6–480.9) |
| Click to complete selected results | 159.6 (143.3–209.3) | 160.2 (154.2–196.9) |
| Reload to full-roster DOM | 568.4 (532.7–676.7) | 487.6 (466.6–521.7) |
| Isolated roster handler | 65.6 (64.5–73.4) | 21.7 (20.7–38.4) |
| Isolated detail handler | 44.0 (42.9–49.4) | 43.7 (42.4–51.7) |
| Concurrent roster handler | 105.4 (99.5–134.4) | 44.8 (41.5–59.6) |
| Concurrent detail handler | 81.8 (76.4–126.8) | 71.7 (67.4–85.3) |

Per-block reload medians were 493.2→455.4 ms and 487.7→453.2 ms. Roster thread-CPU medians were 65.3/66.1 ms current versus 21.7/21.6 ms experimental. The approximately 44 ms isolated roster saving is larger than the numeric-only control and reflects eliminating history-summary work, unused metadata serialization and count DOM. It is not a timing of scans alone. Concurrent endpoint improvement is consistent with less overlapping work; no specific scheduler/GIL/queue cause was isolated.

Page readiness improves less than total handler costs added together because initial roster/detail fetches overlap and browser/network/rendering work remains. On a loaded roster, clicking a swimmer only fetches that swimmer's detail, so skipping initial roster summaries should not remove that subsequent detail work. The unchanged approximately 160 ms selection metric and approximately 44 ms isolated detail handler are consistent with that path.

Complete detail hash `8c4f027fd532ff8ddc3ea4ce4eda50fa937c1a7698756f6eeadfc2018f7e1561` and comparison hash for detail plus retained card data `7f875e5b27f378b401f8ebd49b122345822be63a7eb56702c85746452d8e47aa` matched across all four batches. All 80 measured browser visits retained every swimmer/result and passed request, cache and CSP/page-error checks. Three focused tests passed, including history-read denial, unchanged visible roster/error filtering, zero/DQ-only numeric-control status and source-drift rejection.

The experiment supports pursuing a lean roster projection if the product no longer needs these card totals. It does not make that visible/API change permanent. #6/#7 stay open; the experimental source differs from the current app, and their existing same-source variability and deployment gate remain applicable.

## Reproduction

```bash
uv run python scripts/benchmark_individual_times_counts.py \
  --database /private/compatible-snapshot.sqlite --club fmc --roster 30:short \
  --athlete 72 --account-id COACH_ACCOUNT_ID --runs 10 --blocks 2 \
  --scenario target --output /tmp/individual-times-no-roster-history.json
```

Use `--variants with_counts hidden_counts without_totals` for the original numeric-only controls. Local corrected raw report: `/tmp/swimresults-card-counts-no-history-target.json`; it includes raw timings/settings, verification hashes and the authorizer's allowed-table list, without private API documents. Temporary source/database copies are deleted on exit.

## Remaining 22 ms and seasonal age requirement

A follow-up diagnostic timed thirty warm experimental list requests using lightweight function wrappers, outside the browser acceptance batches. Complete request median/range was 21.4 / 20.8–26.4 ms. These are diagnostic timings with instrumentation, not replacement browser acceptance samples. Local artifact: `/tmp/swimresults-lean-roster-breakdown.json`.

| Component | Median | Nesting |
| --- | ---: | --- |
| Connection and scoped setup | 10.0 ms | Includes namespace installation |
| Namespace installation | 8.5 ms | Part of connection total; do not add again |
| Roster service | 6.8 ms | Includes repository and age metadata below |
| Repository queries and row copying | 2.6 ms | Part of service total |
| Age-group metadata | 3.1 ms | Part of service total, across 254 swimmers |
| Public-field masking | 0.5 ms | Response normalization |
| JSON encoding | 0.5 ms | Response encoding |

Thus 22 ms is not the time to read a roster from SQLite: the lean repository path itself was approximately 2.6 ms. Connection-local namespace installation is the largest measured remaining component. Do not infer that bypassing tenant/auth setup is safe from this timing; selective setup would need isolation and read/write contract coverage.

The user clarified that **roster age groups must remain fixed for their course season**. Seasonal membership already stores `eligibility_age`. Current list/detail code applies that saved age for historical rosters, but for the current roster it can use the shared swimmer age and birth-date/championship-context calculations instead. The list also runs `group_metadata` for every swimmer on every request. Repeated calculation and mid-season eligibility changes are separate concerns: calculating an unchanged value again does not itself prove drift, but the current/historical split needs correction against the fixed-season requirement.

A lean seasonal roster should read its saved eligibility age/group consistently for current and historical course seasons. A label lookup from the saved age is sufficient; it does not require birthday/calendar recalculation on each list load. Creation, deliberate eligibility correction and missing legacy values need an explicit write/backfill policy, retaining the same value throughout the saved course season. Audit age filters, family authorization and other consumers before changing their meaning. Historical swim age and standards/championship evaluation remain separate domain values. No production eligibility semantics were changed by this diagnostic.
