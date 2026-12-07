# Historical swim achievements

Official swim facts—recorded age, actual date, event, pool course, elapsed time and status—remain unchanged. Their displayed classification uses the championship-based age group for the course season containing the swim date. It applies the published edition valid on that date and any enabled club correction for that result season.

## Correcting standards and creating versions

Manage Club → Your standards shows each collection's applicable seasons. Global references and club collections use the same applicable-season fields and filtering. Global scope makes the reference read-only. **Copy and edit** creates a club correction with the source's range; **First season** and **Last season** are inclusive September–August result years, independent of roster course type. An empty first season includes all earlier seasons; an empty last season is open-ended. New standalone standards default to the current result season in the editor. Existing collections retain unbounded applicability in migration 42, preserving their stored cuts and settings.

**Save standard** corrects that version's cuts or range and recalculates classifications for affected swims without writing result facts. **New season version** starts a separate version; when its first season falls inside its source's range, the source closes at the preceding season in the same transaction. The editor defaults to the season after a finite source range, or a future season after an open-ended source. Applied sibling versions cannot overlap; backend validation and SQLite triggers both reject overlaps. Applying a reference does not silently disable a club correction. A correction replaces its source series only within its range; published editions remain the fallback outside it. Disabling or deleting a correction removes its effect and retains its revision history.

A saved revision records full tables, range, name, application state, actor and timestamp. The editor's bounded disclosure summarizes the revision history. Published reference data is never overwritten. An applicable club correction can change a recorded swim’s achievement. A missing date or seasonal group leaves the achievement unavailable. Undated manual previous bests use the selected comparison season and remain current comparisons.

Individual Times and analysis points share the recorded-date classifier. `standards_basis.club_versions` identifies applicable club versions and revisions alongside the published provenance. Group Times and workbook styling use the selected sheet’s applicable cuts and saved roster age groups for all cells, including Previous Bests. Individual Times exposes a separate `current_comparison`, and analysis reference lines use current applied cuts and competition age. Corrections preserve each result's recorded age even when its current comparison uses a different age.

Saving a verified birthdate correction in Edit swimmer updates the swimmer’s seasonal assignments across all seasons. A corrected assignment can change the historical grade under the original swim’s standards edition. The stored swim date, time, and recorded age are preserved.

For example, an official 1:04.00 previous best can earn AAA in Individual Times for the age group and cuts at the original swim. On a Girls 11 sheet, the same time can earn BB under the selected season’s Girls 11 cuts. The Group Times cell and Excel fill both use BB, and the time keeps its original meet and date. [Regression test](../tests/test_historical_standards.py#L280)

## Edition selection

`shared/historical_standards.py` owns immutable `HistoricalSwimContext` and `StandardsEdition` values; `shared/standard_applicability.py:StandardApplicability` owns season ranges and overlap rules. September through March uses the Short Course assignment. April through August uses the Long Course assignment. The actual pool course independently selects the event cuts. The saved seasonal group takes precedence. When no usable assignment exists, the same seasonal rules can derive a group from the swimmer’s birth date and the championship cutoffs for that season. If cutoff dates yield multiple memberships, the highest qualifying age supplies the standards group, matching the existing competition-age resolver. A later DOB correction can affect a derived group, while a saved assignment retains its original evidence. All collections and archived editions store inclusive `applies_from_season` and `applies_through_season` bounds, following September–August result seasons independently of roster availability and championship qualifying windows. Null bounds are open-ended for either scope. Runtime never infers a range from a publisher name or display season text.

Publisher evidence supplies the stored range and original age scopes when a global collection is imported. Those values are data, processed by the same season validation as club-owned standards; there are no runtime annual or four-year publisher rules.

Historical awards require a valid date, a seasonal group and an eligible positive time. A missing edition or event cut remains unavailable unless an applicable club correction supplies it. API `standards_basis` includes `recorded_age`, `swim_date`, `roster_key`, `age_group`, `group_age`, the cutoff date and kind, and the assignment source (`saved` or `derived`). The API also includes edition and correction provenance. `current_comparison` contains the separate live evaluation.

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

`tests/test_historical_standards.py` asserts the original age/edition regression; before/on/after September boundaries; original age scopes; missing evidence; immutable metadata and pinned archive fingerprints. Complete stored fact, source, participation and meet rows must remain exactly equal after the real birthday worker, roster changes, benchmark edits, live reference refresh, API/analysis reads and CSV/Excel rendering. Separate assertions cover historical labels and provenance, the spreadsheet comparison for a younger swimmer’s previous best, and its exact workbook fill.

`tests/test_browser_workflows.py::test_historical_ratings_stay_fixed_while_analysis_draws_only_current_cuts` proves direct desktop and dynamic mobile behavior, visible historical ratings, current-only standard lines, unchanged stored facts and real CSP/page-error handling.

## Storage and read cost

Migration `1.18.0+042` adds nullable inclusive season bounds to `club_standard_sets` and a club-owned `club_standard_revisions` ledger keyed by `(club_id, standard_set_id, revision)`. Existing versions receive exact baseline snapshots; old rows, facts, cuts and counts are preserved. History intentionally has no cascading foreign key to the current version, so deleting a version cannot erase its record. Immutable-history triggers reject updates and deletes. A club/series/range index supports overlap enforcement.

Readers retain the existing UUID/epoch cache identity. Each cached club snapshot compiles bounded season views and dimension-indexed correction lookups, shared by browser APIs, analysis and exports. Athlete detail batch-loads scoped assignments for the course seasons in the history. Group Times and exports use only the selected seasonal roster assignments and reuse candidate lookups by group age, gender, event, and pool course. Uncommitted writes bypass shared caching, and direct service callers bind their supplied scoped connection rather than selecting another tenant.

Historical cut lookups share entries by September–August result season, exact resolved age, gender, event, and actual pool course. The exact swim date still supplies the assignment context and is returned with the result. Season views and event lookups reuse immutable archive rows. Historical Illinois lookups project a copy only when a publisher age range needs an exact-age key.

Migration `1.19.0+043` adds matching season bounds to shared `time_standards`, backfills existing packaged ranges and rejects reversed ranges. Global and club collections expose `scope` (`global` or `club`) alongside the same bounds; club writes to global cuts, names or ranges fail with `read_only`, including attempts through application commands. Copying a global collection creates an editable club collection retaining its range.
