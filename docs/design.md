# Product Design Working Document

Status: active design brainstorm
Last updated: 2026-08-03

Implementation note: the first workflow revamp is now reflected in the app: Home recommends one next task, Meets owns attendance and result follow-up, import is contextual, and Team Results groups Swimmers, Group Times, and Relay Builder. The remaining sections describe follow-up opportunities rather than an unimplemented page plan.

This document contains the current design direction. Superseded navigation alternatives, page-by-page redesign plans, and old decision notes have been removed.

## Design goal

SwimTracker should help a coach finish a meet and help a family understand a swimmer.

The interface should organize around those jobs:

- A coach prepares a meet, adds results, resolves only the exceptions, reviews performance, and shares useful results.
- A parent opens a shared link and immediately understands how the swimmer or group did.

The app should not make either person learn the database structure before seeing value.

## First-glance review

This review is based on the live public entry screens and the available authenticated coach screenshots.

### What is immediately confusing

- The coach navigation exposes too many separate concepts: Team Results, Meets, Groups, Import, Links, Manage, and More. A coach's actual job is not to visit all of these destinations independently.
- Meets and Import are presented as siblings even though they are usually two stages of one job. The coach must decide whether to start with the schedule or the file.
- The dashboard uses category labels, numbered cards, and code-like icons such as CAL, GRP, and HY3. These add visual noise without helping the coach choose an action.
- The import screen leads with technical details: file mode, meet connection, swimmer rows, individual results, USA Swimming IDs, source teams, and a large decision table. The coach needs to know whether the meet was recognized and what needs attention.
- Results, Group Times, and Relay Builder open to large blank areas with several required selectors. The app asks for configuration before showing value.
- Family Sharing appears as a management table of links. That is useful for administration, but it is not the natural action of sharing a swimmer's results.
- The public entry point is a club-selection table, followed by a formal coach sign-in/signup flow. It works, but it feels like an access gateway rather than an introduction to the product.

These are design observations, not claims about task completion. The next prototype should validate them with one or two real coaches.

## Core model: the meet owns the workflow

The primary unit of coach work should be a meet.

Plan → Add results → Review exceptions → Use and share results

A meet contains:

- the date and basic details;
- the swimmers attending;
- the imported results;
- the small number of identity decisions that need a coach;
- the resulting swimmer and team views;
- links shared with families.

Import is an action inside a meet, not a primary destination.

## Recommended coach navigation

Use four primary destinations:

- **Home** — the next task, recent activity, and quick search.
- **Meets** — upcoming and past meets, each with its own workspace.
- **Team Results** — Swimmers, Group Times, and Relay Builder together.
- **More** — Family Sharing, Club Admin, and Quick Tour.

Do not expose Import, Groups, or Links as equal top-level destinations.

- If group setup remains a feature, place it inside Team Results or meet preparation.
- If a coach starts with a file from Home, route them into the same meet workspace after identifying or creating the meet.
- Family Sharing should be available from a swimmer/group result and as a secondary destination under More.

## The meet workspace

Opening a meet should keep the coach in one context from preparation through results. Show four stages:

1. **Plan** — add the meet, choose swimmers, and mark attendance.
2. **Add results** — upload the meet results file from this meet.
3. **Review** — resolve only the swimmers that need a decision.
4. **Use results** — open swimmer results, group times, relay options, or sharing.

The unfinished stage is expanded and owns the primary button. Completed stages remain visible as compact progress and can be reopened.

| Meet state | Coach-facing message | Primary action |
| --- | --- | --- |
| Needs a roster | Choose who is going to this meet. | Set the roster |
| Ready for the meet | The roster is ready. | Open the meet |
| Results need review | A few swimmers need your help. | Review swimmers |
| Results ready | Results are ready to use and share. | View results |

Possible layout:

~~~text
Spring Invite
May 12 · FMC Swim

Plan        Add results        Review        Results
────●──────────○────────────────○────────────○

Next step
Choose the swimmers attending this meet.

[Set the roster]

Roster                         24 swimmers
Results                        Not added yet
~~~

The same page changes its next step as the meet progresses. The coach should not have to remember which page handles planning and which page handles importing.

## Results import inside the meet

When the coach starts from a meet:

- Use the action **Add results to this meet**.
- Carry the meet context into the upload flow.
- Do not show a Connect results to selector.
- Do not make HY3 the headline. Supporting copy can say “Upload the meet results file (HY3).”
- After the file is read, show the useful outcome: “Spring Invite found. 42 swimmers recognized. 3 need your attention.”
- Show an exception list, not every source row.
- Let the coach confirm a match, add a new swimmer, or skip a swimmer only when the app is unsure.
- Finish with “Spring Invite is ready” and links to View results, Review the meet, and Share results.

When the coach starts from Home:

1. Upload the file.
2. Identify the meet name and date.
3. If there is a likely existing meet, offer it first.
4. Otherwise offer Create a new meet.
5. Continue into the same meet workspace.

Technical information such as file mode, USA Swimming IDs, source team codes, and match reasons can remain behind Details. It should not compete with the main action.

## Team Results

Team Results should be one workspace with three closely related views:

- **Swimmers** — find one swimmer and understand their history.
- **Group Times** — compare a group across events and meets.
- **Relay Builder** — build a lineup from the same group context.

The views should share the selected season, group, course, and other useful context when it is safe to do so. Do not silently invent a selection; offer a remembered view, a clear starting suggestion, or a useful recent context.

A first visit should not feel like an empty database:

- Swimmers should lead with Find a swimmer and recently viewed swimmers.
- Group Times should explain what the sheet is for and offer a saved or recent view.
- Relay Builder should begin with a group and show the recommended lineup before alternates and advanced controls.
- If configuration is required, explain why and show the smallest useful set of choices.

## Family experience

A family link should open directly to the shared swimmer or group, not to a coaching database.

The first screen should answer:

- What was the latest meet?
- How many swims were there?
- Which times improved?
- What are the current best times?
- Is the swimmer close to or past an important standard?

Use plain-language explanations such as:

- Regional qualifying time — 0.54 seconds faster than the cut.
- 0.82 seconds away from the Regional cut.

Do not show coach navigation, roster filters, source-file language, or sharing controls in the family experience.

## Copy and hierarchy

The small-text problem is mostly a hierarchy problem. Several labels are quiet and semantically weak, so they add density without helping anyone decide what to do.

### Remove decorative labels

Remove or demote:

- dashboard card numbers such as 01, 02, and 03;
- code-like icons such as CAL, GRP, HY3, PB, GRID, LINK, and ADM;
- repeated category labels such as Plan, Results, Team, and Share & manage;
- tiny all-uppercase labels for ordinary nouns.

If an icon remains, it should reinforce the action rather than encode an abbreviation.

### Use one clear copy pattern

Most task surfaces should have:

1. a goal-oriented title;
2. one sentence explaining what will happen;
3. one primary verb-and-object action;
4. optional technical details behind Details.

If a coach must read text to complete the task, it is not secondary information and should not be styled as tiny muted metadata. Keep small text for dates, counts, and genuinely optional detail.

### Wording audit

| Current wording | Better direction |
| --- | --- |
| Season Meets | Meets |
| Import Meet Results | Add results |
| Review Files | Continue |
| Connect results to | Remove when a meet is already open |
| Confirm and Import | Add results |
| Review swimmer matches | Check swimmers |
| External or school meet | Some swimmers need review |
| Leave out for now | Skip this swimmer |
| Create a new club profile | Add as a new swimmer |
| Import Summary | Spring Invite is ready |
| Matched rows / New profiles / Left out | Swimmers added / New swimmers / Not included |
| Most recent 50 | Recent imports |

The app can still expose technical details when a coach opens Details. They should not define the first glance.

## Home

Home should answer:

> What is the next thing I need to finish?

A simple coach home could show:

- **Next up:** Spring Invite — Set the roster.
- **Recent:** Spring Invite — Results ready.
- **Quick actions:** Plan a meet, Find a swimmer, Add results.

The dashboard should feel like a work queue, not a grid of categorized product features. Remove the carousel, category filters, card indices, and abbreviated icons unless testing proves they help.

## Visual baseline

Keep the warm paper-and-ink visual identity and readable tables. Improve the reading order:

- one obvious primary action per surface;
- stronger distinction between page title, context, action, and detail;
- no important instruction in low-contrast tiny text;
- meaningful empty states with an action or recent context;
- clear states such as Roster ready, Needs review, and Results ready;
- mobile layouts that work without horizontal scrolling;
- 44px minimum touch targets for primary mobile controls;
- color never carries the only meaning of a standard or qualification.

## Prototype sequence

Prototype in this order:

1. Meet workspace: Plan → Add results → Review → Results.
2. Home with one next task and a small set of quick actions.
3. Team Results with shared context and useful starting states.
4. Family swimmer overview from a shared link.
5. A copy and hierarchy pass across the remaining pages.

Do not begin with a site-wide CSS rewrite. Validate the structure, labels, and task flow first.

## Open questions

- Should a file started from Home automatically create a meet when no match is found, or ask for confirmation?
- Is the default family share one swimmer, one group, or both depending on where sharing starts?
- Should Team Results use tabs, or should Swimmers remain the default with Group Times and Relay Builder as contextual actions?
- Which meet states and next actions do coaches actually recognize without explanation?

## Success test

A coach can open the app, identify the next task for an upcoming or recent meet, and complete it without deciding whether to use Meets or Import.

A parent can open a shared link and explain how the swimmer did at the latest meet within 15 seconds.

## Next iteration: roster, attendance, and meet entries

These changes simplify the coach workflow around three primary objects: swimmers, meets, and meet entries. The roster becomes a first-class area, a meet owns attendance and entries, and the spreadsheet becomes the working surface for both historical results and upcoming meet planning.

### 1. Remove content folds from primary workflows

Primary information and actions should not be hidden inside expandable `<details>` sections. Coaches should be able to scan a page without opening several panels first.

#### Meets list

- Replace the folded "Create a meet" form with a visible `Create meet` button in the upper-right corner.
- Keep the list of meets visible immediately below the page heading.
- Keep search and season/status filters visible when they are added; do not place them in an accordion.

#### Meet workspace

- Show the meet name, date, course, location, status, attendance count, and results status without requiring a click.
- Remove the folded "Meet details" and "Delete meet" sections.
- Move infrequent actions such as edit, duplicate, add/correct results, and delete into the meet's three-dot action menu.
- Keep the next primary task visible. For example, `Set attendance`, `Edit entries`, or `Add results` should remain a normal button when it is the logical next step.

#### Import and other pages

- Do not use folds for a required decision, error, warning, or next step.
- File metadata and automatic import decisions can be presented as normal sections, a filterable activity list, or an optional side panel. They should not interrupt the import result summary.
- Navigation menus may still behave like menus. The rule applies to page content, not to every disclosure control in the application.

Acceptance criteria:

- A coach can understand a meet's state and reach its next action without opening a disclosure panel.
- Destructive actions are available but visually separated from routine actions.
- Removing folds does not make long technical import details dominate the page.

### 2. Create an independent Roster page

Add `Roster` as a primary coach destination. The revised coach navigation becomes `Home`, `Meets`, `Roster`, `Team Results`, and `More`. Roster is the source of truth for swimmer identity and should not be buried under club management or tied to a particular meet.

The page should show one row per swimmer with:

- preferred/display name and legal name where they differ;
- gender, date of birth, current age, and coach-facing age band;
- USA Swimming ID when known;
- group assignments, if present;
- source/status such as `Complete`, `Created from results`, or `Needs identity review`;
- a direct link to that swimmer's individual results page.

#### Ways swimmers enter the roster

1. **From a results file**
   - A HY3 results import continues creating swimmer profiles when no safe match exists.
   - Newly created profiles appear on the roster immediately.
   - The import summary links each created or matched swimmer to their individual results page.
   - Result-created profiles without a USA Swimming ID are marked for review, but remain usable for attendance and entries.

2. **Manual creation**
   - `Add swimmer` opens a small form for first name, last name, preferred name, gender, and date of birth.
   - USA Swimming ID is optional.
   - The swimmer can be matched later when a roster or results file supplies an ID.
   - The application should warn about likely duplicates before saving, using exact USA Swimming ID and strong name/date-of-birth matches. It must not auto-merge on fuzzy name similarity alone.

3. **Roster file import**
   - Move the existing CSV/XLSX roster import from Manage to the Roster page.
   - Show a preview with rows that will be created, updated, skipped, or sent to identity review.
   - Preserve the existing safe matching order: USA Swimming ID first, then a unique normalized identity match.
   - Provide a downloadable error report when individual rows cannot be imported.

#### Identity resolution

A swimmer without an ID is not a temporary record that must later be replaced. It is a real profile that can gain an ID or alias when a later file establishes the match.

Recommended identity actions:

- `Review identity` for a likely duplicate;
- `Attach USA Swimming ID` when there is no conflict;
- `Merge profiles` only from a confirmation screen that shows both profiles and affected results;
- retain an audit record of the merge so it can be diagnosed later.

The existing swimmer/profile model can remain the base. Add explicit source/review metadata only if it cannot be derived reliably from the current identity records.

Acceptance criteria:

- A swimmer can be created manually without a USA Swimming ID.
- A later roster or HY3 import can attach that swimmer's ID without creating a duplicate.
- Every roster row links to the swimmer's result history.
- A coach can import a roster without navigating to Manage.
- Ambiguous matches are reviewable and are never silently merged.

### 3. Make `Create meet` a two-path action

Replace the standalone HY3 upload item in More with a split `Create meet` action at the top-right of the Meets page.

The two choices are:

1. **Plan a meet**
   - Opens the normal meet form for name, date, course, location, and optional notes.
   - Continues into the new meet workspace, where the coach sets attendance and entries.

2. **Create from results file**
   - Opens a results-file upload in a create-meet context.
   - Reads the meet name, date, course, and location from the file when available.
   - Shows a confirmation screen before creating the meet and importing results.
   - If a likely matching meet already exists, asks the coach to attach the results to that meet instead of creating a duplicate.
   - Finishes in the meet workspace with a clear import summary.

Uploading a results file from an existing meet remains available as `Add results` or `Correct results` in that meet's actions. The old upload URL may remain for deep links, but it should no longer be a top-level navigation destination after the new flow is stable.

Acceptance criteria:

- Both creation paths start from the Meets page.
- A file-derived meet is confirmed before database writes are finalized.
- Duplicate meet candidates are presented before a second meet is created.
- Refreshing or returning to the confirmation step does not duplicate an import.

### 4. Shelve Relay Builder without deleting it

Restore Team Results to the simpler two-view switch:

- `Individual Times`
- `Group Times`

Move Relay Builder to More and label it as an experimental or legacy tool. Keep its route, solver limits, and existing tests intact, but do not spend this iteration integrating it into the shared Team Results context or redesigning it.

This is a navigation and priority change, not a destructive removal. It lets the roster, attendance, and entry workflow settle before relay planning is reconsidered.

Acceptance criteria:

- Team Results presents only the two core views.
- Relay Builder remains reachable from More for coaches who still use it.
- Existing relay calculations and the top-four-candidates-per-stroke limit are unchanged.

### 5. Introduce a consistent three-dot action-menu system

Three-dot menus should hold contextual secondary actions. They should not become a generic place to hide every button.

#### Recommended placements and actions

**Meet card or meet row**

- Edit details
- Duplicate meet
- Add or correct results
- Delete meet

**Meet workspace heading**

- Edit meet
- Duplicate meet
- Add or correct results
- Delete meet

**Roster swimmer row**

- View individual results
- Edit swimmer
- Review or merge identity
- Archive/remove from active roster, if roster status is added

**Spreadsheet toolbar**

- Keep `Edit entries` and `Export` visible because they are primary spreadsheet tasks.
- Use the menu for secondary actions such as reset layout, copy a share link, or open the related meet.

#### Interaction rules

- Each menu is attached to one clearly named object.
- The button has an accessible label such as `More actions for Jane Smith`.
- It works with mouse, touch, and keyboard; Escape and clicking outside close it.
- Focus returns to the trigger after closing.
- Destructive actions are separated and require confirmation naming the affected object.
- Menus must not contain the only route to the page's primary next action.

Implement one reusable Alpine component and one shared Jinja partial so menus do not acquire slightly different behavior on every page. A native popover can be used if browser support for the project's target devices is confirmed; otherwise use the shared Alpine component.

Acceptance criteria:

- Meet and swimmer actions use the same interaction pattern.
- Menus are keyboard accessible and usable on a phone-sized screen.
- Delete is never adjacent to an unconfirmed routine action.

### 6. Replace "Add swimmers" with a full-roster attendance page

The attendance surface inside a meet should show the full club roster in a single list. A coach should not first add swimmers to the meet and then edit their attendance in a separate table.

Each swimmer row should contain:

- swimmer name;
- gender and coach-facing age band;
- optional group name;
- a simple `Yes` / `No` attendance control.

Filters should include:

- name search;
- gender;
- age band: `9 & under`, `10`, `11`, `12`, `13`, `14`, `15–16`, `17–18`;
- swimmer group when groups exist;
- attendance state.

Recommended behavior:

- Treat swimmers without an attending record as `No` in the new interface.
- Selecting `Yes` upserts an attending record.
- Selecting `No` removes that attending record or stores `not_attending`, depending on whether an explicit historical no-response is needed. Use one representation consistently in the service layer.
- Existing `undecided` rows display as `No` and can be normalized during migration or the first save.
- Show a live count such as `18 attending`.
- Provide bulk `Mark filtered Yes` and `Mark filtered No` actions with confirmation.
- Use a sticky save bar if changes are batched. If each toggle saves immediately, show per-row failure recovery and a clear saved state.

This page should be one column on small screens. Desktop can use a denser row, but it should remain a list rather than splitting swimmers into separate "available" and "attending" panels.

Acceptance criteria:

- Every active roster swimmer can be found without an add-to-meet step.
- Attendance has only Yes and No in the coach interface.
- Filters can be combined and bulk actions apply only to the filtered swimmers.
- Attendance counts and the spreadsheet's availability state stay in sync.

### 7. Add the new coach-facing age bands and Illinois senior standards

Use these age choices anywhere a coach filters or organizes swimmers:

- `9 & under`
- `10`
- `11`
- `12`
- `13`
- `14`
- `15–16`
- `17–18`

The swimmer's age must continue to be calculated for the relevant meet date when a meet is selected. A general roster view can use the configured season age or current date, but it must label which date basis is being used.

#### Keep two age concepts separate

The new choices are coaching/filter bands. They are not a replacement for the age groups used by every standards source.

- Add a `coach_age_band_for_age()` helper for roster, attendance, permissions, and spreadsheet filtering.
- Keep the existing national motivational-standard mapping for `10 & under`, `11–12`, `13–14`, `15–16`, and `17–18`.
- Standards lookup should map the swimmer's numeric age to the grouping required by the selected standards source, rather than reusing a UI filter label.

This avoids making an 11-year-old stop receiving the correct 11–12 national standard merely because the coach selected an exact-age filter.

#### Illinois senior standards

Add the official Illinois Swimming senior standards that apply to ages 15–18. Before loading values:

- identify the official current-season source document;
- confirm whether the source uses one `15–18` group or different senior groupings;
- confirm course, gender, event, and meet-level labels;
- store the source season and URL/document reference with the imported standard set;
- add validation tests for representative events and boundary ages 14, 15, and 18.

Do not infer or hand-enter cut times from memory. The standards loader and `illinois_age_label()` should be extended only after the official grouping is confirmed.

Changing age-band strings also affects saved share scopes and coach permissions. Existing scopes using `10 & under`, `11–12`, or `13–14` need an explicit migration to the equivalent new bands rather than being silently ignored.

Acceptance criteria:

- Roster, attendance, and spreadsheet filters use the new bands consistently.
- National standards continue using their source-defined groups.
- Illinois standards appear for eligible 15–18 swimmers using verified source data.
- Existing age-scoped coach and share access is preserved after migration.

### 8. Allow scheduled-meet event entry editing in the Spreadsheet

The Spreadsheet should support two related modes:

1. **Results mode** for historical best times and standards.
2. **Scheduled meet mode** for attendance and event entries for one planned meet.

When a scheduled meet is selected, rows are swimmers and columns are the events offered at that meet.

#### Proposed data model

Add tenant-scoped tables similar to:

`planned_meet_events`

- planned meet ID;
- canonical event key;
- distance, stroke, course, and relay flag;
- display/sort order.

`planned_meet_entries`

- planned meet ID;
- swimmer ID;
- canonical event key;
- entry status, initially `entered` or absent;
- optional seed time and notes for future use;
- updated timestamp and updating coach.

Use the application's existing canonical event naming instead of introducing spreadsheet-only event strings. Register both tables with the tenant namespace shim and add their tenant migration handling.

#### Editing behavior

- `Edit entries` switches the current scheduled-meet sheet into edit mode.
- Clicking or pressing Space on an eligible cell toggles entry status.
- An entered event displays `X` or a check mark.
- A swimmer marked `No` for attendance has gray, disabled cells across the row.
- Changing attendance to `No` should warn before clearing existing entries. The service should prevent a non-attending swimmer from retaining active entries.
- Show an unsaved-change state and provide explicit `Save entries` / `Cancel` actions for the first version.
- Support bulk row or column operations only after the single-cell workflow is reliable.
- Imported results should not overwrite planned entries. Later, the app can compare "entered" with "swam," but those are separate facts.

The meet must first define its event program. The first version can use an `Edit meet events` dialog that selects events from the canonical event catalog and orders them. Parsing event programs from meet files can be considered separately.

Acceptance criteria:

- Entry marks survive reload and are scoped to one meet.
- Non-attending swimmers cannot receive entries.
- Entry edits require meet-management permission.
- Results data and planned-entry data remain separate.
- Changes are recorded with the updating coach and timestamp.

### 9. Move view-specific Edit and Export actions into the Spreadsheet

The Spreadsheet toolbar should own actions that operate on the sheet being viewed.

Recommended toolbar:

- view/meet selector;
- season, course, gender, age-band, and group filters;
- `Edit entries` when a scheduled meet is selected and the user can manage meets;
- `Export` with formats appropriate to the current view;
- share action when that view can be shared.

#### Export current view

`Export` should reproduce the current sheet, not generate a broad club workbook unrelated to what is on screen.

For a results sheet, preserve:

- selected season;
- course;
- gender;
- age band or swimmer group;
- visible event columns and their order;
- standards display when included in the visible sheet.

For a scheduled meet sheet:

- place `X` in entered-event cells;
- apply a gray fill across event cells for swimmers not attending;
- preserve the selected meet's event order;
- include enough meet identity in the heading and filename to avoid confusing exports.

XLSX supports cell color. CSV does not, so a CSV export should write an explicit value such as `Not attending` rather than attempting to represent gray formatting.

Add a spreadsheet export endpoint that validates the same filters and permissions as the on-screen payload. It should reuse the sheet's query/service logic so the browser and export cannot disagree. A separate full-club administrative export may remain under Manage, but it should be renamed `Full club export` and treated as a different feature.

Acceptance criteria:

- The exported file contains only the swimmers and columns in the current authorized view.
- Scheduled-meet exports use `X` for entries and gray rows for non-attendance in XLSX.
- A scoped coach cannot export swimmers outside their permitted gender/age scope.
- `Edit entries` is absent in results mode and for read-only users.

## Implementation plan

### Phase 0 decisions — 2026-08-04

- The released labels are `Individual Times`, `Group Times`, and `Roster`.
- Attendance `No` is represented by the absence of an attending row. This keeps the full roster default at No without writing one row per swimmer and meet.
- The verified source is the [Illinois Swimming time standards page](https://www.gomotionapp.com/team/ilslsc/page/events/time-standards), using its official 2025–2026 Winter and Summer Senior standards PDFs. The source groups senior cuts as ages 15–18 and publishes championship and senior-regional values for SCY, SCM, and LCM.
- Roster archival is outside this iteration. All swimmer profiles without an import error remain active.
- Existing persisted combined age scopes such as `11-12` and `13-14` remain valid combined permission scopes so access is not silently widened or narrowed. New interactive filters and newly assigned scopes use the exact coaching bands.

### Phase 0 — Confirm terminology and source data

1. Confirm the final labels `Individual Times`, `Group Times`, and `Roster`.
2. Confirm whether `No` attendance should be stored explicitly or represented by the absence of an attending row.
3. Obtain and validate the official Illinois Swimming senior standards source.
4. Decide whether roster archival is part of this iteration or whether all swimmer profiles remain active.

Deliverable: a short decision record in this document and fixtures for the verified senior-standard source.

### Phase 1 — Navigation and meet-page simplification

1. Remove primary workflow folds from the Meets list and meet workspace.
2. Add the top-right `Create meet` split action.
3. Route `Create from results file` through the existing HY3 parser with a create-meet confirmation step.
4. Move Relay Builder to More and reduce Team Results to two views.
5. Build the shared three-dot action-menu component and apply it to meets first.
6. Update help text and `docs/coach-guide.md` for the navigation changes.

Likely areas: `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `templates/base.html`, `templates/hy3_upload.html`, meet/HY3 web and service modules, `static/lib.js`, and navigation tests.

Verification:

- integration tests for both create-meet paths and duplicate prevention;
- permission and CSRF tests for edit/delete/upload actions;
- keyboard and mobile checks for the action menu;
- existing HY3 end-to-end pipeline remains green.

### Phase 2 — Roster foundation

1. Add a Roster route, service, repository queries, template, and Alpine component.
2. Move CSV/XLSX import access from Manage to Roster while reusing the current import service.
3. Add manual swimmer creation and editing.
4. Add source/review metadata only where the current identity model is insufficient.
5. Add duplicate-candidate review and safe ID attachment.
6. Link roster and import-summary rows to individual swimmer results.
7. Apply the shared three-dot menu to roster rows.

Likely areas: `swimmers/`, `auth/web.py`, `templates/club_manage.html`, new roster templates/static JS, `app/factory.py`, and integration tests.

Verification:

- manual swimmer with no USA Swimming ID;
- later roster import attaches the ID;
- later HY3 import matches the same swimmer;
- ambiguous identity remains separate and enters review;
- scoped users see only permitted swimmers and cannot mutate without permission.

### Phase 3 — Age bands and attendance rewrite

1. Introduce separate coach-band and standards-group helpers in `shared/`.
2. Update filters, scope validation, and labels to the new age bands.
3. Migrate existing age-scoped permissions and share links.
4. Replace the add-swimmer picker and three-state attendance table with the full-roster Yes/No list.
5. Add combined filters, live counts, and safe bulk operations.
6. Update meet summaries to use the new attendance state.

Likely areas: `shared/constants.py`, `shared/time_utils.py`, meet service/repository/template/JS, auth scope validation, migrations, tenant namespace handling, and web integration tests.

Verification:

- boundary ages 9, 10, 11, 14, 15, 16, 17, and 18;
- age calculated against meet date;
- national standards mapping is unchanged;
- migrated scopes preserve access;
- attendance filters and bulk updates affect only authorized swimmers.

### Phase 4 — Illinois senior standards

1. Add the verified senior standard rows and provenance metadata.
2. Extend Illinois age mapping to the source-defined senior group.
3. Display senior cuts in individual results and spreadsheet cells.
4. Add representative lookup and rendering tests for both courses and genders present in the source.

This phase can run alongside Phase 3 after the age-model separation is complete. It must not block the basic roster and attendance release if official source data is still being verified.

### Phase 5 — Planned events and spreadsheet entry editing

1. Add migrations for `planned_meet_events` and `planned_meet_entries`.
2. Register the new tables and columns in `infra/club_namespace.py`.
3. Add repository/service methods with tenant, permission, attendance, and event validation.
4. Add meet-event program editing.
5. Add scheduled-meet mode to the spreadsheet payload and UI.
6. Add explicit entry edit/save/cancel behavior and audit fields.
7. Guard attendance changes that would invalidate existing entries.

Likely areas: `migrations/`, `infra/club_namespace.py`, planned-meet modules, `spreadsheet/`, spreadsheet templates/static JS, and integration tests using the real app and SQLite.

Verification:

- entries are isolated by club and meet;
- non-attending swimmers cannot be entered;
- removing attendance handles existing entries safely;
- read-only and scoped users cannot edit unauthorized cells;
- concurrent/stale saves return a visible conflict instead of silently losing changes, if version checking is added.

### Phase 6 — Current-view spreadsheet export

1. Move spreadsheet-specific export access into the spreadsheet toolbar.
2. Build export requests from the current validated view state.
3. Reuse spreadsheet query/service output for XLSX and CSV generation.
4. Add scheduled-meet formatting for entry marks and non-attendance.
5. Rename and retain any genuinely separate full-club administrative export under Manage.
6. Update the coach guide with examples of results and meet-entry exports.

Verification:

- exported rows, columns, order, filters, and standards match the screen;
- XLSX uses `X` and gray fill correctly;
- CSV uses explicit text for non-attendance;
- export permissions are identical to view permissions.

## Cross-feature constraints

- All new state-changing routes require CSRF validation.
- All new roster, event, and entry SQL belongs in the appropriate repository layer.
- New tenant tables must be added to migrations and the club namespace allow-list/mirroring logic.
- Use one Alpine component per interactive page and no inline scripts or handlers.
- Keep connection-per-request behavior.
- Do not change relay solver search limits while Relay Builder is shelved.
- Update `docs/coach-guide.md` with released UX changes and `docs/bugs.md` only when one of these tasks is being completed as a bug fix.

## Recommended release slices

The safest useful release order is:

1. navigation cleanup, action menus, and relay shelving;
2. independent roster and manual/file-based identity management;
3. full-roster Yes/No attendance and new age filters;
4. planned event program and spreadsheet entry editing;
5. current-view export;
6. Illinois senior standards as soon as official source validation is complete.

Each slice is independently useful. The entry editor should not ship before roster and attendance are authoritative, because its disabled cells and exported state depend on those two features being correct.


## Comments on your implementation

- this work was really scrappy. some styling in the website broke. go find it
- create a meet should be a button with two options!! why are you so against uploading a hy3. all of your three dots fold out of the screen.
- the attendance should be a container that is scrollable, not a giant mess. can't even scroll to the bottom.
- I asked you for the age to be multisselect, so I can select across different age groups.
- in hy3 import don't even think about reviewing other teams' results. it creates too much complication when there is good data, why use humans when you can efficiently and accurately automate??
- in spreadsheet your new thing doesn't even fold in with the sidebar results. also that thing is useless, remove it
- export should be one unified button with two options
- the new senior regionals label is too long, shorten it to regionals and championships
- YOU DIDN"T EVEN ADD WHAT I ASKED FOR!!! in spreadsheet i wanted an edit button at the top so coaches can mark entries for future meets and mark it with x on export.
- clicking on a specific swimmer doesn't even open their profile in roster
- the new edit and create functions everywhere suck as well. make it into a popup window, not slap it somewhere on the screen no one can notice.
- you are really lazy. you overgenralize and fail to see glaring issues, and you use your tests to prove whatever even though they aren't dynamic.

## Remediation plan for the implementation feedback

Preservation note: the comments above are the original feedback and must remain verbatim. This section is a separate implementation plan derived from them.

### Correction principles

- Validate layout and interaction in a real browser, not only through Flask responses and database assertions.
- Keep primary actions visible and named. Do not hide create, upload, edit, or export behind an unrelated three-dot menu.
- Use modal dialogs for create/edit workflows so the action is obvious, focused, and does not unexpectedly move page content.
- Integrate meet-entry editing into the existing Group Times workspace. Do not maintain a separate spreadsheet-like page that bypasses the Team Results sidebar and state.
- Prefer deterministic import rules over asking coaches to review rows that can be accepted or rejected from reliable source data.
- Make scroll ownership explicit for every page and large list before changing visual styling elsewhere.

### Phase 1 — Reproduce and inventory the visual regressions

Before changing behavior, run the current app with representative roster, meet, entry, and HY3 data and capture a Playwright screenshot/interaction matrix at these viewport widths:

- 1440px desktop;
- 1024px small desktop/tablet landscape;
- 768px tablet;
- 390px phone;
- 320px narrow phone.

Cover these states:

- Meets list with the create control and an open meet action menu;
- meet detail at the top and bottom of a long attendance list;
- Roster list plus add, edit, and swimmer-profile states;
- HY3 preview for a club file and a multi-team/external file;
- Individual Times and Group Times with the shared Team Results sidebar;
- Group Times in normal and entry-editing states;
- export and create dropdowns near the right and bottom viewport edges.

For every failure, record the viewport, screenshot, expected behavior, owning scroll container, and CSS selector involved. Fix the smallest responsible rule instead of performing another broad stylesheet rewrite.

Exit criteria:

- no page loses access to content because `.app-main` or a child owns the wrong scroll;
- no popup, dropdown, or menu renders outside the viewport;
- controls do not overlap, wrap into unusable rows, or disappear at the tested widths;
- the screenshot set is retained as the visual baseline for the following phases.

### Phase 2 — Replace improvised panels and menus with shared interaction components

Build two shared Alpine/Jinja patterns:

1. **Modal dialog** for create and edit forms.
   - Used by Create meet, Add swimmer, Edit swimmer, and Edit meet events.
   - Opens above the current page instead of inserting a panel into the document flow.
   - Supports Escape, backdrop close where safe, initial focus, focus trapping, error focus, and return focus.
   - Fits within the viewport and scrolls internally when its form is tall.

2. **Bounded split-button/dropdown** for actions with two closely related choices.
   - `Create meet` opens two options: `Create manually` and `Create from HY3 results file`.
   - `Export` opens `XLSX` and `CSV`.
   - The popup flips above the trigger or clamps horizontally when there is insufficient space.
   - It is rendered in a viewport-safe overlay layer rather than being clipped by a card or scroll container.

Keep three-dot menus only for secondary row actions such as edit/delete. Move them into the same viewport-safe overlay system and retain named destructive confirmations.

Exit criteria:

- Create meet and HY3 creation are equally visible from one split button;
- every create/edit form opens in a modal;
- every dropdown remains completely visible at all Phase 1 viewport sizes;
- keyboard, touch, outside-click, and focus-return behavior are covered by Playwright interactions.

### Phase 3 — Fix Roster and attendance as usable roster-management surfaces

#### Roster profile behavior

- Clicking a swimmer row or name opens that swimmer's profile modal inside Roster.
- The profile shows identity details, age basis, groups, USA Swimming ID status, and a clear `Open Individual Times` action.
- Use a deep-linkable URL such as `?swimmer_id=<id>` so refresh and browser Back reopen/close the same profile.
- Add and Edit use the shared modal instead of inline panels.
- Keep a real URL fallback so opening a swimmer still works if Alpine initialization fails.

#### Scrollable attendance

- Keep the meet header, summary, filters, bulk controls, and save state visible outside the roster scroller.
- Put only swimmer rows inside a container sized from the remaining viewport height with `min-height: 0` and `overflow-y: auto`.
- Keep the save bar sticky to the attendance container, not to the full page.
- Confirm that keyboard focus and mobile scrolling can reach the final swimmer and return to the filters.

#### Multi-select age filtering

Replace single age dropdowns with a shared checkbox/chip multiselect for all coach-facing swimmer filters:

- Roster;
- meet attendance;
- Individual Times roster filtering;
- Group Times;
- meet-entry editing.

Selection semantics are OR within age bands and AND with other filters. For example, selecting `11`, `12`, and Female shows female swimmers aged 11 or 12.

Backend and permission work:

- accept repeated query/form values rather than packing multiple ages into one string;
- centralize numeric-age-to-selected-band matching in `shared/`;
- add normalized multi-age scope storage for coach permissions and share links;
- migrate legacy `10 & under`, `11-12`, and `13-14` scopes into their equivalent exact bands without widening access;
- enforce the same set intersection in pages, APIs, exports, and mutations.

Exit criteria:

- the last roster swimmer is reachable and attendance can be saved from every viewport;
- combined age selections work consistently across all listed pages;
- scoped coaches and family links cannot access an age band outside their stored set;
- clicking a roster swimmer reliably opens the intended profile.

### Phase 4 — Remove unnecessary human review from multi-team HY3 imports

Use separate deterministic policies for the two import cases:

#### Club meet file

- Import only configured club team codes.
- Ignore other teams before identity review is built.
- Continue using exact USA Swimming ID, remembered aliases, and exact identity matches for club rows.

#### External or multi-team file

- Automatically import a row only when it resolves to an existing club swimmer through an exact USA Swimming ID, a remembered alias, or an exact normalized identity match with compatible gender/date of birth.
- Automatically skip unmatched and ambiguous rows from other teams.
- Do not show those other-team swimmers in a human review table.
- Summarize the result as club swimmers imported, other-team rows ignored, and ambiguous club candidates skipped.
- Let a coach correct the club roster/identity first and then re-import if a legitimate club swimmer was skipped.

Do not create provisional club swimmers from unmatched external-team rows.

Exit criteria:

- a multi-team HY3 file imports all confidently matched club swimmers without asking about other teams;
- unmatched competitors cannot create roster profiles or results;
- duplicate/corrected imports remain safe;
- fixtures cover exact IDs, aliases, same-name collisions, missing IDs, and multiple source teams.

### Phase 5 — Rebuild meet-entry editing inside the existing Group Times spreadsheet

Remove the standalone scheduled-meet spreadsheet branch, its separate meet selector, and the separate page component. Entry editing must live in the existing `spreadsheetApp`/Team Results shell so the sidebar, selected context, and navigation continue to work.

Add a visible `Edit entries` button to the top Group Times toolbar for coaches with meet-management permission.

Flow:

1. Coach opens Group Times normally.
2. Coach selects one or more age bands and any other desired filters.
3. Coach chooses `Edit entries`.
4. A modal selects the future meet and, when needed, configures its event program.
5. The existing grid enters entry mode without leaving the Team Results shell.
6. Eligible cells toggle `X` by click or Space; non-attending swimmers remain gray and disabled.
7. A visible edit bar provides Save and Cancel and reports unsaved changes.
8. Leaving edit mode returns to the prior results-sheet state.

The entry payload must reuse the same filtered swimmers and visible event ordering used by the grid. Planned entries remain separate from historical results, but they are edited through the same spreadsheet component.

Export behavior:

- replace separate XLSX/CSV buttons with one `Export` split button;
- in results mode, export the current result view;
- in entry mode, export the selected future meet with `X` marks and gray non-attending XLSX cells;
- CSV writes `Not attending` explicitly;
- export uses the same multi-age filters and authorization as the visible grid.

Exit criteria:

- there is no separate scheduled-meet spreadsheet page;
- the Team Results sidebar remains present and functional during entry editing;
- `Edit entries` is visible at the top and not hidden in a meet menu;
- saved X marks survive reload and appear in both export formats;
- Playwright covers mouse and keyboard entry toggling, Save, Cancel, sidebar navigation, and export choice.

### Phase 6 — Shorten and regroup senior-standard labels

Keep Winter and Summer as context headings, then use the short row/badge labels:

- `Regionals`;
- `Championships`.

Apply the same wording in Individual Times, Group Times, the inspector, analysis charts, and exports. Preserve the full official meet-level identifiers and source names internally; only presentation labels become shorter.

Exit criteria:

- no user-facing badge or row contains `Senior Regional Championships` or another unnecessarily long variant;
- Winter/Summer context remains unambiguous;
- screen and export labels match.

### Phase 7 — Dynamic verification and release gate

The Flask integration suite remains necessary for tenancy, migrations, permissions, CSRF, and data integrity, but it is not sufficient for this correction.

Add Playwright tests for these complete user flows:

1. Create meet split button → manual modal → save.
2. Create meet split button → HY3 upload path.
3. Open a long meet roster → combine age selections → scroll to final swimmer → bulk mark → save.
4. Open Roster → click swimmer → profile modal → edit → return with browser Back.
5. Import a multi-team HY3 file without reviewing other-team rows.
6. Open Group Times with the sidebar → Edit entries → choose meet → mark X → save → reload.
7. Export the same entry sheet as XLSX and CSV from one Export control.
8. Open every dropdown/modal near viewport edges on desktop and phone.

Release gate:

- all backend integration tests pass;
- all new Playwright flows pass in Chromium;
- the Phase 1 screenshot matrix has been recaptured and reviewed at all five widths;
- no feedback item below remains covered only by a static HTML assertion;
- a short manual check confirms touch scrolling, focus behavior, and downloaded XLSX formatting.

### Feedback coverage map

| Feedback issue | Planned resolution |
| --- | --- |
| Broken styling | Phase 1 screenshot/scroll audit and viewport release gate |
| Create meet needs two options; menus leave screen | Phase 2 split button and bounded overlays |
| Attendance is too tall and cannot reach the bottom | Phase 3 dedicated scroll container and sticky save bar |
| Age must be multiselect | Phase 3 shared multiselect plus normalized permission/share scopes |
| Do not review other teams in HY3 | Phase 4 deterministic club-row import and automatic skipping |
| Separate spreadsheet mode does not integrate with sidebar | Phase 5 removes it and edits inside `spreadsheetApp` |
| Export should be one button | Phases 2 and 5 unified Export split button |
| Senior labels are too long | Phase 6 Winter/Summer context with Regionals/Championships labels |
| Entry edit button/X export was not implemented as requested | Phase 5 top-level Edit entries flow in the existing grid |
| Roster swimmer click does not open a profile | Phase 3 deep-linked roster profile modal |
| Create/edit functions should be popups | Phase 2 shared modal conversion |
| Tests were not dynamic enough | Phases 1 and 7 Playwright interaction and screenshot gates |

## Overall feedback
- Important buttons should be larger
- Clicking out of a fold out box should ALWAYS close it
- Remove the export in manage, and all the back buttons
- Stupid grey alt text is just an eyesore that means nothing to the user sometimes, clean it up.
- Add hover tooltips
## Meets
- More intuitive to have three dots as edit sign
- Move edit sign to the right of the name
- It’s not clear where the save attendance is. Keep the whole screen fixed, and keep the save button at the bottom.
- Keep result upload prominent and treat manual entry marking as a quieter secondary action; both must fit on mobile without horizontal overflow.
## Roster
- Can’t delete swimmers???
## Team Results
- Winter=scy, Summer=lcm. Only apply each to their own standards. Is it not clear on the pdf?
- All of the season’s meets, whether current, past, or future, should show up in the spreadsheet. Meets that a swimmer did not attend are greyed out and uneditable. The edit entries button shouldn’t require two edit buttons, either click that box or do enter to mark entry. Then save should be save and exit, no repeated edit entries.
- meet events should default to all. 
- The sidebar should push out export and edit meet entries
- Why did you remove the format in export???? I have put a sample xlsx in my docs to show you the format.
- You added back groups, don’t do that? I thought we removed that? Remove all the data and infrastructure regarding groups
- Remove the attendance marking features, grey out is determined through their entries and hy3. But make the entries always editable, meaning you don’t have to attend to edit.
- In the space of attendance in meets just show the meet data, like all the dates and stuff
