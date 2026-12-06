# Efficiency code review · December 1, 2026

**Verdict.** The recent work measurably reduces server memory, repeated SQL work and mobile rendering time. I would keep the scoped swimmer queries, bounded relay search and deferred mobile layout. Mobile readiness measurement and cross-club cache contention remain open findings.

**Scope.** I reviewed the uncommitted performance changes on `main` relative to `80a44e8`, using the November 25–December 1 entries in the timing summary to identify the work. Measurements below come from those experiments. I independently ran functional tests and a classifier probe. I did not run a new production benchmark. [Timing summary](../test_timing_summary.md)

## Spec and behavior

1. **P2 · The next-cut label can disagree with the award at that cut.** With Alpha and Beta both at 30.00 seconds, I called the classifier with a 31.00 swim and got Beta as the next target. At 30.00 it awarded Alpha. The candidates are ordered by time then label. Reversing that order to find the closest faster time reverses the label tie-break too. Use the award tie-break for the chosen cutoff and cover the tied case. [Next-cut selection](../../src/swimresults/results/standards/service.py#L401) · [Candidate order](../../src/swimresults/results/standards/service.py#L552)

   **Fixed December 5, 2026.** The lookup keeps the first candidate at the nearest strictly faster cutoff, matching the award’s tie order. [Regression test](../../tests/test_standards_service.py#L62)

2. **P2 · The mobile benchmark can report readiness while results are hidden.** Its completion check counts rows and waits two animation frames. It checks neither the visibility of the results pane nor whether a result intersects the viewport. Mobile now deliberately defers off-screen card layout. A mobile regression that leaves the roster covering the results could still satisfy the check. Record the first visible result and complete result DOM separately. The latter remains a good check that all authorized results arrived. [Benchmark](../../scripts/benchmark_individual_times.py#L335) · [Mobile card CSS](../../static/app.css#L697)

### Group Times grading clarification · December 4, 2026

The product owner confirmed the selected-sheet comparison. Group Times and Excel use the cuts and saved competition age for the selected course-season roster, including for Previous Bests. The 1:04.00 fixture earns AAA under its original swim context in Individual Times and BB on the Girls 11 sheet. Group Times cells report `standards_basis.kind = current_comparison`. The historical grade and its published-edition and club-version evidence are available in athlete detail. The feature documentation now reflects both views. This replaces the review’s original P1 finding. [Cell payload](../../src/swimresults/results/standards/service.py#L336) · [Grading example and regression test](../historical-standards.md#L13)

## Standards and maintainability

3. **P2 · Independent clubs queue behind one standards-cache build lock.** The same-club improvement is substantial. However, two clubs missing their snapshots acquire the same process-wide lock while each holds a SQLite read transaction. A standards edit advances the database-wide epoch, so even clubs with unchanged settings can hit this path together. Current tests cover concurrent misses for one club and a warm hit during another club’s build. Add a two-club cold test and coordinate builds per database and club, preserving the guard against an older reader publishing over a newer revision. The serialization follows directly from the lock scope. Its production latency cost is unmeasured. [Cache miss path](../../src/swimresults/results/standards/cache.py#L192) · [Epoch trigger](../../migrations/results/1.16.0+040_individual_times_cache.sql#L10) · [Concurrency coverage](../../tests/test_club_standards.py#L1511)

**Is it spaghetti code?** No, overall. The SQL change puts the swimmer restriction at the join, and a regression test adds 500 unrelated participations and checks both result equality and bounded SQLite work. The relay solver expresses its limit directly and scores each candidate once. The main maintenance hotspot is Individual Times rendering. Alpine state, native DOM nodes and cached HTML must agree when a result changes or the viewport switches. For example, the badge cache lists the appearance fields independently of the shared style function. A future appearance field would need coordinated edits in both places. I would keep the rendering optimization and test that invalidation path when appearance changes. [SQL regression](../../tests/test_swimmer_service.py#L111) · [Relay solver](../../src/swimresults/results/relays/service.py#L246) · [Result renderer](../../static/results.js#L537) · [Shared style function](../../static/lib.js#L518)

## Effectiveness

| Retained change | Recorded before → after | What the measurement supports |
| --- | --- | --- |
| Share cold standards compilation and evict superseded snapshots | Eight concurrent detail requests took 4.97 → 0.72 s. RSS after 12 edits was 257.4 → 121.6 MiB. | A substantial improvement for the measured single-club burst and edit workload. |
| Scope swimmer detail SQL | Isolated handler median 54.5 → 41.0 ms. Desktop full-result readiness median 442.2 → 426.4 ms, with overlapping ranges. | Less server work. The end-to-end gain is smaller and more variable. |
| Defer off-screen mobile card layout | Direct-load median 1,663 → 1,443 ms. Swimmer-switch median 495 → 297 ms. | Faster measured DOM-plus-frame readiness on throttled mobile. See finding 2 for paint coverage. |
| Short-circuit eligibility for null flags | Full-roster handler CPU 61.59 → 52.97 ms. Desktop readiness in the bundled control experiment 359.5 → 360.1 ms. | A server CPU saving. The experiment showed essentially flat desktop readiness. |

The recent browser comparisons used a local 284-swimmer roster with 82 results. The earlier 254-swimmer, 88-result production-snapshot workload recorded a combined 501 ms median at 50 ms simulated latency. The recent runs do not establish the deployed sub-500-ms goal. The four-script bundle and URL-specific preloads were prototypes and contribute no speedup to the reviewed application. [Benchmark conditions and results](../test_timing_summary.md#L143)

## Independent verification

- **231 backend tests passed** across standards, historical grading, swimmer detail, API contracts, championship ages, sheets, exports, relays and selected web routes.
- **Five Chromium cases passed**, covering direct and dynamic historical displays, mobile keyboard access to off-screen swims, cancellation during roster batching, and multi-age sheet editing/export.
- **Two previous-contract tests failed** when run verbatim from `80a44e8` against the working implementation. `test_same_season_group_grades_individual_analysis_group_and_workbook` received a current-comparison basis in place of a historical one. `test_group_csv_and_workbook_use_historical_grade_without_mutating_facts` could no longer read the national edition from the sheet cell. These failures reflect the intended sheet contract change. The 236 passing tests above use the current tree.
- The direct equal-cut probe reproduced finding 1. Verification was focused. The full suite and cross-club load benchmark were outside this run.
