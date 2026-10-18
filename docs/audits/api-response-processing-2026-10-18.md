# API response processing — October 18, 2026

Issue [#62](https://github.com/boatflyer/fmc-swim-tracker/issues/62) removes three redundant passes without adding a response cache. The response hook previously decoded every successful JSON response to recognize an envelope; query processing counted rows in a second walk after redaction; standards were encoded once for the response and again for the ETag. Even matching standards validators constructed and decoded a complete success body.

The success constructor now marks its Flask response with a private Python attribute. The hook still applies request IDs, `Vary: Cookie` and cache policy; unmarked successes and errors retain normalization. One public-value visitor redacts private subtrees, normalizes tuples and enforces the registered public-row budget. The separate recursive counter is removed. Standards encode sanitized/bounded data once through the configured Flask provider with deterministic keys and compact separators. Its bytes supply the ETag and 200 response fragment. Live scope/request metadata is encoded separately; authorization and data resolution precede conditional handling, and 304 returns before success-body construction. No payload, metadata, authentication or SQLite connection cache is added.

## Frozen data and method

The starting workspace was HEAD `8568468` plus existing pending #7/#56–#58 work. Source fingerprints cover `src`, `static` and `templates`: before `06c3e5429c7d4b38153a2dd1a47d288a869258540714f2d5d772a30367fa55ee`; after `3e193487523f891a8ad9d8f3edd11453b4c54fa6cbb1641bfebcdd8af6fd9c83`. Measurements ran on disposable private SQLite copies at ledger 41: two clubs, 451 club-athlete profiles, 9,890 result facts, 9,202 sources, nine rosters and 1,193 memberships. The local snapshot differs from the issue's earlier 14,299-fact evidence and production's browser dataset. No live migration or deployment was performed.

`scripts/benchmark_api_responses.py` runs two alternating before/after blocks, ten uninstrumented warm Flask requests per endpoint per block (20 per condition). Each worker warms its process/source cache first. Routing, authorization, scoped connection, service, serialization and response hooks are included; HTTP queue/network/rendering are excluded. A separate instrumented request records pass counts and nested stage costs. Those diagnostic timings overlap and must not be added; the old recursive-counter instrumentation counts nodes without timing each recursion. All workers pin `PYTHONHASHSEED=0`: an initial unfixed-seed comparison correctly rejected process-dependent Group Times list ordering. No passing timing block was selected by its speed.

Every measured 200 response matches the complete decoded authorized envelope across blocks, excluding only the varying request ID. Header contracts match (`Cache-Control`, `Vary`, MIME), and each response request ID matches its header. Conditional 304 responses have no body. ETag value changes are permitted content-validator migrations; weak/strong/multiple/matching/stale validators are tested independently. Raw private responses remain outside the repository; hashes, counts, settings and samples are in [the artifact](api-response-processing-2026-10-18.json).

Reproduce handlers with a frozen before tree and private migrated backup:

```bash
uv run python scripts/benchmark_api_responses.py \
  --database /private/snapshot.sqlite --before-source /private/before-tree \
  --club fmc --account-id 6 --runs 10 --output /private/api-passes.json
```

## Handler results

| Endpoint | Before median [range], ms | After median [range], ms |
| --- | ---: | ---: |
| Standards 200 | 58.32 [56.30–108.35] | 35.47 [33.81–72.63] |
| Standards conditional 304 | 58.76 [56.99–90.47] | 35.96 [34.23–71.01] |
| Group Times, 29/Y/M/15–16 | 53.46 [50.82–88.48] | 48.46 [46.83–90.74] |
| Small meet list, limit 1 | 6.15 [5.95–7.35] | 6.40 [5.82–6.72] |

Standards 200 and 304 improve in both alternating blocks. The Group Times aggregate is lower, but its direction reverses between blocks; neither Group Times nor the small response demonstrates a repeatable gain. Required JSON encoding, private redaction, live authorization and source construction remain.

| Work per request | Before | After |
| --- | ---: | ---: |
| Standards success-body decode, 200 / 304 | 1 / 1 | 0 / 0 |
| Standards public projection traversal | 1 plus 36,482 counter-node visits | 1 with budget |
| Standards large-data encodings | 2 (envelope and stdlib ETag) | 1 (provider fragment) |
| Standards success-body construction, 200 / 304 | 1 / 1 | 1 / 0 |
| Group Times success decode / second count | 1 / 12,332 node visits | 0 / 0 |
| Small success decode | 1 | 0 |

The 517,345-byte standards body becomes 517,355 bytes because live metadata uses separate JSON spacing; no data disappears. Group Times remains 244,666 bytes, the small response 391 bytes. All sizes are uncompressed. Provider encode-call totals include small session/meta work and therefore do not equal large-data encoding counts. The old stdlib ETag pass is measured explicitly (7.79 ms in the first diagnostic 200); it was not included in the original Flask-encoding timer.

A final independent warm after-profile retains significant costs: standards source projection takes 6.70 ms in its 200 probe and 46.31 ms in its 304 probe, public redaction/budget 12.22/13.12 ms, and total provider encoding 7.95/7.87 ms. These are individual diagnostic observations, not medians; the source outlier illustrates why individual diagnostics must not be treated as medians; its cause was not isolated. The next material investigation is source/public-projection allocation and its outliers, followed by the required fragment encoding. Changing that representation or introducing cross-request payload reuse requires a separate design; this change retains the specified per-request validation and no payload cache. Conditional 304 now avoids the envelope copy/encode/decode, but still must resolve, redact, bound and encode public data to validate its content.

## Separate uncached browser readiness

Four alternating before/after blocks also run ten reloads and ten swimmer selections each, totaling 20 visits per condition for each action. Chromium 145.0.7632.0 uses an already-running browser/eight-thread server, 1440×1000, 50 ms simulated network latency and CPU rate 1. HTTP cache is cleared and disabled between visits; OS/SQLite/source caches remain warm. Source stays fixed within each condition. Every complete API projection, rendered-result hash and all 284 roster IDs/82 the benchmark athlete results match before and after. No CSP violations or page errors occur.

The existing `scripts/benchmark_individual_times.py --warm --scenario target --runs 10` runner is used in alternating frozen trees with the same database, account 6, `--club fmc --roster 30:short --athlete 72`, `PYTHONHASHSEED=0`, and one private `--save-expected` projection reused through `--expected` for every subsequent block. The artifact contains every visit, source/build/benchmark fingerprint, request timing and settings.

| Readiness | Before median [range], ms | After median [range], ms |
| --- | ---: | ---: |
| Complete result DOM, reload | 369.05 [351.70–461.80] | 373.20 [358.30–457.60] |
| Complete result paint, reload | 477.95 [443.80–605.90] | 481.75 [437.90–585.20] |
| All-roster DOM | 541.15 [510.20–672.30] | 540.90 [499.40–648.20] |
| Roster frame completion | 574.00 [543.10–705.20] | 573.75 [532.00–681.10] |
| Complete result paint, selection | 158.70 [143.10–195.50] | 158.95 [144.00–260.10] |

There is no demonstrated browser-readiness gain. Result paint and all-roster DOM/frame completion are distinct; off-screen cards under content-visibility are not proven painted. These local medians below 500 ms do not establish the production 254/88 target, a fresh-process target, mobile behavior or #6/#7 completion.

## Regression and review

Tests use real Flask and SQLite. `test_api_serialization.py` covers all public sequence-count boundaries, private subtrees, tuple normalization and contract validation. Added API contracts prove trusted successes have zero response-body decode, unmarked successes and HEAD normalize, standards data encodes once, 304 skips body construction, live metadata differs per request, and changed reference data invalidates the validator. Matching/stale/weak/multiple/star validators, HEAD, gzip, structured 422 limits, changed account scope and account/family revocation remain private and tenant scoped. Existing command/error and real-CSP browser workflows run in the full suite. No typechecker is configured in `pyproject.toml`; changed Python modules pass compilation.

## Standards

Independent standards review: no actionable documented violations or heuristic change requests. Envelope trust, redaction, limits, cache headers and live access remain at their existing boundaries.

## Spec

Independent specification review: no implementation defects or scope creep. The final audit supplies the previously pending measurements and residual-path analysis.

Review summary: zero findings on either axis. Final validation: `uv run pytest tests/ -q` passed 653 tests, with 1 skipped and 160 passing subtests, in 640.50 seconds. The task-only commit contents also passed all 17 API/serialization contracts in a disposable checkout.
