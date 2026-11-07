# Historical bug-fix plan

This document preserves historical repair plans and acceptance criteria. Current backlog and completion status are tracked in [GitHub Issues](https://github.com/boatflyer/fmc-swim-tracker/issues); `docs/feature_test_matrix.md` names the regression proofs. Treat the delivery order and execution notes below as historical context.

## P0 — One display name for a linked meet

Implemented in schema 1.15.1 / ledger 39 and verified on the migrated local database. The production mismatch came from linking a HY3 whose B1 header says 2026 FMC Red, White, Blue Intersquad to existing planned meet 11, FMC Time Trial. The filename matched the header but did not supply the parsed title. No later saved rename was found in available audits.

The scoped `meet_display_contexts` view resolves coach-owned titles per imported ID/source, and `shared/meet_context.py:MeetContext` carries one Group Times key/metadata. Timed, entry-only and blank rows now agree across results/options, analysis, Group Times/inspector, XLSX and CSV/ZIP. HY3/re-import preserves the planned title; raw participation names, actual swim dates, facts and source-based standards rules remain intact. Ambiguous historical links retain imported result names without duplication or changes to existing link/deletion contracts.

Migration `1.15.1+039_linked_meet_display.sql` adds the lookup index and corrects only verified FMC meet 11 if its original title/date and exact linked participation evidence still match. A private production snapshot rehearsal changed exactly one meet's name/timestamp, preserved 44 other table fingerprints, verified 254 Group Times rows and a 24-tab workbook, and passed integrity/FK/idempotency checks. The normal offline deployment applies this guarded repair before restarting the matching source release.

Proofs: `tests/test_linked_meets.py` exercises actual HY3 upload/confirmation, coach rename, same-header re-import, a differently named later import, exact result/entry/blank rows, source/club scope, ambiguous links, preserved standards and downloaded XLSX/current-view CSV/CSV ZIP. `tests/test_browser_workflows.py::test_linked_meet_rename_updates_results_analysis_and_downloads_with_csp` verifies user rename, dynamic/cached and direct results, analysis and the normal workbook download under real CSP. The [original investigation and plan](audits/linked-meet-plan-2026-10-13.md) is historical.

## Club branding, invitations and family preview

Preset themes, manager-owned club codes/signup domains, and personal Profile/Email/Password settings now share the settings workspace. New email confirmation is independent of signup domains; credential revisions revoke stale sessions and pending links. Account identity/permissions remain stable.

Implemented in Manage: canonical display name, owned short name/logo/theme, preset theme local preview, revisioned Save and Reset appearance. Reset keeps the display name. Coach/family navigation uses saved identity and readable accents; standards colors remain independent. Settings actions retain the browser document through the existing navigator. Invitations support arbitrary email domains, seven-day email-bound one-time signup, full verified coach access, cancellation and send-failure invalidation. Family previews retain original identity while enforcing live family permissions and offer Return to coach. Close-control shape now follows its context instead of the X glyph.

Proofs and the ledger 36→current-head preservation test are listed in `docs/feature_test_matrix.md`. These changes are local until deployed; deployment must apply migrations through ledger 38 offline.

## September 6 import and review follow-up

- Bind persisted identity evidence to the active source path when cancelled uploads reuse parser artifacts. Prove exact committed results/history after cancel, replacement upload, confirmation and duplicate delivery.
- Keep saved review read-only, remove its redundant completion banner and reprocess button, and avoid unsaved-work prompts on exit. Preserve the separate post-confirmation summary and legacy aggregate review.
- Exercise review interactions and dynamic navigation under the real CSP, capturing policy violations and JavaScript errors. Unspecified UI failures remain open until reproduced.
- Recover only affected approved imports, using a private backup and rehearsed application; preserve deleted/unselected work and other-club data.

## Follow-up reports completed on 2026-08-15 and 2026-08-16

### P1 — Group Times meets must follow selected-group participation

Expected outcome:

- A meet appears for a selected gender/age group only when at least one swimmer in that selected roster group swam at the meet.
- Once included, the meet appears for every swimmer in the group; non-participants have blank cells.
- Event-age labels cannot leak a Senior meet into a younger group or a younger meet into a Senior group.
- A swimmer who aged up brings their earlier meet into their current group, not their former current-age group.
- Workbook exact-age tabs share the same meet set for their combined standards group.

Regression proof:

- `tests/test_webapp.py::WebAppTests::test_spreadsheet_meets_follow_group_participation_not_event_age_labels`
- `tests/test_webapp.py::WebAppTests::test_aged_up_swimmer_brings_past_meet_into_current_group_only`
- `tests/test_webapp.py::WebAppTests::test_spreadsheet_and_workbook_keep_a_meet_when_a_selected_group_swimmer_participated`
- `tests/test_spreadsheet_service.py::SpreadsheetServiceTests::test_one_group_participant_makes_a_meet_visible_to_every_group_swimmer`

Touched implementation: `src/swimresults/results/groups/builder.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/results/groups/repository.py`, `src/swimresults/results/exports/service.py`.

### P0 — Roster import must accept a legitimate name update for the same USA Swimming ID

Expected outcome:

- Exact USA Swimming ID selects the existing swimmer.
- A changed first or last name with the same DOB and gender updates that swimmer and reports one updated profile.
- A changed DOB or gender for the same USA Swimming ID remains a blocking identity conflict.
- The browser returns to Roster with the updated name and no conflict banner.

Regression proof:

- `tests/test_webapp.py::WebAppTests::test_roster_import_updates_name_for_same_usa_id_without_conflict`
- `tests/test_browser_workflows.py::test_roster_page_upload_posts_to_registered_import_route`

Touched implementation: `src/swimresults/athletes/profiles/importer.py`.

### P1 — Individual Times must not invent a future course season

Expected outcome:

- A swimmer-profile season option exists only when that swimmer has a result or roster membership for the exact season/course pair.
- A Short Course membership does not manufacture a Long Course option for the same school year.
- Options remain ordered by descending season, with Long before Short only when both exact pairs exist.

Regression proof:

- `tests/test_webapp.py::WebAppTests::test_swimmer_profile_lists_only_course_seasons_with_results_or_membership`
- `tests/test_browser_workflows.py::test_individual_times_filters_entry_gender_and_upload_navigation`

Touched implementation: `src/swimresults/athletes/repository.py`.

The sections below preserve the acceptance contracts used for earlier backlog reports, now migrated to GitHub Issues. Completion is recorded on the corresponding issue; a nearby page-level smoke test is not treated as proof unless it asserts the reported end result.

Each completed fix began with the named regression test. The test reproduced the reported symptom before implementation and now passes only when the user's end result is correct.

## Priority model

| Priority | Meaning |
| --- | --- |
| P0 | Blocks a core workflow or risks incorrect roster/result data |
| P1 | Produces incorrect state, filtering, or season behavior in a primary workflow |
| P2 | Causes a contained interaction or presentation failure with a workable alternative |

## Recommended delivery order

1. Roster import request method
2. Remove swimmers from only the current roster
3. Reconstruct historical meet entries from imported results
4. Separate Individual Times roster season from result-history season
5. Correct course-season ordering and early availability
6. Reset filters when switching Individual Times and Group Times
7. Always expose the canonical age-group choices
8. Repair meet-entry filter styling under CSP
9. Keep the meet editor closed after a successful save

Items 4 and 5 form one implementation area, but both original reports retain separate acceptance criteria below.

## P0 — Core workflow and data correctness

### 1. Roster import returns “method not allowed”

Backlog item: “importing roster says method not allowed”

Expected outcome:

- From the active Roster page, a coach can choose a valid CSV or XLSX file and submit it once.
- The browser sends the request to the registered club-scoped `POST /roster/import` route.
- The user returns to Roster with a visible import summary, and the imported swimmer appears in the selected roster.
- Invalid files return an inline validation message, not HTTP 405.

Pinpoint regression test:

- Add `test_roster_page_upload_posts_to_the_registered_import_route` to a browser regression module.
- Use the actual file input and submit control rather than posting directly with the Flask client.
- Assert the request method and path, the absence of a 405 response, the import summary, and the swimmer's visible roster row.

Likely files:

- `templates/roster.html`
- `static/roster.js`
- `static/dynamic_pages.js`
- `src/swimresults/athletes/profiles/web.py`
- `src/swimresults/athletes/rosters/file.py`
- `src/swimresults/athletes/profiles/importer.py`

Size: S–M

### 2. Remove a swimmer from the current roster without archiving identity/history

Backlog item: “allow editing the roster without archive…”

Expected outcome:

- “Remove from roster” removes membership only from the roster currently being viewed.
- The swimmer identity, USA Swimming ID, results, meets, and memberships in other course seasons remain unchanged.
- The swimmer no longer appears in views scoped to the removed roster.
- Re-adding the swimmer to that roster does not require owner-only archive restoration.
- The existing Archive feature is not used for ordinary seasonal roster editing.

Pinpoint regression tests:

- Add `test_remove_swimmer_changes_only_the_selected_roster_membership` using real SQLite and Flask.
- Seed one swimmer into two course-season rosters with historical results, remove them from one roster through the UI route, then assert exact membership and history counts.
- Add `test_removed_swimmer_can_be_readded_without_owner_restore` for the user-visible re-add flow.
- Add a browser assertion that ordinary roster actions say “Remove from roster,” not “Move to Archive.”

Likely files:

- `src/swimresults/athletes/profiles/web.py`
- `src/swimresults/athletes/repository.py`
- `src/swimresults/athletes/rosters/service.py`
- `src/swimresults/athletes/rosters/repository.py`
- `src/swimresults/shared/roster_scope.py`
- `templates/roster.html`
- `static/roster.js`

Size: L

### 3. Populate past-meet entries from HY3 result data

Backlog item: “swimmer entries should be automatically be filled in past meets using the hy3 files data”

Expected outcome:

- After importing results and linking them to a planned meet, every imported individual swimmer/event combination appears as an entered event in that meet's entry workspace.
- Existing manually saved entries are retained and merged without duplication.
- Swimmers or events excluded during import are not added.
- Re-importing the same source is idempotent.

Pinpoint regression tests:

- Add `test_linked_hy3_import_populates_the_past_meet_entry_grid` using a real HY3 fixture, planned meet, import confirmation, and the meet-entry API response.
- Assert exact swimmer IDs and event keys, not only an entry count.
- Add `test_reimport_does_not_duplicate_reconstructed_entries`.

Likely files:

- `src/swimresults/imports/application.py`
- `src/swimresults/imports/service.py`
- `src/swimresults/imports/web.py`
- `src/swimresults/imports/repository.py`
- `src/swimresults/meets/service.py`
- `src/swimresults/meets/repository.py`
- `src/swimresults/results/groups/service.py`

Size: L

## P1 — Incorrect season and filter state

### 4. Individual Times must expose an explicit roster-season selector

Backlog item: “apparently indiv times has a season property? just add a season dropdown so i can view a specific season's roster's indiv times”

Expected outcome:

- The Individual Times roster sidebar has a clearly labeled season/course-roster selector before a swimmer is selected.
- Selecting a roster season changes the swimmer list to that exact `team_rosters` membership.
- The selection is represented in the URL and survives opening a swimmer within that roster.
- A missing roster produces an intentional empty state rather than falling back silently to another season.

Pinpoint regression test:

- Add `test_individual_times_roster_selector_changes_the_visible_membership` in Playwright.
- Seed different swimmers in Short and Long Course rosters, select each option, and assert the names swap exactly.
- Assert the selected roster key in the URL and API request.

Likely files:

- `templates/index.html`
- `static/results.js`
- `src/swimresults/athletes/profiles/web.py`
- `src/swimresults/athletes/service.py`
- `src/swimresults/athletes/repository.py`
- `src/swimresults/shared/roster_scope.py`

Size: M–L

### 5. “All seasons” must not change the roster being viewed

Backlog item: “all seasons filter in indiv times will instantly change the current season that I am viewing”

Expected outcome:

- Roster season and result-history season are separate state values.
- Choosing “All seasons” in a selected swimmer's result-history filter expands that swimmer's results only.
- The visible roster, selected swimmer, roster-season selector, and URL roster key remain unchanged.

Pinpoint regression test:

- Add `test_all_result_seasons_does_not_change_the_selected_roster`.
- Select a historical roster and swimmer, choose “All seasons,” then assert the roster members and roster key are unchanged while results from multiple seasons appear.

Likely files:

- `templates/index.html`
- `static/results.js`
- `src/swimresults/athletes/profiles/web.py`
- `src/swimresults/athletes/service.py`

Dependency: implement with item 4 so one state model does not replace another.

Size: M

### 6. Course-season options must be Long Course then Short Course and appear one month early

Backlog item: “The season select is broken. The dropdown from top to bottom should be Long Course then Short Course. Please make a course one month before it actually starts.”

Expected outcome:

- Within the same season year, Long Course appears before Short Course in every shared season selector.
- Long Course becomes selectable on March 1 for its April start.
- Short Course becomes selectable on August 1 for its September start.
- The ordering and availability rules are shared by Roster, Meets, Individual Times, and Group Times rather than reimplemented per page.

Pinpoint regression tests:

- Replace tests that currently assert Short-before-Long ordering.
- Add date-boundary cases for the day before and the day of March 1 and August 1.
- Add one rendered-select test asserting exact option order and labels.

Likely files:

- `src/swimresults/shared/season.py`
- `src/swimresults/athletes/rosters/service.py`
- `src/swimresults/meets/web.py`
- `src/swimresults/results/groups/web.py`
- `src/swimresults/athletes/service.py`
- `templates/planned_meets.html`
- `templates/roster.html`

Size: M

### 7. Switching between Individual Times and Group Times must reset filters

Backlog item: “switching between indiv and group times should not preserve filters”

Expected outcome:

- Opening Group Times from Individual Times starts Group Times at its normal default/empty filter state.
- Returning to Individual Times starts its normal roster/filter state rather than copying gender, age, season, meet, swimmer, or event filters from Group Times.
- Page caching may remain, but cached components must receive a reset instruction on cross-view navigation.

Pinpoint regression test:

- Replace the current cross-view persistence assertion with `test_switching_team_result_views_resets_page_filters`.
- Set non-default filters on each view, switch tabs in both directions, and assert every relevant control's exact reset value and URL parameters.

Likely files:

- `static/team_results.js`
- `static/results.js`
- `static/sheet.js`
- `templates/index.html`
- `templates/spreadsheet.html`

Size: M

### 8. Age-group selectors must show the complete canonical list

Backlog item: “age group select should just show all possible age groups”

Expected outcome:

- Coach-facing age-group controls display the full canonical list even when no current swimmer or result exists in a group.
- Ordering and labels are identical across Roster, Individual Times, Group Times, meet-entry filters, Family Access, and coach scopes.
- A deliberately scoped coach or family link still sees only its permitted group where security requires restriction.

Pinpoint regression tests:

- Add a shared expected-list assertion against every coach-facing rendered control and the spreadsheet options API.
- Seed data for only one age group and verify the other canonical groups are still offered.
- Keep a separate scoped-user assertion proving restrictions are not widened.

Likely files:

- `src/swimresults/shared/constants.py`
- `src/swimresults/results/groups/web.py`
- `templates/index.html`
- `templates/spreadsheet.html`
- `templates/roster.html`
- `templates/share_links.html`
- `templates/club_manage.html`

Size: M

## P2 — Contained interaction and presentation regressions

### 9. Meet-entry search and gender controls must retain styling under CSP

Backlog item: “edit entries find swimmer and gender filter styling broken due to csp”

Expected outcome:

- Entering meet-edit mode shows a usable Find swimmer input and gender filter at desktop and mobile widths.
- No `securitypolicyviolation` event is raised while opening or using the controls.
- Required layout comes from stylesheet classes, not inline `style`, dynamically generated style attributes, or blocked inline handlers.

Pinpoint regression test:

- Add `test_meet_entry_filters_have_computed_layout_without_csp_violations` in Playwright.
- Capture CSP violations, open real meet-entry mode, type a swimmer name, switch gender, and assert the filtered rows.
- Assert computed visibility, dimensions, alignment, and stylesheet-backed class names for both controls.

Likely files:

- `templates/spreadsheet.html`
- `static/sheet.js`
- `static/sheet.css`
- `static/app.css`
- `src/swimresults/shared/web_security.py`

Size: S–M

### 10. Saving meet edits must close the editor and clear edit intent

Backlog item: “Editing the meet and then saving will reopen the edit meet panel”

Expected outcome:

- Opening a meet through `?edit=1` opens the editor once.
- After a valid save, the updated meet details and success message appear with the dialog closed.
- The browser URL no longer contains `edit=1`; refreshing or navigating back to the saved detail page does not reopen the dialog.
- Validation errors keep the editor open and show the error, because the save did not succeed.

Pinpoint regression tests:

- Add `test_successful_meet_edit_clears_edit_query_and_keeps_dialog_closed` in Playwright.
- Enter through the list action, modify a visible field, submit, assert persisted text, closed dialog, clean URL, and closed state after reload.
- Add a separate invalid-date case proving errors intentionally reopen the editor.

Likely files:

- `static/meets.js`
- `static/dynamic_pages.js`
- `src/swimresults/meets/web.py`
- `templates/planned_meet_detail.html`

Size: S

## Execution rules

- Work one backlog item at a time; do not bundle unrelated fixes behind one broad test.
- Add the precise regression first and confirm it fails for the reported symptom.
- Run the focused regression while implementing, then the relevant domain/browser file.
- Run the full suite once after a priority group is complete.
- Do not mark an item complete because a page loads, an API returns 200, or a row count is nonzero.
- Assert exact visible state, URL state, persisted records, and preserved records required by the report.
- When complete, record a concise root-cause/fix/touched-files note and concrete regression evidence on the corresponding GitHub issue, then close it as completed.

## Suggested batches

| Batch | Items | Exit condition |
| --- | --- | --- |
| A — unblock and protect data | 1–3 | Roster import works in-browser; roster removal preserves all history; linked HY3 results create exact meet entries |
| B — correct season state | 4–6 | Individual Times has separate roster/result seasons; shared course ordering and early availability pass date boundaries |
| C — correct filters | 7–8 | Cross-view filters reset; canonical age groups appear everywhere allowed |
| D — interaction polish | 9–10 | Entry controls work without CSP violations; successful meet save never reopens the editor |
