# Individual Times server processing — October 15, 2026

The agreed specification is in [GitHub #7](https://github.com/boatflyer/fmc-swim-tracker/issues/7), coordinated with [#6](https://github.com/boatflyer/fmc-swim-tracker/issues/6). Both issues remain open until the full-result target, correctness checks, production verification and stopping review pass. A median below 500 ms at 50 ms simulated latency is a checkpoint; further safe, repeatable gains remain in scope.

## Workload and measurement

A private SQLite backup of the running production database retains all 254 authorized FMC roster swimmers and all 88 the benchmark athlete results for roster `30:short`, swimmer `72`, schema ledger 39. The separate local database has 284 swimmers/82 results and is not substituted. Production source and the live database were not changed by these experiments.

`scripts/benchmark_individual_times.py --warm` now reuses its app/server and browser/context, performs an unmeasured warm-up, clears/disables HTTP cache between visits and blocks service workers. Select `--scenario desktop` for local loopback without added latency or `--scenario target` for 50 ms simulated latency, both at 1440 × 1000 with no CPU/bandwidth throttle. These local measurements against a production snapshot are separate from deployed actual-network production measurements. OS/SQLite caches and unrelated host scheduling remain uncontrolled.

Readiness requires loading to finish, every expected result row to exist and two further animation frames. Complete roster DOM readiness is measured separately; deferred off-screen cards need not have painted. Loaded-roster selections start at the captured the benchmark athlete-card click after selecting a different authorized swimmer. The harness checks complete stable API data, ordered roster IDs, browser result values, rendered result markup/appearance consistency, exact two/one API reads, private/no-store responses and real CSP/page errors. Reports contain hashes/timings rather than private result documents.

The warm report also measures isolated/concurrent endpoints through Flask's test client, including routing, scoped connection setup, services and serialization. These handler measurements exclude HTTP/Waitress queueing; browser resource timings describe the HTTP requests separately. Per-thread CPU time helps distinguish execution from scheduling/wait variability. Source/build, database and API projection hashes, schema ledger, browser, settings and sample counts are recorded.

Example on an authorized private snapshot:

```bash
uv run python scripts/benchmark_individual_times.py --warm \
  --database /private/snapshot.sqlite --club fmc --roster 30:short \
  --athlete 72 --account-id COACH_ACCOUNT_ID --runs 10 \
  --scenario desktop --scenario target --budget-ms 500 \
  --save-expected /private/baseline-api.json --output /tmp/warm-baseline.json
```

Use `--expected /private/baseline-api.json` in subsequent runs to verify complete before/after API data. Saved baseline documents are created exclusively with mode 0600 and contain private data; timing reports do not contain those documents. The budget check writes the report before failing when a reload median is at or above the requested threshold. The historical fresh-process mode remains available; `--trace` applies to that mode.

## Diagnosis and retained changes

- The original summary plan materialized broad scoped result/participation views, then joined and aggregated them for the roster. Selecting authorized swimmer IDs first and projecting only the required eligible result/participation columns reduced an isolated SQL experiment from 73.1 ms median to 51.3 ms. Outer joins, participation multiplicity, counts, historical eligibility and ordering remain intact. A final aggregate-before-metadata comparison reduced summary CPU further from 45.8 to 43.4 ms over fifteen samples, retaining exact rows; this simpler grouping is also retained. No index or migration was needed.
- A separate ten-pair alternating old/new roster endpoint comparison measured 101.3 ms (99.7–108.1) before and 70.1 ms (69.5–84.7) after. Complete data matched in twelve membership/filter cases, including empty scopes. These local samples are distinct from historical production handler timings.
- Standards effective rows and full lookups already had request-local reuse. The repeated work was selecting and sorting candidates for the same exact age/gender/event/course. Candidates now reuse that derived work, return independent appearance dictionaries and join the existing mutation invalidation. A request-local row index also lets classification build only the requested gender/event/course lookup; full catalog/table callers retain the complete lookup. Tests compare those projections across reference/custom tables, genders, courses and missing events.
- Detail assembly repeatedly resolved identical championship course/year contexts and current eligibility. It now reuses these values within that one swimmer's detail call, while each result's historical age still uses its own imported age and historical context. Seven detail/history/filter comparisons retained complete data. A twelve-pair diagnostic measured per-thread CPU medians of 133.6 ms before and 124.3 ms after this step; wall-clock ranges were highly variable, so this is execution-cost evidence rather than a page-readiness claim.
- The first reference read spent substantial time converting SQLite rows to dictionaries. Reading the column names once and pairing them with row values retains every column and the exact ordering, while avoiding repeated name lookups. A twenty-pair comparison retained identical rows and reduced CPU medians from 33.1 to 27.0 ms (wall medians 33.1 to 27.1 ms).

## Candidate review

Selecting reference rows separately for every required gender/event/course was tested on the full workload: 32 distinct event/course dimensions required 64 family-specific queries and reduced reference-read CPU from 33.9 to 27.7 ms. The simpler row-conversion change achieves comparable savings with one read, so the extra-query path was rejected. Generic CSS containment was already rejected by the October 14 audit and is not reintroduced.

A separate instrumented warm trace at simulated 50 ms latency retained the full data and recorded approximately 65 ms layout, 41 ms style, 44 ms paint and 119 ms function-call time. These diagnostic categories overlap and must not be added as independent wall-clock costs. JavaScript samples were distributed across Alpine, native row/card construction and styling rather than one large redundant function. The traced 575 ms reload is diagnostic, not an acceptance timing batch.

Remaining substantial server opportunities include avoiding the first reference read across requests and reducing shared-worker execution/queueing. These require an explicit freshness/concurrency design: reference metadata currently exposes no durable revision for arbitrary underlying reference edits, and a new request's SQLite data-version value alone is not a safe cross-worker cache key. Worker changes likewise need the isolated/concurrent evidence rather than a thread-count guess. No cross-request cache or worker change is included in the first phase.

## Initial readiness evidence and limits

The initial ten-visit warm baseline measured target reload readiness at 603 ms median (578–648) and loaded-roster selection at 261 ms. This is the reproducible failing budget check on the complete workload. The corresponding local no-added-latency reload median was 588 ms (499–863).

After the first roster/candidate changes, no-added-latency reload measured 527 ms median (435–905), while the target run varied from 554–1,259 ms with an 877 ms median. That noisy target batch does not establish a page-load gain. Source was unchanged within each measured batch and complete API data/requests remained correct. Later measurements must retain this variability rather than substitute isolated handler improvements or the historical deployed 531 ms median for the target result.

## Regression coverage

New real-SQLite tests exercise candidate reuse through classification/history, exact age/gender/event/course separation, independent appearance values, same-request edits and subsequent-request freshness; subset/full standards lookup equivalence; and repeated-course/year detail results with exact committed times and ages. Existing standards, API, seasonal roster, access, manual-result, transfer, export and browser suites provide the surrounding contracts. Architecture documentation records the request-local reuse and roster aggregation boundaries.

Verification passed 464 backend tests plus 157 subtests with real-HY3/browser workflows excluded, followed by 14 relevant real-CSP browser workflows. After the final reference-row conversion, all 71 standards checks passed. After the final aggregate-before-metadata change, 139 API/roster/access/cleanup tests plus 35 subtests passed. No frontend source changed in this phase.

## First-phase final local measurement

Final workspace build `213a8686b8363ef1901a`, source fingerprint `ea200f9f145658c250e572c311f6237cc6849d4291abc328cd323231bc40651b`, ledger 39. Ten visits per scenario retained all 254 swimmers/88 results, the exact original complete API projection hash, consistent rendered markup and two/one reads with zero CSP/page errors. This batch followed tests rather than running concurrently with them.

| Warm local scenario | Initial median/range | Final median/range |
| --- | ---: | ---: |
| No added latency, reload | 588 / 499–863 ms | 460 / 422–536 ms |
| 50 ms simulated latency, reload | 603 / 578–648 ms | 539 / 518–842 ms |
| 50 ms simulated latency, loaded-roster selection | 261 ms median | 229 / 225–291 ms |

An earlier complete final-stage target batch measured 534 / 510–731 ms before the last small aggregate change. The repeated target evidence still fails the 500 ms checkpoint. The executable budget check exits nonzero after writing its report; both issues remain open.

| Final handler scenario | Roster median/range | Detail median/range |
| --- | ---: | ---: |
| Isolated Flask request | 69 / 67–76 ms | 106 / 104–132 ms |
| Concurrent Flask requests | 120 / 104–143 ms | 167 / 161–190 ms |

Per-thread CPU medians were 68/106 ms isolated and 105/145 ms concurrent for roster/detail, respectively. These measurements establish execution/contended-request cost and exclude HTTP/Waitress queueing; they do not justify a particular worker count. Complete roster DOM readiness medians were 428 ms without added latency and 524 ms at 50 ms latency. No full off-screen roster-paint claim is made.

Non-private timing artifacts: `/tmp/swimresults-issue7-warm-baseline.json`, `/tmp/swimresults-issue7-warm-final.json`, `/tmp/swimresults-issue7-warm-final-aggregate.json`, and `/tmp/swimresults-issue7-warm-diagnostic.json`. Private database/API baseline artifacts remain outside the repository in a private temporary directory. The saved complete baseline is mode 0600; reports contain hashes and timing metadata only.

Production deployment and subsequent warm actual-network measurements are still required for the shared closing gate. Neither issue is complete on the initial endpoint evidence alone.

## Cross-request cache and source-index phase

The user approved cross-request standards reuse after the first phase missed the target. `results/standards/cache.py` now retains at most 16 immutable effective/compiled snapshots, keyed by resolved database path/device/inode, persistent database UUID, numeric club ID and a transactional standards epoch. A first standards read checks the epoch on every request. Migration `1.16.0+040_individual_times_cache.sql` installs one global control row and nine physical-table insert/update/delete triggers. This catches direct SQL, unchanged public revisions, appearance edits, reference refresh and cascading deletes across workers. Club authorization and swimmer data remain outside the cache.

Misses read the epoch and all standards under a deferred read savepoint. Existing transactions build private snapshots without publishing them, because a rolled-back epoch can later be reused for different committed content. The cache returns mutable copies only at public/request-local boundaries. National dimension maps share immutable compiled entries; the full catalog and Illinois lookups retain their previous contracts. Restart workers after an offline database restore/replacement, including in-place restores that repeat UUID/epoch.

The first cache-only ten-visit batch (`55ae15e88905fd9e4349`, ledger 40) preserved the original complete projection hash, 254 swimmers and 88 results. No-added-latency reload measured 442 ms (421–510), selection 196 ms (190–225); target reload measured 524 ms (484–594), selection 194 ms (185–214). Isolated roster/detail medians were 69/82 ms; concurrent medians 129/124 ms. The target still failed, so this was a checkpoint rather than a stopping point. Report: `/tmp/swimresults-issue7-warm-standards-cache.json`.

Two further measured candidates were retained:

- Profiling found recursive lookup copying paying abstract-mapping instance checks for immutable mapping proxies. A thirty-pair exact-value comparison reduced Illinois-copy CPU from 7.53 to 3.65 ms by checking the actual stored type.
- The scoped query plan selected result sources by club alone before joining facts. A covering `result_sources(club_id,swimmer_id,result_id,meet_id)` index reduced roster SQL CPU from 45.13 to 39.35 ms over ten paired runs with exact rows. Twelve alternating complete-API comparisons reduced roster CPU from 67.98 to 64.60 ms and detail CPU from 76.54 to 55.93 ms with exact data equality. This demonstrated index is included in migration 40. A separate meet-key index saved only 2.2 ms in the isolated query experiment and was not retained without broader evidence. Worker configuration stays unchanged; SQL/copy savings address measured execution rather than guessing at a thread count.

The additive migration was rehearsed on a private copy of the same production snapshot. The live database and user's existing local database were not migrated. Active schema/architecture/hosting documentation describes the new head and restart contract. New real-SQLite tests cover cross-request reuse, immutable nested appearance, independent worker caches, direct SQL, rollback epoch reuse, a concurrent writer during construction, separate database copies, bounded eviction, all nine triggers/cascades, and additive/atomic migration with provisioning. Historical migration fixtures now remove the new schema objects when restoring older heads, retaining their original exact-row assertions.

A subsequent freshness audit reproduced one older bypass: reference event catalog reads still used the legacy path-only cache after a reference edit. A new two-worker regression inserts an exact `75 FR` reference event, then checks both catalog choices and custom-table validation without changing the database path. The test failed before the fix. Request catalog reads now consume the same epoch-bound snapshot, including all reference events independently of the club's applied standards. Snapshot construction passes its reference catalog into the existing canonical event builder/validation path, avoiding recursive cache construction and preserving malformed/relay-event rejection. Read-only catalog consumers reuse immutable keys directly; mutable classification/export boundaries still copy appearance and row values. Non-request loading retains its existing behavior, and offline reference refresh/restore requires stopped/restarted workers.

The full backend run after the cache/index additions passed 471 tests and 157 subtests (216.06 seconds). Separate in-memory/replaced-file isolation tests passed (2 tests, 2.22 seconds), and the relevant real-CSP browser run passed 16 tests (51.20 seconds). After moving the reference catalog under epoch invalidation, 97 standards/API/swimmer/spreadsheet checks passed (57.53 seconds); targeted canonical-event/catalog and browser checks verify the final extraction. A private ledger-39 → 40 rehearsal preserved exact fingerprints of all 44 existing non-ledger tables, with integrity and foreign-key checks passing.

## Final server checkpoint and browser batching candidate

The complete cache/index/catalog server build `533b6ae1181800849784` (source `6d279f56eb35d4dbc8f8715866f9fa47cbcd9e31ea1da2fb9814439dbf47f7b2`, ledger 40) retained projection `5687b31df0e090c3e7ec1223bb911e70eb6feaf9b35e7f6b884f7766efd9c2ea` and every authorized result. Ten local warm reloads/selections per scenario measured:

| Scenario | Full-result reload median/range | Loaded-roster selection median/range | Full-roster DOM median |
| --- | ---: | ---: | ---: |
| No added latency | 418 / 380–485 ms | 167 / 160–210 ms | 440 ms |
| 50 ms simulated latency | 506 / 489–538 ms | 161 / 160–209 ms | 533 ms |

Isolated roster/detail median/range: 65 / 64–68 ms and 49 / 48–81 ms; per-thread CPU medians 65/49 ms. Concurrent requests: 105 / 100–186 ms and 87 / 81–183 ms; CPU medians 94/79 ms. The full-result budget remained red by 6 ms. Report: `/tmp/swimresults-issue7-warm-cache-index.json`. The final reference-catalog extraction passed 16 focused standards/API checks (15.93 seconds) and 7 applicable real-CSP browser workflows (21.93 seconds).

Browser samples still showed long tasks (target median cumulative 122 ms, longest task 102 ms), so the next reversible candidate reduces desktop roster batches from 96 to 48 cards. All authorized roster data remains available immediately for validation/local filters; every card must still reach the normal DOM, with cancellation and keyboard access preserved. Full-result and complete-roster DOM readiness remain separate measurements; any trade-off must be reported rather than hidden by the result target.


## Browser scheduling checkpoint

Uniform 48-card desktop batches measured 409 ms (372–464) without added latency and 496 ms (451–567) at 50 ms latency, but complete roster DOM readiness rose to 481/575 ms. The retained candidate instead starts with 24 cards and continues in desktop batches of 48 (mobile stays at 24). All data is immediately available to local filters and authorization validation; all 254 normal roster cards still arrive, and no result is deferred or removed.

Build `7d34baef72906a2fd8be`, source `830a2ffc7258970cbd56e246f82b1705b3dcbe302d6e50e2475c0bbb20a0ceed`, ledger 40, original complete projection hash retained. Ten-visit initial checkpoint:

| Scenario | Full-result reload median/range | Loaded-roster selection median/range | Full-roster DOM median/range |
| --- | ---: | ---: | ---: |
| No added latency | 411 / 373–438 ms | 160 / 159–195 ms | 488 / 445–521 ms |
| 50 ms simulated latency | 483 / 442–558 ms | 169 / 159–195 ms | 558 / 519–608 ms |

This meets the median checkpoint in this batch, with individual visits above 500 ms. Full-roster DOM readiness is 25 ms later at the target setting than the unchanged-browser server checkpoint (533 → 558 ms), while full-result readiness improves 23 ms (506 → 483 ms). The trade-off is explicit, and no full off-screen paint claim is made. Maximum observed target long task fell from 102 to 91 ms; cumulative long-task time did not uniformly fall, so it is not claimed as a total-CPU reduction. Sixteen real-CSP browser workflows passed after the batching change (53.75 seconds), covering cancellation/search, full roster/keyboard access, direct/dynamic/cached navigation, scope, empty detail, node reuse, styles/manual times and family preview. Report: `/tmp/swimresults-issue7-warm-initial24.json`; rejected uniform-batch comparison: `/tmp/swimresults-issue7-warm-batch48.json`.

The unchanged initial-batch build then passed a separate twenty-visit target repeat: reload 490 ms (470–564), selection 162 ms (144–219), complete-roster DOM 566 ms (525–639). Across its thirty target visits, full-result reload was 487 ms (442–564) and selection 162 ms (144–219). These repeated local medians meet the agreed checkpoint; outlying visits still exceed it. Artifact: `/tmp/swimresults-issue7-warm-final-repeat.json`.

The final instrumented browser trace found approximately 100 ms function-call time, 68 ms layout, 32 ms style and 41 ms paint, spread across result construction, Alpine scheduling and normal full-view work. The one traced reload was 522 ms and is excluded from acceptance samples; profiler overhead and overlapping timeline categories prevent treating it as another clean timing visit or adding its categories together. The profile showed no new large redundant render path. Generic containment remains rejected; worker/process changes have no measured queueing justification. Further architecture or presentation reductions would need a new targeted investigation rather than dropping data or guessing at configuration. Diagnostic: `/tmp/swimresults-issue7-final-diagnostic.json`.

The stopping review did expose a further safe cache improvement after the checkpoint. Twelve paired detail requests measured an empty standards cache at 165 ms (134–175), versus 49 ms (48–57) with reuse. This is an in-process standards-cache miss measurement, not a fresh browser/server measurement. Profiling attributed much of the miss cost to a generic recursive freeze visiting 126,000 scalar/container values. Standards rows contain only scalar values and the canonical flat appearance mapping, so immutable/copy boundaries now operate on those known row/lookup containers directly. Generic freeze/thaw traversal is removed. All 97 standards/API/swimmer/spreadsheet checks passed after that replacement (61.45 seconds), retaining exact data and nested mutation protection. The final source is measured again below rather than reusing earlier build IDs as final evidence.


## Final source, repeated measurement and stopping review

Final build `d84dfddf7edfe3288dc0`, source `4beca06c8b062b7e4f27e6e4e706aead53f1a59d1b8f7cb074dc8f04f3cd430d`, ledger 40. The final row-copy implementation passed all 97 standards/API/swimmer/spreadsheet checks. It reduced in-process empty-cache detail wall/CPU medians from 165/165 to 130/129 ms (wall range 102–132); reused-cache medians were 44/44 ms (43–57). Cache construction remains more expensive than a hit; the first request per worker after an epoch change pays the immutable compilation cost. These cache-miss figures are separate from fresh-process/browser startup and the warm target protocol.

The final source was then measured in twenty visits/selections per scenario and a separate ten-visit target repeat, with tests/profiling stopped. Every visit preserved the original full projection hash, 254 swimmers, 88 results, rendered values/appearance, expected two/one reads, private/no-store policy and zero CSP/page errors.

| Final source, local warm scenario | Full-result reload median/range | Loaded-roster selection median/range | Full-roster DOM median/range |
| --- | ---: | ---: | ---: |
| No added latency, 20 visits | 398 / 370–503 ms | 160 / 142–237 ms | 478 / 449–586 ms |
| 50 ms latency, 20 visits | 493 / 446–668 ms | 162 / 143–291 ms | 572 / 523–750 ms |
| 50 ms latency, 10-visit repeat | 512 / 471–770 ms | 182 / 150–290 ms | See raw report |

Across all thirty final-source target visits, reload measured **501 ms median (446–770)** and selection **162 ms (143–291)**. This does **not** establish a repeatable sub-500-ms result, despite the passing twenty-visit batch and the earlier 483/490-ms checkpoint batches. Both #6 and #7 remain open. The earlier checkpoint is superseded by this final-source stopping result; no production improvement is claimed before deployment.

Final twenty-sample isolated roster/detail handlers measured 66 / 64–72 ms and 45 / 43–78 ms, with CPU medians 66/44 ms. Concurrent medians/ranges were 105 / 102–132 ms and 87 / 80–134 ms, CPU 98/77 ms. Handler savings remain meaningful; they are not additive page savings. No-added-latency readiness improved from the original 588-ms median to 398 ms. The initial target baseline was 603 ms (578–648); final combined target readiness improved to 501 ms while retaining every result.

Outliers were retained and inspected. In the first final-source target batch, the three slowest reloads combined later API completion (466–492 ms) with 68–98-ms browser tasks. In the repeat, the 770-ms visit had API reads complete by 325 ms but included a 206-ms browser task; another 735-ms visit had API completion at 549 ms. The delay is not explained solely by handler work. OS/browser scheduling and GC are uncontrolled, and these observations do not establish a single causal host explanation. No samples were discarded or replaced by isolated CPU/HTML/network-idle figures.

Retained improvements: selected-roster aggregation, within-request candidate/context reuse, faster reference-row conversion, a bounded immutable epoch-validated standards/reference catalog cache, the measured swimmer-source index, direct container copies, and smaller first/subsequent roster batches. Rejected/deferred candidates: per-dimension reference SQL (extra queries for little CPU gain), the weak isolated meet-key index result, generic CSS containment, speculative worker/process changes, and data/DOM omission. A final trace and backend profile leave normal scoped SQL/setup plus distributed Alpine/result/layout/paint work; further gains require a focused browser/startup design rather than another local standards-cache tweak. This is the reviewed plateau of the authorized implementation, not completion of the shared performance/deployment gate.

Final reports: `/tmp/swimresults-issue7-warm-final-copy.json`, `/tmp/swimresults-issue7-warm-final-copy-repeat.json`, `/tmp/swimresults-issue7-final-cache-costs.json`. The frozen input is a privately migrated copy; production and the user's existing local database remain untouched. Deployment requires the matching source and offline migration 40, with stopped/restarted workers and the normal strict row-count audit. Production deployment/actual-network verification remains a separate review step.
