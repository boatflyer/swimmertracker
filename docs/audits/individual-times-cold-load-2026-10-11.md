# Individual Times cold-load audit — October 11, 2026

the benchmark athlete's Individual Times page was evaluated locally with a fresh Chromium browser process and a fresh application process for each visit. Bootstrap improves the start of data loading, especially with CPU throttling; rendering remains the larger outstanding cost.

## Method

- Target: `/club/example/team-results/swimmers`.
- An isolated SQLite backup of the local data contained 394 club swimmers, 8,971 result rows, 284 swimmers in the selected roster, and the benchmark athlete's 82 results. The running server and original database were preserved.
- The browser HTTP cache was disabled, service workers blocked, and browser storage fresh. A valid authenticated session was supplied so sign-in time is excluded. Application template/reference caches started fresh. Operating-system filesystem caches were not cleared.
- Desktop viewport: 1440 × 1000. Mobile viewport: 390 × 844, with DevTools configured for 4× CPU slowdown, 1.6 Mb/s download, 750 Kb/s upload, and 80 ms latency. This is a laboratory simulation on localhost, not a physical phone or production-network measurement.
- Three alternating visits per condition compared the same final source tree with bootstrap prefetch enabled or disabled. Both conditions intercepted the bootstrap asset identically; disabling preparation kept the same URL/query helpers and remaining code. No test suite ran during this comparison. Hashes of all 265 backend/static/template files were unchanged throughout the final comparison.
- “Results rendered” means all 82 rows/cards were attached with detail loading finished, followed by two animation frames. It is a useful display-readiness estimate, not a field Core Web Vitals score.

## Measurements

| Median of three fresh visits | Prefetch disabled | Bootstrap enabled |
| --- | ---: | ---: |
| Desktop: first data request starts | 261 ms | 228 ms |
| Desktop: results rendered | 864 ms | 857 ms |
| Simulated mobile: first data request starts | 1,272 ms | 933 ms |
| Simulated mobile: results rendered | 2,536 ms | 2,308 ms |

Desktop completion is effectively unchanged within this small sample's variability. Simulated mobile requests start about 340 ms earlier; results render about 230 ms sooner, a roughly 9% improvement. Desktop completion ranges were 851–934 ms disabled and 809–874 ms enabled; mobile ranges were 2,442–2,633 ms disabled and 2,297–2,465 ms enabled. These are local observations, not production guarantees.

Every measured visit made exactly one roster request and one detail request, rendered the benchmark athlete's 82 results, and had zero page errors, failed requests, or CSP violations. The roster JSON was approximately 79 KB decoded / 7.7 KB gzip; detail was approximately 104 KB decoded / 5.3 KB gzip. More compression is unlikely to be the main improvement for these two responses.

## Implemented change

`static/bootstrap.js` starts page-owned roster/detail reads after `lib.js`, before navigation/features/Alpine initialize. `results.js` shares its URL-state and query builders and consumes each prepared response once. Both dynamic shell navigation and Team Results tabs prepare data before waiting for feature assets, then transfer the scope to the actual page root. Pending reads abort on superseded navigation and component destruction. Server authorization and authorized-list validation remain in place; athlete responses remain private/no-store, and no persistent athlete cache was added.

The browser tests also exposed an existing timing problem: a hidden Team Results destination could initialize before history changed and use the old page URL. Prepared pages now initialize from their destination URL, eliminating the extra wrong-scope list read.

## Next improvements, in priority order

1. **Reduce initial DOM and layout work.** The page creates 284 roster cards and 82 result rows/cards. Mobile samples still spent about 1.2 seconds in long main-thread tasks. Use bounded initial rendering or a viewport-based list, and avoid rebuilding existing cards when only selection changes. Keep the complete authorized dataset available for local search and filters.
2. **Reduce repeated presentation work.** Profile card/result construction, native-tooltip hydration and date formatting. Compute stable presentation values once and reuse them rather than regenerating them during reactive updates. Preserve supplied achievement appearance and canonical result insights.
3. **Optimize roster-summary SQL.** In a separate instrumented server sample, the summary query took about 84 ms of a 127 ms list request. Review query plans and existing indexes before changing aggregates; preserve exact roster membership and all-history summary semantics.
4. **Move optional dialog startup off the critical path if profiling supports it.** Analysis and sharing remain feature assets on this page. Their initialization can be delayed until first use while keeping dynamic loading, accessibility, and CSP contracts intact.

The cold standards/reference setup also contributes to server time. This audit did not change classification logic, schema, or server scheduling. Network fetches overlap feature initialization; CPU-heavy DOM rendering still uses the browser main thread.

## Verification

- Flask/SQLite/service/asset checks: **113 passed, 35 subtests passed**.
- Relevant Chromium workflows: **16 passed**, including direct loads, dynamic navigation, Team Results tabs, exact times, empty results, filters, cached visits, cancellation, CSP and page errors.
- Dedicated startup tests hold Alpine or results.js and prove that both scoped API responses complete before the held feature executes, without duplicate API requests.
- Concurrent-work check: the final measured source tree stayed unchanged; other workspace changes, including locally hosted Alpine/fonts, were preserved.
