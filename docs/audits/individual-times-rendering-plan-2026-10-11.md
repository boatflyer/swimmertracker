# Individual Times rendering plan — October 11, 2026

Status: phases 1–2 implemented October 12, followed by initial roster batching from phase 3 after traces confirmed substantial DOM work. The prior combined application release was committed as `61fd45f` and deployed before this plan. Schema remains 1.15.0, ledger 38. See [implementation evidence](individual-times-rendering-2026-10-12.md); further rendering/server work remains conditional on profiling and the unmet performance targets.

## Objective and evidence

Reduce the time to read and interact with the benchmark athlete's complete authorized results on a fresh load, concentrating first on browser rendering. Preserve exact result times, roster membership, filters, standards appearance, keyboard access, and dynamic navigation.

The existing goal is **below 500 ms at 50 ms simulated network latency**, without browser/application cache reuse and with every authorized result retained. That goal is unmet. Treat it as an acceptance goal, not a promised outcome. Track the throttled-mobile scenario separately; aim for at least a 20% median improvement from its current 2,308 ms baseline without degrading desktop readiness or interaction.

The [cold-load audit](individual-times-cold-load-2026-10-11.md) measured 284 roster cards and 82 result rows/cards. Median result readiness with bootstrap was 857 ms on desktop and 2,308 ms at 4× CPU slowdown with configured 80 ms latency/1.6 Mb/s download. Mobile long tasks totalled roughly 1.2 seconds. The two API responses already transfer approximately 7.7 KB and 5.3 KB compressed. Bootstrap starts data earlier, but does not remove main-thread rendering work.

Existing improvements must remain: concurrent, single-use bootstrap reads; authorized roster validation before detail commit; keyed roster-card reuse; one result layout per viewport; local search/meet filtering; supplied standards metadata; abortable navigation; and private/no-store athlete responses.

## Implementation order

| Phase | Work | Principal files | Exit evidence |
| --- | --- | --- | --- |
| 1 | Establish reproducible rendering measurements and attribute long tasks | New benchmark helper under `scripts/`; Chromium workflows | Comparable traces and exact data/DOM assertions |
| 2 | Reduce repeated presentation and reactive work | `static/results.js`, `static/lib.js`, `templates/index.html` | Lower main-thread work with identical rows, styles and behavior |
| 3 | Bound initial roster rendering and yield between expensive batches | `static/results.js`, `static/app.css`, `templates/index.html` | Responsive initial view; every swimmer remains reachable |
| 4 | Delay optional dialog initialization if traces justify it | `static/analysis.js`, `static/share.js`, shared asset/navigation helpers and templates | Faster startup; first-open dialogs remain correct and accessible |
| 5 | Investigate server work if the target remains unmet | `athletes/repository.py`, `athletes/service.py`, request/standards infrastructure | Query-plan-backed improvement with exact scoped projections |

### 1. Establish a repeatable baseline

Create a read-only benchmark workflow that backs up the local SQLite file into temporary storage, uses a fresh application/browser process for each run, disables browser caching/service workers, and never records credentials or private result payloads in artifacts. Supply authentication without including sign-in time. Clean up the private copy after measurement.

Run at least ten serial cold visits per scenario on an unchanged source tree, without competing test suites. Record build ID, viewport, network/CPU settings, dataset counts, cache limitations and host conditions. Use three scenarios: the existing 50 ms/unthrottled target, desktop without throttling for comparison with the audit, and the audit's throttled-mobile setup.

Measure HTML delivery, roster/detail request start and completion, result DOM completion followed by two animation frames, longest/total long tasks, DOM counts, and response sizes. Capture a Chrome performance trace to separate JavaScript, style recalculation, layout and painting. Report median, range and p95. Verify the benchmark athlete's 82 authorized results and their exact times independently of displayed DOM counts.

Profile cold direct links, a fresh list followed by swimmer selection, shell navigation, Team Results tab entry, and cached revisits separately. Preserve the original full-result readiness metric. If a future implementation initially renders only a viewport, introduce a separate viewport milestone rather than relabelling it as the old metric.

### 2. Remove repeated presentation work

Extend the existing keyed roster renderer rather than adding a second renderer. Selection-only changes should update the old/new active cards. Scope/result-filter changes must still update affected links and fields. Retain node identity where data and ordering are unchanged.

Build stable display projections once per detail/list revision: formatted dates, escaped labels, supplied achievement styles, and rendered result markup. Reuse canonical insights already produced by `rebuildResultInsights()` and supplied appearance metadata. Do not recompute standards or cache live SQLite connections. Invalidate projections on new data, relevant scope/PB changes and viewport-specific markup changes; keep those caches within the component lifetime.

Measure whether repeated Alpine bindings and tooltip/dialog hydration cause the observed tasks before altering them. Any hydration change should process new nodes only and preserve labels, native titles and dialog names. Verify escaping and exact appearance in both desktop rows and mobile cards.

### 3. Bound initial roster DOM and keep the main thread available

Apply the smallest measured improvement first. Keep the full authorized roster in memory, but render the visible region plus bounded overscan if initial card creation remains expensive. Prefer a bounded roster before considering viewport-based result rendering, so the existing all-82-results benchmark remains directly comparable.

Preserve numeric/selected ordering, local literal search, accurate full-list counts, valid swimmer URLs, selected-swimmer visibility and keyboard/focus traversal. Scrolling and searching must reach the final authorized swimmer. Browser find and assistive-technology behavior are acceptance considerations; choose batching over virtualization if a virtual list cannot preserve the required interaction.

For remaining long loops, schedule bounded batches that yield between frames; a chain of resolved promises alone does not yield a browser paint. Cancel queued work on data replacement, scope change, superseded navigation and `destroy()`. Aim for work units below 50 ms on the throttled profile, adjusting batch size from measured cost. No pending frame, observer or fetch may update a destroyed root.

The selected detail continues to await authorized list validation, but validation must not wait for all roster cards to be constructed. Prioritize usable selected results while later roster work proceeds. Do not truncate returned results or silently omit older swims to meet the target.

### 4. Delay optional interfaces only when justified

Inspect analysis/share initialization costs first. If material, load and initialize their dialog content on first use through the existing shared, deduplicated asset-loading contract. Simply removing their scripts while keeping eagerly evaluated Alpine components would break the page and is not an acceptable change.

First-open behavior must retain correct swimmer/event context, focus transfer, loading/error feedback, Escape/close behavior and cleanup. Subsequent opens should reuse the loaded assets, with no duplicate registrations or requests. Verify initial entry and both dynamic navigation paths under the real CSP; do not change CSP to accommodate the optimization.

### 5. Review remaining server time

If frontend changes leave the target unmet, measure SQL and application work separately. The audit's instrumented list sample attributed about 84 ms to roster-summary SQL within a 127 ms request. Inspect query plans and indexes before changing the query; preserve all-history counts, exact selected-roster membership, zero-result swimmers and coach/family scope.

Measure cold reference/standards setup without restructuring classification semantics. Schema/index changes, if justified, require normal versioned migrations and tenancy specifications. This phase should follow evidence rather than broad cache additions or speculative database rewrites.

## Regression and release gates

Use meaningful Chromium regressions for exact rows/times, styles, card/node identity where reuse matters, and the newly bounded rendering behavior. Cover first/last roster entries, zero-result swimmers, empty scopes, local literal search, selected swimmers hidden by search, age/season changes, PB mode, rapid selection, resize during a batch, direct links, cached tabs, cross-page navigation and superseded requests. Assert no unnecessary search/scroll/resize API calls, no duplicate startup requests, no stale commits, and no CSP/page errors. Exercise keyboard and focus behavior.

Iterate with focused checks. Run the appropriate broader suite once after implementation; reuse passing evidence until a relevant change warrants another run. Keep performance benchmarks serial and separate from test-suite execution. Compare the same dataset and conditions, and report any tradeoff or unmet target explicitly.

Deploy one measured phase at a time with the existing commit/rsync/backup/migration/audit workflow. Verify public build identity, health, authorized Individual Times and database integrity after promotion. The first implementation should cover phases 1–2; phase 3 follows only if their traces still show initial roster construction as a significant blocker.
