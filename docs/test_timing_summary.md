# Test timing snapshot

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
