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

## Individual Times browser rendering — November 27, 2026

New result rows parse together in a detached template. The render reuses badge CSS for matching appearances and preserves existing keyed rows. The meet filter initializes on first open and uses keyed native checkboxes. The roster starts with 24 cards and then yields between frames. Desktop batches build up to 96 cards within a four-millisecond construction budget. Mobile batches keep the 24-card cap.

Each build ran ten visits on the same private ledger-43 snapshot with a reused browser and Waitress server. Browser HTTP cache was cleared and disabled between visits. Desktop used 1440×1000 at 50 ms simulated latency. Mobile used 390×844 at 80 ms simulated latency, four-times CPU throttling and 1.6 Mbps downstream. Both kept all 284 swimmers and all 82 swims, and matched the complete API responses and rendered result markup, including appearance and tooltips. Full roster readiness measures DOM completion plus two frames.

| Browser measure | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Desktop full-result reload paint | 425.3 (409.0–468.0) | 410.1 (397.1–467.3) |
| Desktop full-roster DOM on reload | 520.1 (505.6–567.8) | 459.9 (445.6–516.9) |
| Mobile full-result reload paint | 1,646.0 (1,578.7–1,673.6) | 1,610.9 (1,583.3–1,656.6) |
| Mobile full-roster DOM on reload | 1,829.3 (1,758.3–1,866.0) | 1,784.9 (1,759.8–1,827.5) |

From the later athlete API response finishing to all results in the DOM, median time fell from 40.9 to 29.3 ms on desktop and from 228.1 to 181.1 ms on mobile. A separate first-open probe measured the meet filter after page readiness (six baseline and ten final visits). The desktop median fell from 31.1 to 21.7 ms and the throttled mobile median was 63.4 to 60.7 ms. In that same probe, full-result paint after selecting another swimmer improved from 153.1 to 143.1 ms on desktop and from 546.3 to 480.0 ms on mobile. Mobile selection timing starts at the swimmer tap after returning to the roster.

The next comparison used the same snapshot, desktop and mobile settings, and ten visits per build. Mobile result cards now defer off-screen layout while keeping all results in the DOM. The complete API responses and rendered result markup matched on both layouts.

| Mobile measure | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Direct load to results ready | 1,663.3 (1,623.7–1,787.6) | 1,443.0 (1,412.2–1,527.2) |
| Swimmer tap to results ready | 495.2 (464.9–640.6) | 297.3 (278.6–334.3) |
| Full-roster DOM on direct load | 1,843.0 | 1,624.8 |

Two frames after all mobile result nodes entered the DOM took a median of 324.8 ms before the change and 107.9 ms after. The desktop table does not use this card rule. Its direct-load control ran at 484.9 ms before and 411.1 ms after, and the earlier desktop baseline measured in this round was 451.5 ms. The desktop variation cannot be attributed to the mobile optimization. Twelve focused Chromium tests passed, including keyboard focus on the final off-screen swim with exactly two athlete API requests on direct load.

A subsequent desktop-only comparison used the same 284 swimmers and 82 results, a running Chromium browser and Waitress server, and a cleared and disabled HTTP cache at 1440×1000 with 50 ms simulated latency. The unchanged app measured 407.7 ms (395.1–430.9) over ten direct loads. In one traced visit Chrome spent about 44 ms laying out the table and the rest of the page and 25 ms painting after all result rows reached the DOM.

| Desktop prototype | Visits | Direct-load median (range), ms |
| --- | ---: | ---: |
| Start the benchmark's two data requests at HTML discovery | 8 | 391.9 (383.3–400.0) |
| Prepare detached result rows while roster validation runs | 12 | 398.8 (385.7–414.2) |
| Combine detached rows, asset scheduling and pane layout changes | 10 | 397.3 (379.3–424.0) |
| Let the browser skip off-screen desktop table cells | 7 | 437.3 (431.6–475.7) |

Every run matched the complete API responses and result markup. The off-screen-cell prototype also changed the initial scroll height. The data-preload probe used the fixed benchmark URL to estimate the benefit of an earlier start. The running application kept its existing desktop rendering and request handling.

## API response preparation — November 28, 2026

The public response walk now recurses only into dictionaries, lists, and tuples. Private-key redaction, nested row limits, and container copies still apply. Time classification reads its existing request-local standards candidates directly. Consumers that use the public candidate function in a request still receive independent rows and appearance data.

On the same 284-swimmer and 82-result payloads, the CPU time of the public response walk fell from 1.76 to 1.28 ms for the roster and from 2.56 to 1.91 ms for swimmer detail. These are medians of 11 alternating batches of 48 iterations per build. Isolated Flask request wall-time medians were 63.0 versus 62.1 ms for roster and 36.1 versus 35.2 ms for detail. Concurrent request measurements stayed within the variation between baseline runs.

An alternating comparison used the same running Chromium browser, two Waitress servers with the same database snapshot, and a cleared and disabled HTTP cache. It retained 11 visits per build after removing the first visit to each server as warmup. Both builds returned the same full API responses and result markup.

| Browser measure | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Desktop direct load, 50 ms simulated latency | 427.3 (396.3–457.9) | 429.4 (402.7–442.1) |
| Desktop swimmer switch | 142.6 (126.4–144.9) | 142.7 (125.9–177.6) |
| Mobile direct load, 80 ms simulated latency and 4× CPU throttling | 1,437.6 (1,406.8–1,495.8) | 1,438.7 (1,410.2–1,456.8) |
| Mobile swimmer switch | 281.6 (279.1–328.3) | 282.6 (276.7–295.4) |

The browser timings did not establish a change in visible readiness. Two browser-side variants made desktop load faster in sequential runs but also raised mobile reload times. The retained build includes the server changes above.

Verification passed 196 backend tests, 135 subtests, and 23 focused Chromium tests. Two spreadsheet age-tab assertions failed identically on the baseline and the retained build.

## JavaScript build experiment — November 28, 2026

Temporary builds used esbuild 0.25.12 with `--minify --target=esnext` on the first-party scripts. One build kept the existing script boundaries. Another combined the six shared workspace scripts in execution order and kept the page scripts separate. Alpine stayed at the same version and contents. The original, minified, and bundled pages loaded 10, 10, and 5 JavaScript resources respectively. Their estimated gzip JavaScript bodies were 50,711, 42,774, and 40,592 bytes using the server's compression threshold and level.

The browser and server processes stayed running within each build's sample. HTTP caching was cleared and disabled between visits. Desktop simulated 50 ms latency. Mobile simulated 80 ms latency, four-times CPU throttling, and 1.6 Mbps download. The first block used eight visits per build and the second reversed the build order with six visits per build. Builds within each block used identical database hashes. The two blocks matched the same complete 284-swimmer roster, 82 results, and rendered result markup.

| Full-result reload | Original median (range), ms | Minified median (range), ms | Bundled median (range), ms |
| --- | ---: | ---: | ---: |
| Desktop, first block | 411.2 (395.6–446.0) | 402.6 (395.2–463.4) | 645.0 (489.1–777.3) |
| Desktop, reversed block | 413.9 (397.7–432.0) | 413.9 (406.0–447.4) | 395.2 (349.1–441.6) |
| Mobile, first block | 1,439.2 (1,420.5–1,452.6) | 1,346.6 (1,335.6–1,706.3) | 1,440.6 (1,292.2–1,582.5) |
| Mobile, reversed block | 1,454.0 (1,422.0–1,532.3) | 1,330.6 (1,320.2–1,354.3) | 1,305.1 (1,287.8–1,334.8) |

Minification reduced mobile reload medians by 6.4% and 8.5%. The desktop minification ranges overlapped, and the bundling results varied across blocks. Six Chromium tests passed on the minified build, including dynamic navigation, analysis, and Group Times. Both transformations were confined to the experiment.

## Desktop startup experiment — November 30, 2026

A second experiment bundled the six workspace scripts together and bundled Individual Times with Analysis. The Family Access script and Alpine kept separate asset URLs. This let Group Times and Individual Times reuse their already-loaded Family Access script in either direction. The page went from ten initial JavaScript resources to four. Estimated gzip JavaScript bodies fell from 50,711 to 40,015 bytes.

Alternating visits used one running Chromium browser and warmed local servers with HTTP caching cleared and disabled between visits. Desktop used an HTTP/2 TLS loopback proxy and 50 ms simulated latency at 1440×1000. Mobile used the original HTTP/1.1 harness at 390×844, 80 ms latency, four-times CPU throttling, and 1.6 Mbps downstream. All responses and rendered result markup matched for the same 284 swimmers and 82 results. The benchmark required two athlete API reads per direct load and one per swimmer switch, each with `no-store`.

| Browser measure | Visits per build | Before median (range), ms | Bundled median (range), ms |
| --- | ---: | ---: | ---: |
| Desktop full-result reload paint | 8 | 396.8 (388.2–415.2) | 362.6 (332.7–405.0) |
| Desktop full-roster DOM on reload | 8 | 444.3 | 411.0 |
| Mobile full-result reload paint | 6 | 1,442.2 (1,421.6–1,459.0) | 1,297.2 (1,288.1–1,352.6) |
| Mobile full-roster DOM on reload | 6 | 1,620.1 | 1,484.2 |

Swimmer switching measured 143 ms on both desktop builds and 282 ms on both mobile builds after rounding. In an earlier, more aggressive three-script trial over HTTP/2, the full-result median was 347.0 ms against 403.1 ms for its control. That trial also compiled Family Access into the Individual Times bundle, so a different entry path could load the shared script again. Adding athlete fetch preloads to that trial reached 339.2 ms on desktop but reduced the mobile gain in the HTTP/1.1 block. The preload URLs were specific to the benchmark link.

Twelve focused Chromium tests passed against the four-script prototype with the real response CSP. They covered direct and dynamic navigation, cancellation, responsive resizing, Analysis, scoped family views, keyboard access, and confirmed that either direction between Individual and Group Times reused the Family Access asset. Application asset delivery still uses the original source scripts.

## Roster eligibility and desktop table — December 1, 2026

The shared SQL predicate now accepts results with null flags immediately. Non-null flags use the same uppercase, space removal, and delimited `DQ` check. The full roster query went from 44.21 to 35.32 ms of thread CPU. The boys 15–16 filter went from 4.57 to 3.83 ms and the girls filter from 23.00 to 18.74 ms. These are medians from ten timed alternating comparisons on the local ledger-43 snapshot with identical roster rows and counts.

Fourteen timed Flask test-client requests per variant returned identical data for the full and filtered rosters, swimmer detail, personal bests, Group Times options and results, and Relay Builder. Median full-roster handler CPU went from 61.59 to 52.97 ms. The other medians were within 1.2 ms of the controls.

The browser comparison used three warmed local builds of the same four-script prototype, a running Chromium browser, disabled and cleared HTTP caching, and alternating visit order. Desktop used local HTTP/2 and 50 ms simulated latency. Mobile retained the 80 ms, four-times CPU and 1.6 Mbps settings. Every visit retained the 284 swimmers, 82 results, identical result markup, and the same two or one private API reads.

| Full results ready | Bundled control median (range), ms | Faster SQL median (range), ms | Synchronous table visibility trial median (range), ms |
| --- | ---: | ---: | ---: |
| Desktop reload, nine visits per build | 359.5 (343.9–370.7) | 360.1 (326.7–379.3) | 353.3 (329.5–382.7) |
| Desktop swimmer switch | 143.4 (125.3–163.4) | 142.8 (126.6–160.7) | 139.1 (126.4–162.8) |
| Mobile reload, six visits per build | 1,321.6 (1,278.5–1,358.3) | 1,300.6 (1,294.4–1,320.9) | 1,312.9 (1,296.2–1,354.3) |
| Mobile swimmer switch | 289.0 (278.9–297.3) | 294.3 (277.7–306.2) | 295.2 (279.8–306.8) |

The later athlete API response finished at 228.2 ms in the desktop control and 213.5 ms with faster SQL. Full-result readiness did not move with that response. The visibility trial reduced the time after the first animation-frame sample of the complete result DOM while pushing that sample later. Its full-result readiness ranges overlapped the control, so only the SQL change was retained. The retained change passed 52 backend and 10 Chromium tests.

## Medley relay solver — November 28, 2026

The solver calculates each candidate's projected split once, then keeps the three fastest legal assignments with `heapq.nsmallest`. Each stroke keeps its existing top-four limit. Candidate order, floating-point addition order, tie order and partial lineups are preserved. The solver produced identical output on four snapshot rosters and 600 generated rosters.

In 11 alternating batches of 175 solver calls on a private snapshot, the two Short Course 15–16 groups fell from 0.43–0.47 ms to 0.13–0.14 ms of CPU per call. A synthetic roster with 256 legal assignments fell from 0.63 to 0.15 ms. The incomplete-lineup control held at 0.014 ms. This measures the solver. Two SQL experiments that selected fastest times before joining meet details produced identical API data but slowed relay retrieval, so the application kept the existing SQL.

## Standards cache and report reads — November 27, 2026

The reference event catalog retains event keys. Group Times, Individual Times and Analysis read shared immutable cuts and copy only returned appearance data. The standards API projects its response directly from the shared cuts. Cold compilation has separate locks from cache hits, and the published archive is loaded once when first needed.

Separate eight-thread Waitress processes served the same private ledger-43 snapshot to an external authenticated HTTP client with gzip. Each build ran twice. The workload starts eight cold swimmer-detail requests together, then reads 60 swimmers plus the roster, Analysis, Group Times and standards. All 73 complete API response bodies matched for every run with a fixed Python hash seed. Each endpoint timing is the median of the two run medians, with 11 timed requests per run.

| Server measure | Before | After |
| --- | ---: | ---: |
| Resident memory after the request sweep | 113.8 MiB (113.5–114.0) | 109.0 MiB (108.1–109.8) |
| Eight cold detail requests | 0.74 s | 0.63 s |
| Mixed request sweep | 2.69 s | 2.40 s |
| Group Times response | 57.9 ms | 46.1 ms |
| Individual Times detail response | 42.4 ms | 39.1 ms |
| Analysis response | 42.9 ms | 39.7 ms |
| Standards response | 45.6 ms | 40.0 ms |

Ten Chromium visits per build used a reused browser and server at 50 ms simulated latency with browser HTTP cache cleared and disabled. The complete 284-swimmer roster and 82 swims matched. Full-result paint was 415.5 ms (411.0–443.8) before and 426.2 ms (410.0–488.7) afterward. Full-roster DOM was 511.6 ms (509.5–543.5) before and 526.0 ms (509.8–588.5) afterward. Both ranges overlap.

## Web server resident memory — November 26, 2026

Separate local Waitress processes, each with eight threads, used copies of the same private ledger-43 database. An external client used normal authenticated HTTP and negotiated gzip. The sequence was a health check, eight simultaneous cold Individual Times requests, a sweep of 60 athletes plus the roster, dashboard, Group Times and standards APIs, then 12 committed standards edits followed by reads. RSS and PSS came from Linux `smaps_rollup` after each phase settled. The workload excludes import subprocesses. Response data matched across the full sequence with the same Python hash seed.

| Phase | Before RSS / PSS | After RSS / PSS |
| --- | ---: | ---: |
| Startup | 69.8 / 59.7 MiB | 71.2 / 61.1 MiB |
| After first concurrent detail requests | 158.1 / 148.0 MiB | 102.6 / 92.4 MiB |
| After normal request sweep | 158.1 / 148.0 MiB | 110.3 / 100.1 MiB |
| After 12 edits and reads | 257.4 / 247.0 MiB | 121.6 / 111.2 MiB |

The first eight requests compiled eight copies of the same standards snapshot before the change and one afterward. The burst completed in 4.97 seconds before and 0.72 seconds afterward. The edit sequence left 13 snapshots in the old cache and one in the new cache. In-flight reads keep their consistent older snapshot. A temporary trial with just the cache synchronization and eviction changes measured 116.8 MiB RSS after the normal sweep. Reusing immutable text within the compiled reference and archive brought that to 110.3 MiB.

Ten local Chromium visits per build reused the browser and server at 50 ms simulated latency with HTTP cache cleared and disabled. The complete 284-swimmer roster and all 82 selected swims matched. Full-result paint measured 442.4 ms (422.1–464.8) before and 426.9 ms (408.9–458.8) afterward. Full-roster DOM measured 542.4 ms (521.9–560.8) before and 524.7 ms (503.7–558.5) afterward.

## Individual Times standards memory — November 26, 2026

The Individual Times detail endpoint was exercised for 60 authorized swimmers with 3,163 returned swims from the same private ledger-43 snapshot. Each process warmed the archive with one detail request before the sweep. All complete API responses matched and retained `private, no-store`.

| Server measure | Before | After |
| --- | ---: | ---: |
| New Python memory retained after the sweep and garbage collection | 9.41 MiB | 3.96 MiB |
| Peak new traced Python memory during the sweep | 10.68 MiB | 5.26 MiB |
| CPU for the 60 requests, median of two untraced sweeps | 2.63 s | 2.43 s |
| Historical lookup entries in each previously saturated cache | 1,024 | 758 |

The memory run measures incremental Python allocations with `tracemalloc`, after archive warmup. Historical lookups use the September–August result season and reuse immutable published cut rows. Cache bounds, club corrections and exact swim dates in response provenance are preserved.

In two alternating batches of 10 warm Chromium visits per build, the 284-swimmer roster and all 82 selected swims had identical complete API data. Desktop viewport was 1440×1000, with browser HTTP cache cleared and disabled between visits, 50 ms simulated latency, and no CPU throttle. Full-result reload paint measured 436.4 ms (416.0–488.1) before and 443.3 ms (411.3–481.0) after. Full-roster DOM measured 535.9 ms (511.0–586.3) before and 541.4 ms (511.1–580.7) after. The ranges overlap. The improvement was in server memory and CPU across the multi-swimmer sweep.

## Scoped Individual Times reads — November 25, 2026

Swimmer detail and its meet and season options now restrict participation to the selected swimmer before joining the club-scoped view. The all-swims query skips the personal-best window. The roster query lets SQLite inline the one-use result selection while retaining all three counts. A SQLite regression adds 500 unrelated participation rows and verifies identical detail data and bounded query work.

Two batches of 12 visits per build reversed the order of the builds across batches. Chromium 145 ran desktop at 1440×1000 with 50 ms simulated network latency, no CPU throttle, and a reused browser and app server. HTTP caching was cleared and disabled between visits. OS and SQLite caches were retained. Both builds returned identical complete API data for all 284 roster swimmers and all 82 selected swims on a private ledger-43 snapshot. These timings measure local readiness and server handlers.

| Metric | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Full-result reload paint | 442.2 (423.5–509.0) | 426.4 (410.4–473.9) |
| Full-roster DOM on reload | 538.3 (522.1–608.5) | 524.9 (506.7–573.6) |
| Full-result paint after selection | 160.2 (157.5–190.7) | 159.0 (142.9–256.7) |
| Isolated roster handler | 68.6 (65.3–125.1) | 63.8 (62.5–66.6) |
| Isolated detail handler | 54.5 (51.2–56.9) | 41.0 (38.1–42.6) |
| Concurrent detail handler | 87.7 (78.0–136.4) | 65.3 (59.2–72.8) |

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
