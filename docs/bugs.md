# Current backlog

This file is the active user-reported bug/UX queue. It is intentionally terse and may describe desired behavior rather than the current implementation. When an item is completed, mark it `[x]` with strikethrough and add one concise sub-bullet covering root cause, fix, and touched files.

Priorities, acceptance criteria, likely files, and regression-test plans are in [`bug_plan.md`](bug_plan.md). No item is complete merely because a broader feature smoke test passes.

- [x] ~~Implement the September coach UI audit and performance priorities; relays must use the current roster with times from any season.~~
  - Wide pinned columns, ambiguous sharing/counts, custom overlays and unnecessary payload work caused the audit failures; compact mobile views, native dialogs, explicit access previews, shared meet-entry scope/context, roster replacement review and reference/compression/query changes now have SQLite/Chromium coverage (`static/`, templates, access/rosters/meets/relays/API/platform modules; [implementation and measurements](audits/coach-ui-implementation-plan.md)).
- [x] ~~Uploaded meets report completion but swimmer results are missing from the database/result views.~~
  - Cancelled/re-uploaded jobs reused parser paths, so identity lookups found no result swimmers; evidence now uses the current source, with exact database/history regression coverage and recovery of 16 approved local imports (`src/swimresults/imports/repository.py`, `tests/test_submission_api.py`).
- [x] ~~Implement release cleanup C01–C11 after source consolidation.~~
  - Divergent roster scope checks and duplicated read/frontend work caused partial mutations, fallback membership and stale requests; atomic authorization, exact selection, local search, shared query rules and repository ownership now have SQLite/Chromium regressions (`src/swimresults/athletes/`, `src/swimresults/api/`, `src/swimresults/shared/`, result handlers, `static/results.js`, active docs; details in the [release cleanup handoff](SwimResults_release_cleanup_handoff.md)).
- [ ] UI/UX breaks under CSP; identify the remaining failing interaction.
  - No violations reproduced on local Meets, Upload, saved review, Individual/Group Times or Roster; interactive review now captures CSP/page errors in Chromium, and all three agent guides document actual Alpine/CSP constraints. Awaiting a specific remaining control/page.
- [x] ~~Remove the redundant Complete/Results added summary and active-review warnings from saved upload review.~~
  - Saved snapshots reused completion UI and exit warnings; the snapshot now stays quiet and read-only while a retained durable submission can be explicitly reopened with **Update decisions** (`templates/import_upload.html`, `src/swimresults/imports/web.py`, `static/imports.js`, Flask/browser tests).
- [x] ~~Expand import and browser tests to verify persisted results and working user interactions.~~
  - Status-only acceptance missed reused-path data loss; tests now assert exact fresh-connection results/history, duplicate replay, confirmed-versus-cancelled times, disabled saved controls, legacy summaries and CSP/page errors (`tests/test_submission_api.py`, `tests/test_browser_workflows.py`, `tests/test_cleanup_workflows.py`, `tests/test_webapp.py`).
- [x] ~~Update active docs to match the diagnosed import behavior and review workflow.~~
  - References still described the removed reprocess UI and omitted artifact-path/CSP regression requirements; updated architecture, features, design, security, acceptance matrix, bug plan and synchronized agent guides.


# Finished

- [x] ~~Give Back controls fixed destinations, filter Individual Times meets from loaded results, and refresh stale open tabs after deployment.~~
  - History-based Back links looped, meet selections repeated detail queries, and old browser assets could submit incompatible mutations; explicit links, local authorized-row filtering, and a build-ID mutation gate now have Flask/Chromium coverage (`static/dynamic_pages.js`, `static/results.js`, `static/lib.js`, `src/swimresults/runtime/factory.py`, result templates and tests).

- [x] ~~Replace the parallel manual-PB table with first-class club-owned unlinked swimmer results, and make newer slower corrections authoritative.~~
  - Manual baselines were synthesized outside result facts and ranked across years by fastest time; schema 1.11.0 backfills them into explicitly manual, null-meet/source result facts, drops the old table, and shared PB/Group Times/export/relay projections now select the latest effective manual season before official/DQ supersession (`migrations/results/1.11.0+033_unlinked_manual_results.sql`, platform/results/athletes/imports/meets/transfers modules, active docs, SQLite/Flask/Chromium tests).

- [x] ~~Correct manual PBs inline, honor DQ flags everywhere, reuse saved upload choices, specialize meet results, simplify Roster actions, and add a secure app-only restart.~~
  - Manual PB editing, result-status interpretation, upload reopening, meet context, roster controls, and restart authority were inconsistent or incomplete; shared flag rules, artifact-only reopening, inline batch PB edits, participant-scoped results, compact controls, and an owner-reauthenticated self-PID restart now have SQLite and Chromium regressions (`src/swimresults/shared/`, imports/results/athletes/admin/runtime modules, templates/static files, hosting/design/security/API docs, tests).

- [x] ~~Make the current visual system explicit and give migrations meaningful 1.x.x versions.~~
  - Design rules were scattered across page-specific behavior and integer-only filenames hid migration intent; `docs/design.md` now defines the shared visual/interaction system, while semantic filenames and validated `+NNN` compatibility metadata preserve deployed ledgers (`docs/design.md`, `docs/db_schema.md`, `migrations/results/`, migration/runtime/deploy code and tests).

- [x] ~~Unify meet/roster tables and selectors, simplify entry/review controls, remove offered-event programs, and make family sharing safer.~~
  - Duplicated table/search state, persisted event programs, read-only saved imports, and synthetic 100-year expiries caused drift; shared client maintainers/styles now drive tables and searchable meet pickers, retained uploads can reopen review, entries use the full course catalog, family links use nullable Never expiry with permission-preserving preview, and schema 1.10.0 (`+032`) removes `meet_events` (`static/`, templates, access/imports/meets/platform modules, migration 1.10.0, Flask/Chromium regressions).

- [x] ~~Let coaches edit Group Times previous bests and carry them into future seasons until an official swim replaces them.~~
  - Previous Best had no durable non-meet correction model; schema 1.9.0 (`+031`) adds scoped manual PB baselines, coach-only editing, PB-only Individual Times projection, cross-season carry-forward, and equal-or-faster official supersession (`src/swimresults/results/personal_bests/`, Group/Individual Times repositories and UI, migration 1.9.0, Flask/API/Chromium tests).

- [x] ~~Use one canonical definition for season and roster lifecycle; do not expose 2026-2027 Long Course before it exists.~~
  - Consumers independently synthesized both course types for every year; `CourseSeason` now owns roster identity, labels, availability and competition windows, and roster/meet/result/export/relay surfaces omit or reject future pairs (`src/swimresults/shared/season.py`, affected domain services/repositories, Flask/Chromium tests).
- [x] ~~Move the unlinked-result review to the global Admin Console.~~
  - The owner-only report was linked from a tenant Home page; each Admin Console club row now owns the link while the tenant dashboard stays focused on coaching work (`src/swimresults/admin/members_web.py`, `templates/admin_dashboard.html`, `templates/dashboard.html`, `tests/test_shared_athletes.py`).
- [x] ~~Allow Group Times workbook/ZIP export when a season has roster entries but no results.~~
  - Export tabs were discovered only from timed result rows; they now come from the selected seasonal roster and preserve saved entry marks even with zero current-season times (`src/swimresults/results/exports/`, `tests/test_webapp.py`).
- [x] ~~Use actual pool course, not calendar course season, for Group Times previous bests.~~
  - Previous-best selection redundantly filtered SCY/SCM/LCM results by meet month; it now compares the immediately prior season by actual event course, including yards swims held during long-course months (`src/swimresults/results/groups/repository.py`, `tests/test_webapp.py`).

- [x] ~~Re-uploading 25 deleted meet files skips review and does not restore the meets.~~
  - Content deduplication reused completed jobs even when their linked import runs were deleted; the upload command now reopens those jobs unapproved with refreshed source/context, while intact imports remain deduplicated (`src/swimresults/imports/commands.py`, `src/swimresults/imports/repository.py`, 25-file API and Chromium lifecycle regressions).

- [x] ~~Meet-result review navigation breaks after processing a pane; remove unused review wiring and connections.~~
  - Navigation ignored processed panes, stale-refresh errors could escape, and heartbeat connections relied on garbage collection; shared individual actions now retain choices, reveal errors and advance safely, unused mode wiring/imports are removed, and heartbeat connections close explicitly (`static/imports.js`, import template/API/web/worker, browser and SQLite tests).

- [x] ~~Increase meet-result uploads to 100 files or 100 MB, explain rejected uploads, enforce limits in the browser and server, and throttle uploads to 5 MB/s.~~
  - Defaults were 20 files/25 MB with server-only generic failures; shared capped limits now allow 100 files/100 MB, client and server return exact reasons, ZIP expansion is rechecked, and upload request streams are paced to 5 MB/s (`src/swimresults/shared/upload_limits.py`, `src/swimresults/platform/upload_throttle.py`, runtime/import/UI code, security/design docs, service/Flask/browser/throttle tests).
- [x] ~~Multiple HY3 uploads all appear to overwrite one meet, and the review UI does not support moving safely between uploaded meets.~~
  - A global planned-meet context was rendered for every preview; multi-file reviews now keep independent meet targets, show one compact meet card at a time with progress/navigation and an elevated pinned action bar with scroll clearance, hide history throughout active reviews, and confirm unsaved exits (`src/swimresults/imports/web.py`, import template/JS/CSS/icons/dynamic navigation, Flask/browser tests).
- [x] ~~Group Times is showing Senior meets for younger groups and younger meets for Senior groups~~
  - Meet inclusion used imported event-age eligibility instead of selected-roster participation; Group Times and exports now include only meets attended by the selected current-age group, then show that meet with blanks for every group teammate (`src/swimresults/results/groups/builder.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/results/groups/repository.py`, `src/swimresults/results/exports/service.py`, exact API/export/age-up tests).
- [x] ~~Can still see 2026-2027 Long Course in a swimmer profile in Individual Times~~
  - The profile query expanded every discovered season year into both course types; it now returns only course-season pairs backed by that swimmer's results or roster memberships (`src/swimresults/athletes/repository.py`, exact Flask and browser regressions).
- [x] ~~Fix roster import; it currently says the USA Swimming ID conflicts~~
  - Matching USA Swimming IDs incorrectly rejected legitimate name changes; the ID now remains the durable match while DOB/gender conflicts are rejected and valid name/profile changes are updated (`src/swimresults/athletes/profiles/importer.py`, exact Flask and browser regressions).

- [x] ~~Editing the meet and then saving will reopen the edit meet panel~~
  - Dynamic navigation initialized Alpine against the stale query string; history now updates before initialization, successful saves clear `edit=1`, and validation failures retain it (`static/dynamic_pages.js`, `src/swimresults/meets/web.py`, browser regression tests).
- [x] ~~The season select is broken. The dropdown from top to bottom should be Long Course then Short Course. Please make a course one month before it actually starts.~~
  - Course ordering was Short-first and roster dates switched too early; shared season rules now order Long before Short and switch on March 1/August 1 (`src/swimresults/shared/season.py`, roster/spreadsheet repositories and tests).
- [x] ~~age group select should just show all possible age groups~~
  - Roster and Group Times derived options from present swimmers; coach controls now use the complete canonical list while scoped users remain restricted (`src/swimresults/shared/constants.py`, `src/swimresults/results/groups/web.py`, `src/swimresults/athletes/profiles/web.py`, roster/results templates and tests).
- [x] ~~switching between indiv and group times should not preserve filters~~
  - Cross-view links and cached components copied or retained filter state; navigation now opens the destination with clean defaults (`static/results.js`, `static/sheet.js`, browser regression tests).
- [x] ~~all seasons filter in indiv times will instantly change the current season that I am viewing~~
  - One state value controlled both roster membership and result history; separate roster/result season keys now keep All seasons scoped to results (`static/results.js`, `src/swimresults/athletes/profiles/web.py`, `src/swimresults/athletes/service.py`, browser regression tests).
- [x] ~~apparently indiv times has a season property? just add a season dropdown so i can view a specific season's roster's indiv times~~
  - The roster-season state was hidden inside the result filter; Individual Times now exposes a roster selector backed by exact seasonal membership and URL state (`templates/index.html`, `static/results.js`, `src/swimresults/athletes/profiles/web.py`, browser regression tests).
- [x] ~~allow editing the roster without archive: archive is very invasive right now and will remove all past records of teh swimmer from the club. So remove archive, instead just allow remove swimmer from roster from the current roster, so that past results will be saved~~
  - Ordinary removal moved swimmers into the owner Archive; roster actions and season edits now delete only current membership and preserve identities, other rosters, and results (`src/swimresults/athletes/rosters/service.py`, `src/swimresults/athletes/profiles/web.py`, roster UI and exact SQLite tests).
- [x] ~~swimmer entries should be automatically be filled in past meets using the hy3 files data~~
  - Reconstructed entries used today's active roster scope; result-derived entries now use the planned meet's historical season/course roster and remain deduplicated on re-import (`src/swimresults/meets/repository.py`, real HY3 regression test).
- [x] ~~edit entries find swimmer and gender filter styling broken due to csp~~
  - Controls lacked dedicated stylesheet rules and search rendered before its debounced model changed; CSS-backed controls and corrected event timing now provide working search/gender filtering without CSP violations (`templates/spreadsheet.html`, `static/sheet.css`, browser regression test).
- [x] ~~importing roster says method not allowed~~
  - The POST route existed without a usable Roster-page multipart form; coaches now get an Import roster dialog that submits to the registered route and displays the import result (`templates/roster.html`, browser regression test).
