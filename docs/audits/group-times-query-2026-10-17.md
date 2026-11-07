# Group Times query work — October 17, 2026

Implementation and proof for [#57](https://github.com/boatflyer/fmc-swim-tracker/issues/57). This is local evidence against the pending-work baseline, including #56. It does not establish deployed performance or complete #6/#7.

## Root cause and implementation

Options projected and deduplicated result/participation history to discover a few season/course keys. Report queries joined participation and display contexts before narrowing facts to the selected swimmers; previous-best display work preceded ranking.

`groups/options.py` still owns CourseSeason availability, Y/L expansion, ordering, labels and defaults. Repository discovery now accepts the effective family year, collects normalized keys from qualifying planned meets and seasonal rosters, and excludes those proven keys from result discovery. Remaining result-only keys get one `LIMIT 1` eligibility/calendar check per key, using authorized active swimmer IDs. Legacy M and S normalize to S before deduplication. No participation retains the existing actual-course fallback. Cancelled plans, archived/unavailable swimmers and calendar mismatches remain excluded from their respective branches. There is no persistent options cache or new index.

`GroupTimesSelection` holds explicit roster course, actual pool course/aliases, season, gender, coach/standards age contexts, columns and resolved authorized roster IDs. Normalization reads roster metadata once. `load_group_times_data` reads each remaining category once for that union; empty selections skip history. `project_group_times_payload` accepts same-course-season subsets, copies rows before applying the existing age helpers, and performs no history reads. `build_spreadsheet_payload` uses only normalization → load → projection. #58 can reuse this seam; this change does not integrate its export batching or implement #61's age model.

Current/previous queries first materialize facts restricted to selected IDs/course/seasons, then matching participation. Previous-best ranking keeps the original actual dates, source keys and ordering: seconds, official before manual, effective season descending, meet ID, round. Latest applicable manual effective-season selection and eligible equal-or-faster official supersession retain the original rules. Previous-best calendar course remains independent of actual pool course. Display titles resolve in one batch after current-row filtering or previous-best ranking; original participation names remain available for standards provenance. Planned entries are restricted to the loaded IDs as well as meet IDs.

## Controlled handler comparison

Frozen private local backup, schema 1.16.0 / ledger 40 (the existing pending migration applied only to this backup). Dataset: 2 clubs, 451 club-athlete relationships, 9,890 result facts, 9,202 sources, 9 rosters, 1,193 memberships and 27 planned meets. This differs from the original ticket's larger dataset and the separate 254/88 production workload. Normal signed coach authorization, live scoped aliases and private/no-store Group Times responses.

Each handler condition has two alternating blocks: before-1, after-1, before-2, after-2, ten samples per block after warmup. Source and input data are frozen; no tests or other benchmark blocks run concurrently with these measurements. Flask test-client time includes routing, authorization/connection, computation and JSON, excluding HTTP/Waitress/browser time. Warm standards/process and uncontrolled OS/SQLite caches and host scheduling. `PYTHONHASHSEED=0` is fixed: the existing standards column sorter has equal relay-event sort keys whose cross-process ordering otherwise varies. This task preserves that ordering behavior.

Source SHA-256 (`src`, `static`, `templates`, `migrations`), unchanged within both blocks:

- Before: `b40b8477118930b374dad5377a3b994aad1e2c31e98ef0d26c2177dcb7f50200`
- After: `89e33375798b8853266a4bd7e5c0eabd462c086e71cfc98995fd746b6ef84850`
- Frozen database: `86ba374c5ae3d9a659fe1ff33d78022c8f8f590eff50844d75bf5c3a89dca5ff`

Milliseconds, median (minimum–maximum), twenty samples per condition. Stages nest and must not be added.

| Work | Before | After | Returned rows / calls per report |
| --- | ---: | ---: | ---: |
| Options handler | 87.25 (85.76–96.10) | 12.07 (11.50–12.91) | 5 options / 1 |
| Options repository | 80.40 (78.84–88.04) | 5.55 (5.40–6.41) | 5 raw pairs / 1 |
| Report handler | 104.92 (102.88–157.87) | 54.30 (51.27–123.65) | 24 athletes / 1 |
| Current results | 33.49 (32.95–70.55) | 5.23 (5.09–7.18) | 187 / 1 |
| Previous bests | 26.54 (26.18–28.30) | 3.30 (3.18–4.35) | 48 / 1 |
| Roster | 0.85 (0.80–1.13) | 0.94 (0.90–8.75) | 24 / 1 |
| Planned meets | 0.19 (0.17–0.22) | 0.13 (0.13–0.20) | 9 / 1 |
| Entries | 0.13 (0.12–0.17) | 0.14 (0.14–0.19) | 0 / 1 |

Handler block medians, before→after: options 87.24→11.98 and 87.29→12.39; report 104.92→56.67 and 105.57→52.88. The improvement holds in both blocks. This dataset's five raw option keys are already proven by roster/planned branches, so it performs zero result-only participation checks. The result-only/legacy-SCM SQLite regression separately proves one indexed check per normalized candidate and live eligibility/date/visibility changes.

Complete JSON data compare equal in every request and browser visit, including exact times, metadata, columns/standards and empty cells. Options retain ordered keys `30:Y,29:L,29:Y,28:L,28:Y`, default `30:Y`. The report has 24 athletes, 22 columns and 120 meet rows. Data hashes: options `86ddcc25a3d4eae49ebe0316b937ff2fa6f318ca3223e4d02b662e40c76cd2ab`; report `817ee05d4ff9abca43cc4495808447f4424fae33e57f63b7421bebae5792645c`.

## Query-plan evidence

The [aggregate evidence](group-times-query-2026-10-17.json) retains every timed sample, expanded-statement SHA-256 values and complete `EXPLAIN QUERY PLAN` nodes. Expanded SQL is evaluated against the private connection before timing, then omitted from the artifact to avoid publishing private identifiers/values. Plans are not scan counters.

| Plan fact | Before | After |
| --- | --- | --- |
| Options history | `MATERIALIZE swimmer_meets`; participant lookup by `club_id=?`; correlated nodes 4 | No participation materialization for proven keys; candidate source lookup by `club_id=? AND swimmer_id=?`; correlated nodes 3 across discovery/helper statements |
| Current facts | `source_swimmer_lookup (club_id=?)` | `source_swimmer_lookup (club_id=? AND swimmer_id=?)` inside `selected_results` |
| Current participation | `MATERIALIZE swimmer_meets`; participant lookup by club | `MATERIALIZE selected_meets`; `meet_participants (club_id=? AND swimmer_id=? AND meet_id=?)` |
| Previous best | Broad participation and display contexts materialized before ranking; 9 correlated nodes | Selected facts/participation materialized, 3 correlated nodes, display lookup after winning rows |
| Display names | `MATERIALIZE meet_display_contexts` in current/previous fact queries | Separate batch with a small `wanted(meet_id,source_url)` values table; no display join in ranking |

Scoped UNIONs and required ordering/ranking still use temp B-trees. The speedup comes from narrower inputs and deferring display work, not eliminating every sort. Options candidate discovery still reads scoped result keys; it no longer hydrates all participation rows just to prove a key. An index migration was unnecessary: the existing source swimmer and participant keys support the selected lookups.

## Warm-browser readiness

Four sequential before/after blocks, ten reloads each after one warmup: twenty visits per condition. Each block reuses a running Waitress server (eight threads), Chromium 145.0.7632.0 browser/context, 1440 × 1000 viewport, 50 ms simulated latency, CPU rate 1 and unlimited bandwidth. HTTP cache is cleared before each measured visit and disabled; service workers blocked. OS/SQLite/standards caches and host scheduling remain uncontrolled. Linux aarch64, Python 3.12.13. Source/database fingerprints match the handler comparison.

Readiness requires complete sheet data, loading finished, all 144 result/previous-best rows in the DOM, then two animation frames. This dataset does not activate virtualization. Frames establish a visible-render readiness proxy; they do not prove every off-screen pixel painted. All complete API payloads and rendered row markup match, with hash `13133a49e656955a0c3453694243913facf84f0fd4f97d413e79bed0205ca847`. Every visit has exactly one options, standards and report request; private Group Times responses remain no-store. Zero page, request or real-CSP errors.

| Navigation readiness, ms | Before | After |
| --- | ---: | ---: |
| Complete grid DOM | 725.9 (634.2–906.6) | 612.4 (560.8–678.4) |
| Grid plus two frames | 847.0 (757.7–1,025.4) | 729.1 (671.7–831.9) |

Readiness block medians: 820.3→741.7 and 861.4→725.1 ms. The local improvement is about 118 ms / 14% overall, with every authorized row retained. No production/mobile/Individual Times budget claim follows.

## Remaining opportunities

A separate single-request cProfile diagnostic (timings inflated by instrumentation, not another benchmark condition) puts projection at 77 ms of a 96 ms payload build, versus 10 ms loading. Standards copies consume 39 ms cumulatively: 688 `copy_rows` calls / 10,498 `copy_row` calls, including custom reference rows and per-cell classification. There are 233 cell projections. API row counting and public serialization take about 14/12 ms under the profiler; these overlap caller totals. Browser long-task total medians are 285→258 ms. Standards preparation also gates the subsequent report request after options completes. These are material remaining Python/rendering/startup opportunities; this task does not restructure standards classification or duplicate #61's age rules. #58 can amortize loading across export tabs, and #62 owns separate response-pass work. No additional speculative index or options cache is justified by this profile.

## Verification and reproduction

- Real SQLite regression tests cover exact reusable subset projections, entry-only/zero-result swimmers, no SQL during repeated projections, one load per category, empty selections, future-state rejection, legacy SCM and indexed existence checks, planned cancellation, live visibility/calendar edits, empty-roster availability immediately before/on/after March 1 and August 1, transfer grants, and exact previous-best meet/round ties and actual summer dates.
- API tests prove family year pushdown, exact default/order, server override of URL filters, live link scope edits, and cross-club rejection. Linked-meet tests prove winner names remain source-scoped and ambiguous links preserve original names/dates.
- Ten selected real-CSP Chromium workflows passed (47.59 s), covering direct/dynamic/cached navigation, mobile layout, cancellation, inspector, standards styles, exports and virtualized keyboard access.
- Populated HY3 checks: 3 passed, 1 skipped, 7 deselected (8.56 s). The skip is the existing missing-qualifier-cells case, not a new exception.
- Final focused additions: 13 passed (6.35 s). Existing manual-best latest-season, equal/faster official supersession, actual-course, group participation, championship-age and export assertions passed in the focused run.
- Broader backend suite: `uv run pytest tests/ -q -k 'not real_hy3 and not browser_workflows'` — 502 passed, 79 deselected and 157 subtests passed (250.68 s). The subsequently added explicit tie fixture and strengthened shared-entry fixture also pass in the focused run above. No application source changed after either measured after block; the final fingerprint was rechecked. Python compilation and `git diff --check` pass.

Run the same harness against each frozen source using `PYTHONPATH=/path/to/source/src PYTHONHASHSEED=0`, alternating conditions:

```bash
uv run python scripts/benchmark_group_times.py \
  --database /private/frozen.sqlite --club CLUB --account-id ID --runs 10 \
  --save-expected /private/expected.json --output /tmp/group-before-1.json
uv run python scripts/benchmark_group_times_browser.py \
  --database /private/frozen.sqlite --club CLUB --account-id ID --runs 10 \
  --expected /private/expected.json --output /tmp/group-browser-before-1.json
```

Subsequent handler blocks use `--expected` instead of `--save-expected`. Both tools clone the input before app startup. Private complete response baselines stay outside the repository with mode 0600; published artifacts contain only timings, counts, plans and hashes. Neither tool changes the source or original database. No commit, deployment or production migration was performed.
