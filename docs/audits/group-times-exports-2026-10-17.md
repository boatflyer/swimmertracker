# Group Times export selection — October 17, 2026

Implementation and proof for [#58](https://github.com/boatflyer/fmc-swim-tracker/issues/58), using #57's shared loader. These are local pending-work measurements, not deployed-production or #6/#7 acceptance.

[Raw samples, fingerprints and residual profile](group-times-exports-2026-10-17.json) contain no private download cells or athlete identities.

## Root cause and implementation

The web adapter built a current-view payload for validation, then the export service built every gender/standards payload and every exact-age sheet specification. Only afterward did the web adapter filter requested groups and coach restrictions. A selected male 15–16 export therefore repeated unrelated history queries and standards/age work even though only two tabs reached the renderer.

`results/exports/service.py:ExportSelection` now composes the canonical normalized Group Times course season, explicit requested pairs, effective coach restrictions, authorized exact-age tabs and required standards contexts. Missing tokens retain all permitted groups. Supplied tokens are deduplicated and intersected with scope; malformed/disallowed selections with no authorized tabs return 400. Unknown formats and invalid/future course seasons fail before history loading. Existing coach/national age matching and exact tab ordering remain authoritative.

One lightweight `fetch_export_tab_specs` read now supplies names, gender, imported age and birth date for the selected seasonal roster. Tab discovery uses the existing championship helpers. Each required band is normalized against those supplied rows, avoiding another roster query. Their union calls `load_group_times_data` once, and each distinct selected gender/standards context calls `project_group_times_payload` once. Supporting swimmers in the same band preserve its shared meet set, including blank rows on an exported exact-age sibling tab. Only selected tabs build exact-age custom reference/cut rows and reach the existing XLSX/CSV renderers.

The Group Times projector resolves age metadata once per selected swimmer/context and applies it to copies of roster/current/previous rows. This is a request-local projection of the existing helpers, not another age policy or persistent cache. Exact-age worksheet labels, coach bands, standards bands, pool course and roster course remain separate. #61 still owns the birthday-age policy; #6/#7 remain independent.

Ungrouped current-view CSV still builds one normal Group Times payload. Grouped CSV and XLSX share selection/load/projection; no discarded screen payload or all-groups-build-then-filter branch remains. CSRF, live coach refresh and central family export denial remain in force. Filenames and renderers are unchanged. There is no new dependency, schema change, index, global connection or payload cache.

## Controlled comparison

Baseline source includes #57 and all existing pending work. Frozen private local SQLite backup: 2 clubs, 451 club-athlete relationships, 9,890 result facts, 9,202 sources, 9 rosters, 1,193 memberships and 27 planned meets, schema 1.16.0 / ledger 40. The existing pending migration was applied only to the private backup in the preceding audit. This is smaller than the ticket's original 14,299-fact dataset.

Normal signed coach authorization and refreshed tenant scope. Complete selected-group and all-group XLSX generation are measured separately, including rendering and serialization. One warmup precedes ten samples per endpoint per block. Two alternating before/after blocks give twenty samples per endpoint per condition. This audit's regression suites ran after the controlled timing blocks. Warm process/standards, no simulated network, OS/SQLite caches and host scheduling uncontrolled. `PYTHONHASHSEED=0` fixes the pre-existing equal-key relay column ordering across processes.

Every download is parsed rather than comparing ZIP bytes: worksheet names/order, all cell values, semantic font/fill/border/alignment/number-format/protection hashes, merged ranges, frozen panes and column dimensions match the frozen baseline. Grouped CSV ZIP member names and complete UTF-8 CSV text also match. Private complete expected downloads remain outside the repository with mode 0600; published evidence contains counts, hashes and timing samples only.

Source SHA-256 (`src`, `static`, `templates`, `migrations`), stable across both blocks:

- Before: `89e33375798b8853266a4bd7e5c0eabd462c086e71cfc98995fd746b6ef84850`
- After: `e689948ba4f7b8d3e402148c41362f908bbb14a64725d6781c9b02fecde324a8`
- Database: `86ba374c5ae3d9a659fe1ff33d78022c8f8f590eff50844d75bf5c3a89dca5ff`

Milliseconds, median (minimum–maximum), twenty samples per condition. Nested stages overlap and must not be added.

| Complete XLSX generation | Before | After |
| --- | ---: | ---: |
| Selected male 15–16, 2 tabs | 808.99 (745.98–861.77) | 379.43 (348.94–431.99) |
| All permitted groups, 24 tabs | 3,786.92 (3,686.04–4,304.18) | 3,735.01 (3,637.23–4,114.35) |
| Selected workbook renderer | 294.90 (291.89–359.31) | 295.88 (291.86–372.12) |
| All-group workbook renderer | 3,260.82 (3,210.55–3,840.29) | 3,302.46 (3,208.11–3,611.74) |
| Selected current-result reads, combined | 86.97 (84.80–132.00) | 5.10 (4.98–5.75) |
| Selected previous-best reads, combined | 34.79 (34.17–37.62) | 3.31 (3.22–3.73) |
| All-group current-result reads, combined | 86.95 (83.77–194.31) | 71.19 (69.37–125.95) |
| All-group previous-best reads, combined | 35.10 (33.91–41.62) | 20.49 (19.87–26.67) |

Selected handler block medians: 819.10→378.73 and 799.97→379.43 ms; the approximately 53% improvement holds in both blocks. All-group medians: 3,827.76→3,716.47 and 3,737.04→3,802.53 ms. The all-group change reverses sign between blocks; overlapping ranges do **not** establish a repeatable all-group latency improvement. Reduced query/build work is structurally proven, while unchanged workbook rendering dominates the all-group path.

| Work per request | Selected before | Selected after | All before | All after |
| --- | ---: | ---: | ---: | ---: |
| Discarded current-view payload | 1 | 0 | 1 | 0 |
| Additional export payload builds | 10 | 0 | 10 | 0 |
| Shared loader invocation | 0 | 1 | 0 | 1 |
| Selected context projections | — | 1 | — | 10 |
| Current / previous category reads | 11 / 11 | 1 / 1 | 11 / 11 | 1 / 1 |
| Lightweight export roster category | 1 | 1 | 1 | 1 |
| Additional group roster reads | 11 | 0 | 11 | 0 |
| Planned meet / entry categories | 11 / 11 | 1 / 1 | 11 / 11 | 1 / 1 |
| Group metadata / standards age calls | 4,772 / 4,772 | 24 / 24 | 4,772 / 4,772 | 273 / 273 |
| Exact-tab custom / cut row builds | 24 / 24 | 2 / 2 | 24 / 24 | 24 / 24 |
| Worksheets rendered | 2 | 2 | 24 | 24 |

The selected loader median is 8.75 ms (8.57–9.84), and projection 16.27 ms (15.22–70.14). All-group loading is 93.06 ms (89.96–148.54), ten projections total 236.95 ms (223.41–336.13). One roster category includes the existing scoped roster-selection helper statements plus its final roster read; no history is read there. Current/previous categories retain #57's bounded participation and batch display-title statements. No category repeats per tab. Selected/all exact output hashes are `3e36db20b0e98b08362cba28d2d178f3616248574085ee1c8ca1f45bc21eba31` / `5e61fb630ee4dd98d7c7180b6b5cb5d520ebf9fadd583f111d3a4f7db5772212`.

Remaining exact-tab custom/cut computation measures 0.71 / 0.07 ms selected (ranges 0.57–1.07 / 0.07–0.10) and 8.47 / 1.26 ms all-group (7.33–10.59 / 1.11–2.11). Context standard-cell construction remains inside the measured projections. It is no longer repeated for unrelated contexts.

A separate all-group cProfile request identifies the next material opportunity in the unchanged workbook renderer: 118,945 style assignments, 1,111,116 serializable hash calls, and 40,220 `Alignment` constructions. Under profiling overhead, rendering accounts for 14.73 seconds of a 15.72-second request; style assignment takes 10.28 seconds cumulatively, while workbook saving takes 1.13 seconds. These nested instrumented costs cannot be added or compared directly with the normal timings. Reusing complete equivalent cell styles would merit a separate rendering optimization with full workbook appearance comparisons. This issue removes redundant selection/load/projection work and leaves that rendering behavior intact.

## Uncached browser readiness

The unchanged `scripts/benchmark_group_times_browser.py` measures the Group Times grid separately from download generation. Two alternating ten-visit blocks per condition use the same frozen data/source fingerprints, a running Waitress server (eight threads), Chromium 145.0.7632.0, a 1440×1000 viewport, 50 ms simulated latency, CPU rate 1 and no bandwidth limit. One warmup per block; HTTP cache cleared and disabled on every visit, service workers blocked. Processes restart between blocks; standards/OS/SQLite caches and host scheduling remain uncontrolled.

Twenty visits per condition retain complete options/report API equality and identical 144-row rendered markup, with exactly one options, standards and report request per visit. Group Times API responses retain private/no-store policy; no page, CSP or failed-request errors occurred. Complete grid DOM plus two browser frames measures **737.4 ms (676.0–799.5) before → 734.2 ms (682.7–1,023.2) after**. DOM-only readiness is 609.5 ms (560.1–674.2) → 611.9 ms (554.3–887.8). Off-screen paint is not established by DOM/two-frame readiness. These overlapping ranges establish no grid-readiness improvement; this change targets download orchestration. Direct uncached visits and a real-dialog dynamic-navigation download regression are separate checks. No new deployed-production, mobile or Individual Times gate is claimed.

## Regression proof

`tests/test_export_selection.py` uses real SQLite and Flask downloads. It proves one shared loader/category read, no discarded screen build or repeated group roster reads, one projection for two same-band tabs, only selected cut/custom row construction, exact manual/time/DQ/entry output and common-band blank meet rows. It covers repeated/overlapping/disjoint/all selections, malformed/empty/disallowed tokens, live exact coach scope edits, CSRF, family denial, empty rosters, unknown format and invalid/future seasons. Different custom standards and combined styles on Girls 11/12 cannot leak into the neighboring tab. Existing championship boundary tests retain overlapping age-context tab membership and the original assertions.

`tests/test_browser_workflows.py::test_selected_group_exports_preserve_downloads_after_dynamic_navigation` exercises the actual dialog and clicked submitter's format action, parses selected XLSX/CSV downloads and checks exact filenames/times after dynamic navigation with page/CSP capture.

Verification on final application source:

- Broader backend suite: `uv run pytest tests/ -q -k 'not real_hy3 and not browser_workflows'` — 520 passed, 80 deselected and 157 subtests passed (269.45 s).
- New real-SQLite export selection module: 17 passed. Existing focused export/Group Times/manual-best/championship/linked-meet checks: 38 passed, 78 deselected (21.36 s).
- Nine existing Chromium workflows passed, covering direct exports, multi-age entry editing, inspector/mobile layout, all genders, cancellation, large-grid keyboard access, family scope and linked-meet download names. The final new dynamic-navigation download workflow passed (6.26 s), including both exact-age tabs and populated times.
- Populated HY3 checks: 3 passed, 1 skipped, 7 deselected (12.12 s). The skip is the existing missing-qualifier-cells case.
- Python compilation, published evidence consistency checks and `git diff --check` pass. The final application fingerprint matches both measured after blocks. No commit, deployment or production migration was performed.

## Reproduction

Use the same script and private frozen input against each frozen source, alternating conditions:

```bash
PYTHONHASHSEED=0 PYTHONPATH=/path/to/frozen/src \
uv run python scripts/benchmark_group_times_exports.py \
  --database /private/frozen.sqlite --club CLUB --account-id ID --runs 10 \
  --save-expected /private/export-expected.json --output /tmp/export-before-1.json
```

Subsequent blocks use `--expected` instead of `--save-expected`. The tool always backs up the input before app startup. Normalized workbook/CSV comparison happens outside the timed handler. Source fingerprints are checked before/after each block. The all-group CSV comparison explicitly requests every coach band because absent CSV group tokens intentionally select the current-view CSV path.
