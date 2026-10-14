# Individual Times warm production diagnosis — October 14, 2026

The user requested a warm browser with HTTP caching cleared, rather than fresh app/browser startup. Production's small API transfer is not the main delay: the two responses total approximately 12.25 KB gzip and arrive in 2–7 ms after the first byte. Server work and browser rendering account for most visible readiness time.

## Method and baseline

Target: `https://www.example.invalid/club/example/team-results/swimmers`, application build `55633d2ecdfff73ad4da`, ledger 39. Production retained 254 authorized roster swimmers and all 88 the benchmark athlete results; the older local 284/82 dataset is not substituted. Chromium 145.0.7632.0 used a 1440 × 1000 viewport with no artificial bandwidth/CPU/latency throttling. The production service remained running, the browser/context were reused, and one unmeasured initial visit warmed the browser/server. HTTP cache was cleared and disabled for each measured visit, with service workers blocked. Operating-system caches and unrelated production/shared-host scheduling were uncontrolled. Authentication was supplied privately outside the timer; no credentials or result documents appear in artifacts.

Five direct document navigations measured all 88 result rows attached with loading finished plus two animation frames. Five selections of the benchmark athlete from an already-loaded roster measured from the captured card click through the same readiness condition. Selecting another authorized swimmer before each measured click ensured a new detail read; document/component memory was retained in this scenario. Every visit compared exact meet/event/round/time/status values and every roster ID against the first accepted projection, captured real CSP/page errors, and retained private/no-store APIs. No production source changes occurred during baseline/comparison measurement.

| Warm production scenario | Median | Range | API reads |
| --- | ---: | ---: | ---: |
| Full page reload, HTTP cache cleared | 581 ms | 570–673 ms | one roster + one detail |
| Select the benchmark athlete on the loaded page | 243 ms | 225–255 ms | one detail |

The roster JSON is about 70.5 KB decoded / 6.75 KB gzip; detail is 113.5 KB decoded / 5.5 KB gzip. Selection waits approximately 98–117 ms for the first API byte, then spends substantial time rendering. Concurrent startup API reads wait approximately 173–203 ms. Warm server-local handler samples were 9.3–9.5 ms HTML, 75.6–78.1 ms roster and 94–143 ms detail; these were separate from browser timings. Profiling attributed roster time primarily to its summary query, and detail time to history queries and request-scoped standards lookup construction/classification. Classification and SQL remain unchanged in this fix.

One browser trace recorded roughly 102 ms layout, 56 ms style recalculation, 118 ms layer construction and 72 ms paint during reload; these diagnostic categories can overlap and must not be added as independent wall-clock costs. All 254 roster cards started entrance animations, including cards outside the scroll viewport. Selection had roughly 29 ms layout, 42 ms layer construction and 32 ms paint.

## Controlled CSS comparison and implementation

A persistent browser intercepted only the production stylesheet, using the same interception for every condition. Three alternating visits per condition retained the unchanged production build and exact 88-result/254-swimmer projections. Removing per-card animations measured 514 ms median (487–627 ms), compared with 593 ms baseline (584–628 ms). Adding generic list/table containment measured 516 ms (486–524 ms), so it was omitted. A separate three-visit alternating comparison measured 523 ms (509–549 ms) without card animations and 480 ms (465–483 ms) with automatic off-screen card layout. Post-API readiness medians in that second comparison were 186 versus 143 ms. These small comparisons justify the targeted change; they are not final deployed-production measurements.

`static/app.css` removes the per-card animation and its unused keyframes. A feature-gated `content-visibility: auto` / `contain-intrinsic-block-size: auto 37.25px` rule lets the browser defer off-screen card layout while all authorized cards remain in normal DOM. The estimate derives from the two existing text rows and their gap; `auto` remembers each card's rendered size. Unsupported engines retain normal rendering. No result is omitted, no pagination/virtualization/request path is added, and filters, focus, counts, classification, source scope and result markup remain unchanged. See [the browser documentation](https://web.dev/articles/content-visibility) for native off-screen rendering and accessibility behavior.

Roster readiness checks complete DOM count plus two frames. With automatic off-screen rendering, this must be described as all-roster DOM readiness rather than asserting that every off-screen card has been painted. Full-result readiness still requires every result row and the active detail to finish loading.

## Verification and artifacts

Ten relevant real-CSP browser workflows passed after the CSS change, covering direct/cached/dynamic navigation, cancellation, all roster IDs, visible final-card focus and scrolling, keyboard activation, exact memberships, local search/insights, responsive layouts, escaped text and zero unnecessary reads. Previously passing backend/standards/DB checks were reused because backend behavior is unchanged. Schema remains ledger 39.

Non-private artifacts: `/tmp/swimresults-warm-production-baseline.json`, `/tmp/swimresults-warm-production-trace.json`, `/tmp/swimresults-warm-animation-comparison.json`, `/tmp/swimresults-warm-visibility-comparison.json`. Final source deployment is followed by the same warm-browser production measurement; actual-network desktop results are separate from historical fresh-process/50 ms latency and mobile measurements.

## Released production measurement

Committed and deployed application source: `9a6be1b`, build `f7dfb909723df661ae60`; strict deploy applied zero migrations and retained ledger 39. Public health/build and deployment smoke checks passed. The same warm-browser procedure then made five visits per scenario with HTTP cache cleared/disabled. Every authorized roster ID and exact result projection matched the baseline hash, and reads remained two per reload/one per card selection with zero page/CSP errors.

| Final released production scenario | Median | Range | Baseline median |
| --- | ---: | ---: | ---: |
| Reload, all 88 results ready + two frames | 531 ms | 454–614 ms | 581 ms |
| Select the benchmark athlete on the loaded roster | 214 ms | 205–518 ms | 243 ms |

This is about a 9%/12% median reduction, with substantial variability and a selection outlier. The actual-network reload median remains above 500 ms; no simulated-latency or mobile target is claimed. The next profiled opportunities are roster-summary SQL and per-request standards lookup construction, which were left unchanged in this CSS fix. Final non-private artifact: `/tmp/swimresults-warm-production-final.json`. Temporary production authentication material was deleted after verification.
