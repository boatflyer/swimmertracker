# Cross-page request compute audit — 2026-10-17

This audit investigates unnecessary backend work beyond Individual Times on dashboard, Group Times, standards, relay, meet and export requests. It does not profile every application workflow or the frontend. It records baseline evidence and follow-up scope; it does not implement performance fixes. GitHub Issues is the backlog.

## Method and limits

- Current local workspace, including pending #7 changes; this is not a measurement of the deployed production build.
- Application source SHA-256: `4beca06c8b062b7e4f27e6e4e706aead53f1a59d1b8f7cb074dc8f04f3cd430d` (`src`, `static`, `templates`). The harness verifies it remains unchanged during measurement.
- Private SQLite backup, schema 1.16.0 / ledger 40; 2 clubs, 894 club-athlete relationships, 14,299 result facts, 14,302 sources, 12 rosters, 1,805 roster memberships, 48 planned meets and 53 meet/source links. These are aggregate counts across the shared database.
- Normal coach authorization for one club. Group Times uses season 29 / Y / male / 15–16 (largest selected season/course: 4,656 official scoped results). Relay uses Y / male / 15–16 / 200 medley. The selected meet has three source links. Export requests only male 15–16 and returns two single-age worksheets.
- Five timed Flask test-client requests after one warmup for each endpoint; warm process/standards and uncontrolled OS cache. No HTTP browser cache, network latency, rendering or user-visible readiness is measured. Times include lightweight Python instrumentation.
- Stage timings nest and overlap; do not add them or treat them as guaranteed savings. Response decode includes the small signed-session JSON decode as well as the API response hook. The standards ETag serialization uses the standard-library JSON encoder and is outside the Flask encoder timer.
- API data is compared against the warmup response on every measured request. HTML and workbook content are not compared by this profiling harness. Source data and response bodies are never written to the report. Workbook sheet count is checked from its ZIP metadata.
- Reproduce with `uv run python scripts/profile_request_compute.py --database <private-snapshot> --club <slug> --account-id <authorized-coach-id> --runs 5 --output <aggregate-report.json>`. The script backs up the supplied database before opening the app. `--only` accepts request names from the table below.

## Baseline

| Request | Median (ms) | Min–max (ms) | Response bytes, uncompressed |
| --- | ---: | ---: | ---: |
| `dashboard` | 19.22 | 18.89–19.94 | 1,565 |
| `group_options` | 96.93 | 95.64–102.86 | 713 |
| `group_results` | 120.91 | 119.42–155.98 | 292,886 |
| `relays` | 106.18 | 105.11–106.39 | 8,750 |
| `standards` | 65.45 | 64.04–100.32 | 517,345 |
| `meets` | 14.85 | 13.32–24.95 | 9,137 |
| `entry_sheet` | 127.53 | 125.88–137.00 | 53,835 |
| `meet_page` | 127.59 | 126.98–128.02 | 20,347 |
| `selected_export` | 1537.82 | 1488.90–1736.05 | 24,303 |


## Findings

1. **Shared request setup:** `platform/database.py:connect_results_db` installs all temporary scoped aliases and write triggers on every tenant connection, including read-only requests. On the dashboard, connection setup is 10.10 ms including 8.48 ms for namespace installation; on the meet-list endpoint it is 10.35 ms out of 14.85 ms total. This is not simply locating the club or opening a SQLite file. Keep request-local connections and live isolation checks.

2. **Group Times options and data:** `results/groups/repository.py:fetch_spreadsheet_season_courses` takes 83.51 ms (82.15–87.62) to return five raw season/course pairs. The full options endpoint returns 713 bytes in 96.93 ms. Its SQL joins result/participation history, applies eligibility and calendar rules, and unions planned meets/rosters on each call. Group Times current rows take 36.35 ms for 216 rows, previous bests 28.07 ms for 50 rows. Query-plan analysis must guide changes; options still need SCM history, empty rosters, planned meets, date availability, and live family/club scope.

3. **Selected export does work for unselected tabs:** `results/groups/web.py:spreadsheet_current_view_export` builds the current UI payload, then `results/exports/service.py:build_export_sheets` builds all gender/age sheets before filtering requested and authorized groups. A male 15–16 export returns two worksheets but takes 1,537.82 ms: 11 nested export payload builds plus the initial payload, 12 current-result and 12 previous-best queries (438.21 and 314.59 ms total), and 4,975 calls each to group metadata and standards age. The nested export payload builds take 1,013.83 ms. This is evidence of excessive work, not a claim that all export time is removable.

4. **Meet entry/history retrieval:** `meets/repository.py:list_meet_entry_swimmers` takes 51.43 ms for 294 roster rows; `list_planned_meet_result_entries` takes 57.35 ms for five linked event entries. Both traverse linked results. The former uses per-swimmer correlated existence checks. Full entry-sheet API: 127.53 ms; meet page: 127.59 ms. Deletion-impact calculation is only 0.43 ms here, so the measured priority is linked entry retrieval. Preserve live scope, linked-source identity and real meet-date age rules.

5. **Relay retrieval:** `results/relays/repository.py:fetch_relay_rows` takes 90.64 ms for 51 rows out of a 106.18 ms handler; the bounded medley solver takes 0.59 ms. The query combines manual/official history and performs ranking and display joins. Inspect its actual plan before deciding predicate placement or indexes. Preserve latest applicable manual-best rules, exact pool course, eligibility and stable tie handling. Keep top four candidates per stroke and at most 256 assignments.

6. **Age metadata reuse and season invariant:** Group Times calls both `group_metadata` and `standards_age_for_contexts` 294 times for only 27 distinct exact input tuples (0.70 + 0.61 ms). Export repeats both 4,975 times for 278 tuples (13.94 + 10.35 ms). Relay metadata is 51 calls / 19 tuples / 0.15 ms. This duplicate work is measurable but does not explain most endpoint time. The user subsequently clarified the invariant: current numeric age refreshes on birthdays at 00:00 fixed UTC−05:00, while seasonal group membership remains fixed using the existing season/championship rule. Saved `team_roster_members.eligibility_age` is historical/enrollment evidence and must not be assumed to encode that group assignment. Individual Times displays only age group and needs no birthday-only refresh. Preserve recorded swim and actual competition-context ages. #61 now specifies separate daily-age and saved season-group projections; the earlier interpretation that numeric roster age stays frozen is superseded.

7. **API response passes:** `api/http.py:api_response` decodes an already serialized successful JSON response just to inspect its envelope. Standards returns 517,345 bytes in 65.45 ms; Flask JSON decode takes 5.53 ms, public masking 11.80 ms and Flask encode 7.96 ms. The decode stage includes session decoding. `api/query_service.py` also recursively counts a masked copy, and standards ETag hashing serializes data again in `api/dispatcher.py`. Remove proven redundant success-response passes while retaining masking, row limits, envelope/error contracts, request IDs and cache validators. Do not claim all serialization is avoidable. Conditional-304 work needs separate measurement.

No browser/main-thread performance conclusions follow from these handler measurements. #6/#7 remain open; the Individual Times completion gate is unchanged.

## Follow-up issues

- [#56: Reduce shared tenant connection setup work on read-only requests](https://github.com/boatflyer/fmc-swim-tracker/issues/56)
- [#57: Reduce result-history work in Group Times options and report queries](https://github.com/boatflyer/fmc-swim-tracker/issues/57)
- [#58: Build only requested and authorized Group Times export sheets](https://github.com/boatflyer/fmc-swim-tracker/issues/58)
- [#59: Reduce repeated linked-result work when loading meet entries and meet pages](https://github.com/boatflyer/fmc-swim-tracker/issues/59)
- [#60: Reduce relay result retrieval cost while preserving the bounded solver](https://github.com/boatflyer/fmc-swim-tracker/issues/60)
- [#61: Refresh current ages at midnight UTC-5 and persist seasonal age groups](https://github.com/boatflyer/fmc-swim-tracker/issues/61)
- [#62: Avoid redundant successful API JSON parsing and repeated serialization passes](https://github.com/boatflyer/fmc-swim-tracker/issues/62)


## Specification follow-up — October 17, 2026

Issues #56–#62 now contain implementation plans, interfaces, regression checks and delivery requirements. #58 consumes #57's shared Group Times data loader. #61 owns birthday-age refresh and persistent season-group assignments; the other report specs consume the corresponding canonical representation.

Additional read-only `EXPLAIN QUERY PLAN` inspection on a private snapshot found `swimmer_meets` materialization in options, previous-best and relay queries; previous-best and relay also materialize `meet_display_contexts`. Relay has candidate `SCAN r` nodes and several sort/UNION temporary structures. The two meet entry plans have correlated subqueries but no explicit `SCAN` nodes; the specs therefore do not claim a full database scan per swimmer. Plan nodes describe execution structure, not measured row visits or guaranteed savings. No application fix or new browser performance result is established by this specification work.
