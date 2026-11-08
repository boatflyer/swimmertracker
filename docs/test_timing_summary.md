# Test timing snapshot

Browser workflows share one session-scoped Chromium process. Each test owns fresh browser contexts and closes them, including routes, on failure; cookies, storage, pages and viewport settings are isolated. Chromium and Playwright stop at session teardown. A two-workflow sample measured 9.21 s before and 8.40 s after this harness change; this small sample does not establish a full-suite speedup.

The [November 7 standards season-version audit](audits/standards-season-versions-2026-11-07.md) measures the new behavior on a private 284-swimmer/82-result backup. Warm handler medians are roster 64.91→64.30 ms, detail 43.86→47.13 ms, and Group Times 82.94→91.42 ms, retaining recorded result facts. First catalog/season compilation costs increase and are reported separately. These server measurements do not establish the browser paint gate.

The [October 18 API response audit](audits/api-response-processing-2026-10-18.md) records #62 on the same private 284-swimmer/82-result snapshot. Two alternating 20-sample conditions retain complete authorized bodies and headers: standards 200 improves 58.32→35.47 ms and conditional 304 58.76→35.96 ms. Marked successes have no response decode, redaction/counting share one traversal, and standards encode public data once; 304 skips success-body construction. Required source/redaction/encoding costs remain. Separate uncached warm-browser reload paint is 477.95→481.75 ms, with no demonstrated page-readiness gain; #6/#7 and production gates remain unchanged.

The [October 17 age projection audit](audits/seasonal-current-ages-2026-10-17.md) records #61 on a frozen private 284-swimmer/82-result dataset. Six due birthdays among 451 club profiles refresh in 2.11 ms median [2.06–2.73]. Twenty handler samples preserve authorized result facts; roster 64.21→66.05 ms, detail 36.73→36.17 ms and Group Times 52.04→54.77 ms show no demonstrated speedup. Five uncached warm-browser visits at 50 ms simulated latency give complete-result paint medians 492.00→539.00 ms (slower in the after block). The after median remains above 500 ms; #6/#7 and production gates remain open. The audit separates result DOM/paint, all-roster readiness, exact facts, migration integrity and cache limits.

The [October 17 relay candidate audit](audits/relay-candidates-2026-10-17.md) records #60 on the frozen local snapshot including prior pending work. Twenty samples per condition retain all 46 winning rows and complete recommendations for 24 swimmers: repository median 25.14→5.35 ms, handler 33.57→13.50 ms and unchanged solver 0.52→0.51 ms. The new materialized history set holds 89 eligible performances, and display decoration handles winners only. Uncached warm-browser initial readiness at 50 ms simulated latency is 347.75→321.35 ms, with overlapping ranges and a weaker second block; interactive event changes are 122.40→122.50 ms, so no interactive gain is claimed. Full plans, exact equality, fingerprints, ranges and residual profiling are recorded in the audit; #6/#7 and deployed-production gates remain separate.

The [October 17 meet-entry snapshot audit](audits/meet-entry-snapshot-2026-10-17.md) records #59 on a frozen local snapshot including pending #56–#58 work: 146 authorized swimmers, 254 merged entry pairs and two linked sources. Twenty samples per condition in two alternating blocks preserve complete API payloads, page content and grid rows. Entry API median is 114.60→18.74 ms; meet HTML is 118.41→30.04 ms. Uncached warm-browser meet-page readiness at 50 ms simulated latency is 333.05→257.75 ms. Entry-grid readiness is 894.50→770.65 ms overall, but the direction reverses in block two, so no repeatable grid-readiness gain is established. The audit includes ranges, query plans, source/data fingerprints, work counts and residual profiling; these are separate from deployed-production and #6/#7 gates.

Measured `2026-08-16T21:10:59.683068-05:00` with `uv run pytest tests/ -q --durations=0 --junitxml=/tmp/swimresults-pytest-timings.xml`.
Timings are machine-specific estimates and include setup, test execution, and teardown for each collected top-level test.
`unittest` subtests are included in their parent test's duration because pytest's JUnit output does not time them separately.

- Total wall time: **145.69s**
- Recorded top-level test rows: **260** (259 passed, 1 skipped)
- Nested `unittest` subtests included in parent timings: **124**
- Median row: **0.172s**
- 95th percentile row: **3.211s**
- Complete per-test data: [`test_timings.csv`](test_timings.csv)

## Timing distribution

| Duration | Top-level tests |
| --- | ---: |
| Under 0.01s | 78 |
| 0.01-0.10s | 37 |
| 0.10-0.50s | 76 |
| 0.50-1.00s | 41 |
| 1.00-3.00s | 10 |
| Over 3.00s | 18 |

## Slowest tests

| Test | Seconds |
| --- | ---: |
| `tests/test_browser_workflows.py::test_diagnostics_automatically_samples_response_time_without_refresh` | 6.756 |
| `tests/test_browser_workflows.py::test_group_times_multi_age_entry_editing_and_export` | 5.106 |
| `tests/test_browser_workflows.py::test_individual_times_filters_entry_gender_and_upload_navigation` | 4.675 |
| `tests/test_browser_workflows.py::test_filters_accessibility_and_mobile_results_reset_across_cached_views` | 4.116 |
| `tests/test_browser_workflows.py::test_roster_table_filters_continuous_scroll_and_bulk_confirmation` | 3.875 |
| `tests/test_browser_workflows.py::test_roster_page_upload_posts_to_registered_import_route` | 3.866 |
| `tests/test_browser_workflows.py::test_home_and_season_setup_are_boxed_and_interactive` | 3.823 |
| `tests/test_browser_workflows.py::test_switching_team_result_views_resets_page_filters` | 3.571 |
| `tests/test_browser_workflows.py::test_successful_meet_edit_clears_edit_intent_but_validation_keeps_it` | 3.566 |
| `tests/test_browser_workflows.py::test_group_times_clearing_required_filter_aborts_stale_results` | 3.425 |
| `tests/test_meet_manager.py::test_web_upload_previews_and_imports_real_meet_manager_backup` | 3.364 |
| `tests/test_browser_workflows.py::test_edit_season_has_large_filtered_preview_and_correction_upload` | 3.315 |
| `tests/test_browser_workflows.py::test_mobile_team_results_switch_hides_previous_view` | 3.211 |
| `tests/test_browser_workflows.py::test_mobile_meet_and_roster_interactions` | 3.207 |
| `tests/test_browser_workflows.py::test_entry_changes_warn_before_cancel_and_return_to_meet_context` | 3.148 |
| `tests/test_browser_workflows.py::test_group_times_inspector_layout_colors_and_mobile_dismissal` | 3.066 |
| `tests/test_browser_workflows.py::test_individual_times_zero_result_swimmer_and_roster_navigation_are_isolated` | 3.047 |
| `tests/test_browser_workflows.py::test_meet_list_workspace_filters_status_and_creation_paths` | 3.001 |
| `tests/test_browser_workflows.py::test_mobile_navigation_keeps_focus_and_club_context` | 2.904 |
| `tests/test_browser_workflows.py::test_group_times_export_is_available_before_generating_a_sheet` | 2.896 |

## Time by test file

File totals overlap in wall-clock terms only when pytest runs concurrently; this suite currently runs serially.

| File | Rows | Total seconds | Median | Slowest |
| --- | ---: | ---: | ---: | ---: |
| `tests/test_browser_workflows.py` | 24 | 83.432 | 3.209 | 6.756 |
| `tests/test_webapp.py` | 88 | 40.458 | 0.458 | 1.126 |
| `tests/test_real_hy3_pipeline.py` | 11 | 7.252 | 0.773 | 0.879 |
| `tests/test_meet_manager.py` | 9 | 4.312 | 0.002 | 3.364 |
| `tests/test_api_contracts.py` | 8 | 2.681 | 0.317 | 0.405 |
| `tests/test_championship_age_integration.py` | 4 | 1.871 | 0.456 | 0.525 |
| `tests/test_routes_auth_matrix.py` | 1 | 1.720 | 1.720 | 1.720 |
| `tests/test_feature_acceptance.py` | 3 | 1.159 | 0.462 | 0.463 |
| `tests/test_infra_database.py` | 11 | 0.562 | 0.006 | 0.317 |
| `tests/test_seasonal_roster.py` | 14 | 0.387 | 0.012 | 0.120 |
| `tests/test_auth_service.py` | 7 | 0.239 | 0.001 | 0.234 |
| `tests/test_hy3_importer.py` | 16 | 0.235 | 0.012 | 0.096 |
| `tests/test_roster_file.py` | 7 | 0.042 | 0.001 | 0.025 |
| `tests/test_auth_repository.py` | 3 | 0.033 | 0.011 | 0.011 |
| `tests/test_spreadsheet_service.py` | 3 | 0.025 | 0.001 | 0.024 |
| `tests/test_hy3_service.py` | 6 | 0.021 | 0.002 | 0.014 |
| `tests/test_web_security.py` | 4 | 0.015 | 0.003 | 0.006 |
| `tests/test_health.py` | 2 | 0.011 | 0.005 | 0.010 |
| `tests/test_server_config.py` | 5 | 0.011 | 0.001 | 0.005 |
| `tests/test_standards_service.py` | 7 | 0.006 | 0.001 | 0.001 |
| `tests/test_swimmer_service.py` | 4 | 0.006 | 0.002 | 0.002 |
| `tests/test_standards.py` | 6 | 0.004 | 0.001 | 0.001 |
| `tests/test_championship_calendar.py` | 5 | 0.003 | 0.001 | 0.001 |
| `tests/test_relays_service.py` | 2 | 0.003 | 0.002 | 0.002 |
| `tests/test_dashboard_service.py` | 2 | 0.000 | 0.000 | 0.000 |
| `tests/test_runtime_metrics.py` | 1 | 0.000 | 0.000 | 0.000 |
| `tests/test_time_utils.py` | 7 | 0.000 | 0.000 | 0.000 |

## Regenerate

```bash
uv run pytest tests/ -q --durations=0 --junitxml=/tmp/swimresults-pytest-timings.xml
uv run python scripts/report_pytest_timings.py /tmp/swimresults-pytest-timings.xml --csv docs/test_timings.csv --summary docs/test_timing_summary.md
```


## Individual Times delivery — October 11, 2026

Prior controlled evidence: [October 12 rendering audit](audits/individual-times-rendering-2026-10-12.md). Ten fresh-process visits per scenario measured selected-result medians of 789 ms desktop, 882 ms at 50 ms latency, and 2,166 ms simulated mobile; every visit retained 82 exact results and the full 284-swimmer roster. Mobile full-roster paint was measured separately at 2,342 ms. The 500 ms goal remains unmet. `scripts/benchmark_individual_times.py` provides isolated-backup measurements, exact projection checks and optional Chrome timeline summaries.

The acceptance target is an **uncached** the benchmark athlete load below 500 ms at 50 ms simulated network latency. Warm browser-cache numbers do not count. Chromium used a new browser context and a fresh Flask/Waitress app for each of three runs against a private snapshot of the existing club database. Browser caching was disabled; no app-level standards-response cache was used. All 82 results were retained. Bandwidth and CPU were not throttled; other host workloads were not stopped.

Network finish is the last navigation/resource `responseEnd`, excluding Playwright's network-idle wait. Painted results require the selected detail to finish loading followed by two animation frames.

| Run | Network finish | Results painted |
| --- | ---: | ---: |
| 1 | 1387 ms | 2390 ms |
| 2 | 679 ms | 1702 ms |
| 3 | 621 ms | 1020 ms |

Means: **896 ms network finish**, **1704 ms painted**. The 500 ms target remains unmet.

Delivery changes remove unrelated feature scripts and external Alpine/font requests, preserve standards-mode HTML, start scoped list/detail requests early, reuse classification metadata, avoid redundant framework bindings and constrain the selected-swimmer summary query. Normal public asset caching remains available, but is excluded from this benchmark.

Regression evidence: the broader Flask run passed 449 tests and 157 subtests before the final asset changes; 79 focused standards/UI/browser checks passed during final integration, followed by 13 passing checks on the final asset/startup implementation. A complete browser-suite rerun after those final changes remains outstanding.

Latest desktop sample: [October 13 runtime/rendering audit](audits/individual-times-runtime-2026-10-13.md). Three fresh-process visits per scenario retained 82 exact results and all 284 swimmers, with selected-result medians/ranges of 845 / 818–1,262 ms desktop and 889 / 873–2,483 ms at 50 ms latency. Full-roster paint medians were 852 and 873 ms. This small, variable local sample does not establish a speed gain or meet the local 500 ms target; production desktop speed and mobile were not re-measured.

## Warm-browser production diagnosis — October 14, 2026

The user requested an already-running browser/server with HTTP cache cleared, replacing cold process startup for this investigation. Five production visits retained 88 results and 254 roster swimmers: full-result paint median/range 581 / 570–673 ms on reload and 243 / 225–255 ms when selecting the benchmark athlete from the loaded roster. API bodies took 2–7 ms to arrive; roster/detail responses were approximately 6.75/5.5 KB gzip. Alternating browser-only CSS comparisons measured 593 ms baseline, 514 ms with card animations disabled, and 480 ms with animations disabled plus automatic off-screen card layout. See the [production warm audit](audits/individual-times-production-warm-2026-10-14.md) for process/cache boundaries, ranges, trace evidence and preserved-data checks. These actual-network desktop samples do not establish a 50 ms simulated-latency or mobile result.

Released source `9a6be1b` / build `f7dfb909723df661ae60` was re-measured on production using the same warm browser/server and cleared HTTP cache: five reloads measured 531 ms median (454–614), and five the benchmark athlete selections measured 214 ms (205–518), retaining the exact 88 results/254 roster IDs and two/one API reads respectively. The actual-network reload median remains above 500 ms; the selection outlier and uncontrolled host/network scheduling limit the small sample. No 50 ms simulated-latency/mobile improvement is claimed.

## Individual Times server work — October 15, 2026

The [server-processing audit](audits/individual-times-server-2026-10-15.md) records the current 254-swimmer/88-result production-snapshot comparison and the shared #6/#7 closing gate. `scripts/benchmark_individual_times.py --warm` measures a reused browser/server with HTTP cache cleared/disabled between visits; choose `--scenario target` for 50 ms simulated latency and `--scenario desktop` for local loopback without added latency. Fresh-process measurements remain a separate mode. Warm reports include complete API and rendered-markup checks, isolated/concurrent handler measurements, CPU time and separate full-result/full-roster-DOM readiness. `--save-expected` saves a private complete API baseline; `--expected` checks subsequent runs against it, and `--budget-ms 500` makes the full-result threshold an executable failure condition.

Backend verification passed 464 tests and 157 subtests with real-HY3/browser workflows excluded (282.34 seconds). Fourteen focused real-CSP browser workflows passed (45.69 seconds). After the final equivalent SQLite-row conversion change, all 71 standards/reference/custom/appearance checks passed (36.01 seconds). These checks establish correctness; endpoint savings alone do not satisfy the full-result target or deployed-production verification.

The final aggregate-before-metadata query then passed 139 API/roster/access/cleanup tests and 35 subtests (71.02 seconds). Final warm local production-snapshot measurements retained 254 swimmers/88 results: reload median/range 460 / 422–536 ms without added latency and 539 / 518–842 ms at 50 ms simulated latency (ten visits each). The target remains unmet; these are local snapshot measurements, not new deployed-production results. Full settings, endpoint timings, repeat batches and artifacts are in the audit.


The subsequent standards-cache/index phase passed 471 backend tests and 157 subtests (216.06 seconds). Final standards/API/swimmer/spreadsheet validation passed 97 tests (61.45 seconds); after desktop batching, 16 real-CSP browser workflows passed (53.75 seconds). The immutable cache checks a durable UUID/epoch across workers, includes the reference event catalog, and bypasses sharing for existing transactions. Migration 40 adds its control row/triggers plus the measured swimmer-source index. A private migration rehearsal retained exact fingerprints of all 44 pre-existing non-ledger tables.

Final build `d84dfddf7edfe3288dc0` retained 254 swimmers/88 results and complete API equality. Twenty local no-added-latency visits measured reload 398 ms (370–503), selection 160 ms (142–237); twenty 50-ms-latency visits measured 493 ms (446–668), selection 162 ms (143–291). A separate ten-visit target repeat measured 512 ms (471–770), so the combined thirty-visit target median is **501 ms**, not a proven repeatable sub-500-ms result. Full-roster DOM median was 572 ms in the twenty-visit target batch; all cards remain keyboard/search/scroll accessible. Cached isolated roster/detail processing was 66/45 ms. Both issues remain open for further browser/startup work and separate deployed-production validation. The audit records the complete candidate log, profiles, outliers, cache-miss costs and migration requirements; earlier passing checkpoint batches must not be presented as final-source acceptance.

## Individual Times card-count comparison — October 17, 2026

`scripts/benchmark_individual_times_counts.py` measures whether the roster's results/events/meets numbers delay the selected swimmer's complete results. The default comparison now tests unchanged cards against a roster with no result-history summary reads. The experimental roster omits the three totals and unused latest-meet/course/ready-or-empty status fields, keeps the same identity/profile/membership and error filtering, and leaves the complete selected-swimmer detail endpoint unchanged. An untimed SQLite authorizer denies result and participation reads to verify that the summary lookup is actually absent. All experimental source changes live in temporary copies; the working application/API is unchanged. Optional `--variants with_counts hidden_counts without_totals` reproduces the earlier rendering/numeric-aggregation controls, which retain history lookups and cannot answer the cost of eliminating them.

```bash
uv run python scripts/benchmark_individual_times_counts.py \
  --database /private/snapshot.sqlite --club fmc --roster 30:short \
  --athlete 72 --account-id COACH_ACCOUNT_ID \
  --runs 10 --blocks 2 --scenario target \
  --output /tmp/individual-times-counts.json
```

The primary metric is complete selected-result DOM readiness plus two browser frames, timed separately from navigation and from a click on the loaded roster. Reports include median/range, every sample, differences from the current cards, isolated/concurrent roster and detail handler timings, and full-roster DOM readiness separately. Two blocks reverse variant order, yielding twenty reloads and twenty selections per condition by default. `target` uses 50 ms simulated latency; `desktop` has no added latency and `mobile` is a separate scenario.

Each batch reuses its warmed browser/server; processes restart between batches. HTTP cache is cleared/disabled between visits, standards are warmed, and OS/SQLite caches and host scheduling remain uncontrolled. Cross-variant checks require identical complete detail data/rendered results, roster membership/order and identity/age metadata, plus the requested count-element presence, normal request counts and no real-CSP/page errors. Only the history-free experimental list omits unused history-derived fields and status; numeric-only controls continue comparing all list fields except the three totals. This is a measurement tool; it does not remove counts from the application or establish the #6/#7 performance gate.

The [October 17 card-count audit](audits/individual-times-card-counts-2026-10-17.md) records twenty samples per variant on the 254-swimmer/88-result snapshot: reload medians were 488.8 ms with counts, 494.8 ms with count elements removed, and 484.6 ms without numeric totals. The small apparent benefit reversed between batches, and isolated roster cost remained approximately 65 ms. No consistent performance gain was established. Complete details/rendered results and non-count roster metadata matched; the retained latest-meet/course/status work limits this conclusion to label rendering and numeric aggregates.

The [corrected no-roster-history audit](audits/individual-times-no-roster-history-2026-10-17.md) removes the history lookup itself: twenty samples per condition at 50 ms simulated latency measured reload medians of 492.7→454.2 ms, isolated roster handlers 65.6→21.7 ms, and loaded-roster selection 159.6→160.2 ms. The reload improvement held in both reversed-order blocks. A SQLite authorizer proved the experimental roster read no result/participation rows. All 254 swimmers/88 selected results remained, with identical complete detail data/markup and retained card metadata; unused roster summary fields/status were intentionally omitted only in the temporary experiment. Eighty measured browser visits and three focused tests passed. The current app/API remains unchanged, and #6/#7 remain open.


## Cross-page request compute audit — October 17, 2026

The [cross-page audit](audits/request-compute-2026-10-17.md) profiles nine representative request paths beyond Individual Times with `scripts/profile_request_compute.py`. Five warm, instrumented Flask requests per path measured Group Times options at 96.93 ms, a selected-group export at 1,537.82 ms, entry-sheet retrieval at 127.53 ms and relay retrieval at 106.18 ms. The audit separates shared connection setup, result-history reads, duplicate payload builds, age metadata and API response passes. GitHub issues #56–#62 contain the follow-up specifications. These are current-workspace backend diagnostics on an isolated snapshot, not deployed-production or browser-readiness results; nested timings are not additive and do not establish guaranteed savings.

The [Group Times query audit](audits/group-times-query-2026-10-17.md) implements #57 on a frozen smaller local snapshot including #56. Two alternating ten-sample blocks per condition retain complete options/report equality: options handler median 87.25→12.07 ms; report 104.92→54.30 ms. Narrowed current/previous repository reads measure 5.23/3.30 ms with unchanged 187/48 returned rows. Twenty uncached warm-browser reloads per condition at 50 ms simulated latency retain identical 144-row grid markup and measure complete grid plus two-frame readiness at 847.0→729.1 ms median. The audit records all ranges, source/data fingerprints, plans, live-scope and populated-data regressions, and remaining standards/serialization/rendering costs. These local Group Times measurements do not establish #6/#7's Individual Times or deployed-production gate.

The [Group Times export audit](audits/group-times-exports-2026-10-17.md) implements #58 on the same smaller snapshot including #57. Twenty samples per condition retain all workbook cells/styles and grouped CSV text: selected two-tab generation falls from 808.99 ms (745.98–861.77) to 379.43 ms (348.94–431.99), with one loader/category read and one selected context projection. All-group generation measures 3,786.92→3,735.01 ms, but the direction reverses between blocks; no repeatable all-group latency gain is established. Unchanged workbook styling dominates the remaining cost. Twenty uncached browser visits per condition at 50 ms latency retain all 144 rows and normal requests: complete grid plus two-frame readiness is 737.4→734.2 ms with overlapping ranges. Download and page-readiness measurements remain separate; #6/#7 and production gates are unchanged.
