# Historical swim achievements

An official swim is a fixed historical performance. Its recorded age, actual date, event, pool course, elapsed time and status remain unchanged as the swimmer grows older, changes rosters or sees new standards. Historical achievement uses those facts and the published edition applicable on the swim date. A source correction is an explicit data correction, separate from ordinary evaluation or presentation.

Individual Times, analysis points, Group Times result cells and Excel styling use historical achievement. Club Apply/remove settings, custom tables and live reference refreshes affect current comparisons; they cannot revoke or replace an earned rating. An undated coach-entered previous best has no historical achievement and remains a current comparison.

Analysis point titles and hover badges retain the historical rating. Horizontal standard lines and next-standard gaps use only the current applied cuts and competition-age context. There are no younger-age or historical-edition standard lines. Editable club badges are separately labeled `Current:`. Group Times reference rows and current-cut gap guidance remain comparisons; recorded-swim cells retain historical grades.

## Edition selection

`shared/historical_standards.py` owns immutable `HistoricalSwimContext` and `StandardsEdition` values. Recorded result age is authoritative; current age, championship cutoff age, DOB edits and saved roster age are not substitutes. Edition periods include `starts_on` and exclude `ends_before`, following September–August standards seasons independently of roster availability and championship qualifying windows.

USA Swimming describes motivational cuts as four-year periods, including September 1, 2020 through August 31, 2024 in its [published explanation](https://www.usaswimming.org/times/). The following edition starts September 1, 2024. Illinois editions follow their named annual season. Its [2024–2025 championship update](https://www.gomotionapp.com/team/iscwac/page/news/531859/illinois-swimming-championship-meet-updates) documents the change from age bands to single ages; historical lookup preserves the original scope.

Missing/invalid recorded age, date, edition or event cut produces no historical award. It never substitutes a newer edition, current age or the result-season selector. Disqualified or nonpositive times receive no award. API `standards_basis` includes the recorded age/date and edition provenance; `current_comparison` contains the separate live evaluation. Missing edition metadata identifies unavailable evidence.

## Archive and coverage

`resources/standards_history.json` preserves dated published cuts independently of the live database and editable club tables. It ships with the application, is read locally, and requires no result migration. Requests neither download references nor write result facts. Immutable compiled event/gender/course indexes and bounded historical-context reuse avoid repeated full-table scans.

| Editions | Source |
| --- | --- |
| National 2013–2016 | Traditional age groups in the [USA Swimming 2013 rulebook](https://www.usaswimming.org/docs/default-source/governance/governance-lsc-website/rules_policies/rulebooks/2013-rulebook.pdf); the separately published single-age table is not used |
| National 2017–2020, 2021–2024 | Publisher PDFs retained by [Potomac Valley Swimming](https://www.pvswim.org/time-standards) |
| National 2024–2028 | [USA Swimming](https://www.usaswimming.org/docs/default-source/timesdocuments/time-standards/2025/2028-motivational-standards-age-group.pdf), matching the packaged reference |
| Illinois youth 2023–2024 | Publisher table in the [SCST meet packet](https://www.gomotionapp.com/ilscs/UserFiles/Image/QuickUpload/2023-scst-speedo-fall-classic-psych-sheet-ver-1-101223_029040.pdf) |
| Illinois youth and winter/summer Senior 2024–2025 | [Illinois championship PDF](https://www.gomotionapp.com/ilslsc/UserFiles/File/Times/Time%20Standards/2025-isi-14u-champ-time-standards_041478.pdf) and companion publisher PDFs recorded with each edition |
| Illinois youth and winter/summer Senior 2025–2026 | Publisher PDFs retained by [Sage YMCA](https://www.gomotionapp.com/team/ilsyp/page/time-standards/illinois-swimming) and [Champaign County YMCA](https://www.gomotionapp.com/team/ilccyh/page/meets/time-standards2) |
| Illinois youth and winter/summer Senior 2026–2027 | Exact packaged reference cuts with their publisher URLs |

Illinois Senior editions before 2024–2025 and youth editions before 2023–2024 remain unavailable. Later editions must be added explicitly. Missing editions never authorize substituting current cuts.

Build the archive offline with `uv run python scripts/build_standards_history.py`; `--source-dir` can reuse saved publisher text. The builder rejects empty/duplicate editions and any change or removal of an existing edition. New editions append without replacing old cuts or dates. Runtime content hashes and pinned whole-edition fingerprints also detect changes to cuts, dates and provenance.

## Immutability tests

`tests/test_historical_standards.py` asserts the original age/edition regression; before/on/after September boundaries; original age scopes; missing evidence; immutable metadata and pinned archive fingerprints. Complete stored fact, source, participation and meet rows must remain exactly equal after the real birthday worker, roster changes, benchmark edits, live reference refresh, API/analysis reads and CSV/Excel rendering. Historical labels, provenance and workbook fills have separate exact assertions.

`tests/test_browser_workflows.py::test_historical_ratings_stay_fixed_while_analysis_draws_only_current_cuts` proves direct desktop and dynamic mobile behavior, visible historical ratings, current-only standard lines, unchanged stored facts and real CSP/page-error handling.
