# Individual Times rendering and analysis — October 12, 2026

The implementation reduces repeated presentation work, prioritizes complete selected results while roster cards are constructed in batches, and removes analysis goal-time controls. The uncached 500 ms target remains unmet.

## Method

`scripts/benchmark_individual_times.py` measures the the benchmark athlete direct link against an isolated SQLite backup. Each visit uses a fresh application process and Chromium process, disabled HTTP caching, blocked service workers and an authenticated session supplied without sign-in timing. Operating-system caches remain available. The helper verifies every authorized result's meet/event/round/time/status projection and every roster ID against a separate Flask query; private projections and authentication cookies are not written to measurement artifacts. The temporary database/projection copies are removed automatically.

Each main condition used ten serial visits without our test suites running, with source fingerprints checked throughout each condition. All conditions retained 284 roster swimmers and 82 results. Desktop is 1440 × 1000; the target adds 50 ms configured latency with no CPU/bandwidth throttling. Simulated mobile is 390 × 844 at 4× CPU, 80 ms latency, 1.6 Mb/s download and 750 Kb/s upload. Chromium is 145.0.7632.0. This shared development host is not a physical phone or production-network measurement; host scheduling can affect ranges and upper percentiles.

Results readiness requires all 82 rows/cards attached, detail loading finished, and two animation frames. Full-roster paint is measured separately after all 284 cards enter the DOM. This distinction prevents a partial roster from being presented as whole-page completion. Measured application build: `050a89601bbe6c18f429`; schema remains 1.15.0, ledger 38. A subsequent navigation-only guard preserves explicitly changed destinations during pending first initialization; it does not run on the measured direct-load path.

## Measurements

| Ten cold visits per scenario | Before: median / range / p95 | Final: median / range / p95 | Final full-roster paint, median |
| --- | --- | --- | --- |
| Desktop, unthrottled | 865 / 802–996 / 996 ms | 789 / 758–874 / 874 ms | 827 ms |
| Target, 50 ms latency | 908 / 826–1,054 / 1,054 ms | 882 / 823–993 / 993 ms | 879 ms |
| Simulated mobile | 2,417 / 2,353–2,643 / 2,643 ms | 2,166 / 2,092–2,268 / 2,268 ms | 2,342 ms |

Median selected-result readiness improved approximately 9% on desktop, 3% in the target scenario and 10% on simulated mobile. The small target improvement should be interpreted cautiously given overlapping ranges and host variability. The 500 ms target remains unmet, as does the proposed 20% mobile improvement.

Median summed long tasks changed from 468 to 447 ms on desktop, 470 to 431 ms in the target scenario and 1,300 to 1,038 ms on simulated mobile. Mobile's median longest task fell from 444 to 327 ms. Unthrottled desktop's median longest task increased from 122 to 165 ms despite earlier overall readiness; synchronous complete-result construction remains a follow-up concern. The batches preserve all 284 cards, but mobile's full roster finishes about 176 ms after selected results. Result readiness and complete roster readiness are separate measures, not interchangeable claims.

Raw timing artifacts are `/tmp/swimresults-rendering-baseline.json` and `/tmp/swimresults-rendering-final.json`; the benchmark helper reproduces the workflow. Each final visit verified 82 exact result projections, all 284 roster IDs, one request per API projection, private/no-store responses and zero page/CSP/request errors. No source changes occurred during either measured condition.

The intermediate presentation-only change measured 806 ms desktop, 889 ms at the 50 ms target latency, and 2,169 ms simulated-mobile medians. It reduced repeated work but retained substantial DOM tasks; a separate Chrome timeline sample attributed approximately 673 ms to function calls and 303 ms to layout on simulated mobile. Timeline categories can overlap and are diagnostic samples, not repeated readiness measurements. These traces justified the subsequent roster batches.

## Changes and invariants

- Roster URLs are built once per scope instead of once per card. Selection updates only the old/new active cards, preserving existing nodes, focus and unchanged links.
- Result rows/cards use keyed native nodes and component-lifetime presentation caches. Changed result documents invalidate escaped/formatted markup and supplied achievement styles; responsive layouts reuse data without another request. The previous per-row Alpine rendering path was removed.
- Initial roster construction yields between frames, with up to 96 cards per desktop batch or 24 per narrow-screen batch. Each batch rechecks the viewport. Every swimmer eventually enters the normal DOM; search/validation use the complete authorized list immediately. Replacement, disconnected roots and destruction stop queued work.
- Fresh Team Results navigation awaits prepared initialization rather than replaying its URL after a user's intervening close action. Superseded navigation cannot reveal an obsolete page. Cached entries still apply requested URL state.
- Analysis expands its chart to include the nearest strictly faster/slower applied cut around every swim, including equal cuts and one-swim histories. Personal-best and hover guidance show “X.XXs away from [label] standard ([time])”; achieved fastest cuts and absent references have explicit paths. Backend classification and supplied appearance remain unchanged.
- Goal text/state/parsing, the input, chart line/legend and obsolete CSS were removed. The live schema and migration/source audit found no goal-time column or persistence path; no schema migration was needed.

Bootstrap's concurrent scoped reads, authorized-list validation, request cancellation and private/no-store athlete responses remain intact. All measured visits require exactly one roster request and one detail request, exact projections, and no page/CSP/request errors.

## Verification and remaining work

39 relevant SQLite/Flask/API/UI checks passed. A broader 24-workflow Chromium run passed after the presentation/analysis/navigation changes; 14 final relevant workflows passed after roster tuning, including a new controlled-frame test for pending batches, resize, literal search cancellation, every roster ID, the final swimmer, keyboard use and navigation teardown. Eight final navigation workflows also passed after guarding explicitly changed pending destinations. The analysis regressions cover populated standards, exact cuts, faster/slower extremes, empty references and empty results. Existing escaping, supplied styles, local filtering, cached/dynamic navigation, stale request handling and zero duplicate reads were preserved.

The cold 500 ms goal and the proposed 20% simulated-mobile improvement remain acceptance targets, not claims. The next work should profile remaining result construction, layout and server work separately; optional dialog initialization and SQL changes require evidence. Batching improves selected-result availability but full-roster completion must continue to be reported independently. No result or roster membership is truncated to improve timings.
