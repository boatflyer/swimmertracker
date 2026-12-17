# Website feature contracts

This document defines the website from the user's point of view. Each feature uses the same logic contract so the expected behavior is explicit and testable.

For implementation architecture, see `docs/architecture.md`. For acceptance-test names, see `docs/feature_test_matrix.md`.

## Contract format

Every feature specifies:

- **Actor** — the user authorized to perform the feature.
- **Entry point** — the page or URL where the workflow starts.
- **Preconditions** — state that must already be true.
- **Inputs** — values the user supplies or selects.
- **Logic** — ordered `IF`/`THEN` rules.
- **Observable result** — what the user must see or receive.
- **State change** — durable data or session state written by the feature; `None` means read-only.
- **Key files** — primary implementation and acceptance-test files.

## Access model

| Actor | Exact access |
| --- | --- |
| Visitor | Public homepage and optional fabricated demo, registration club selection, coach signup, email verification, coach login, owner login, password-reset request, and password reset. |
| Verified coach awaiting approval | Authenticated read-only access to the selected club. State-changing club routes remain forbidden. |
| Coach | Read and write access allowed by the account's club, gender scope, and age-group scope. |
| Club admin | Coach access plus approval, denial, role assignment, removal, and scope assignment for accounts in the same club. |
| Owner | Unscoped club access plus the global owner console, club administration, diagnostics, and archive restoration. |
| Family user | Read-only Individual Times or Group Times access granted by one active share link. |

Every club workspace URL begins with `/club/<slug>/`. Tenant-scoped reads and writes use temporary views over shared tables, resolved by numeric club ownership.

## Entry and navigation

### F01 — Choose an access path or registration club

- **Actor:** Visitor.
- **Entry point:** Public root page and `/signup`.
- **Preconditions:** An active club is required only to begin registration.
- **Inputs:** Sign-in, registration, an optional club-name search, and one active registration club.
- **Logic:**
  1. The public SwimmerTracker homepage offers primary Sign in, then Sign up and Try the demo (when an export is configured) as text links on a full-bleed water ground. The first screen also shows a borderless Individual Times capture, and the demo action carries a fabricated-data note. Valid coach, owner and family sessions retain their existing redirects.
  2. `/signup` lists active registration clubs in a semantic table and filters the complete authorized list locally by club name.
  3. IF the visitor selects a registration club, THEN navigation continues to `/club/<slug>/signup`.
  4. IF a club is inactive or unknown, THEN it is not a valid tenant destination.
  5. The selected URL slug resolves to one stable database namespace; changing a public slug does not change numeric ownership or source storage.
- **Observable result:** Sign-in remains club-neutral; registration shows a searchable club directory and the selected club's account form. The optional tour stays below How it works, with short image labels and the fiction notice. `/demo/` uses the real Meets, Individual Times, Group Times and Analysis frontends over static fabricated snapshots; sample uploads replay two build-time imports, and Reset demo clears that replay. Demo Home returns to `/`; Back/Forward preserve the navigation joins. Missing exports hide the demo action/tour and fiction notice. On narrow screens Sign in occupies its own row above paired secondary actions.
- **State change:** None.
- **Key files:** `src/swimresults/clubs/dashboard/web.py`, `src/swimresults/access/web.py`, `src/swimresults/clubs/repository.py`, `src/swimresults/platform/tenants.py`, `src/swimresults/platform/club_routing.py`, `templates/home.html`, `static/home.css`, `static/home.js`, `src/swimresults/platform/public_demo.py`, `scripts/demo/`, `static/demo.js`, `templates/entry_signup.html`, `static/auth.js`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F02 — Create and verify a coach account

- **Actor:** Visitor.
- **Entry point:** `/signup`, `/club/<slug>/signup`, and `/club/<slug>/verify-email/<token>`.
- **Preconditions:** The submitted email domain is permitted for the selected club.
- **Inputs:** Email address, password, password confirmation, and verification token from email.
- **Logic:**
  1. IF the email domain is not allowed for the selected club, THEN signup is rejected.
  2. IF the signup data is valid, THEN an inactive coach account and a time-limited verification token are created and an email is sent.
  3. IF a valid unused token is opened, THEN the email is marked verified.
  4. Verification does not grant write access; an admin or owner must approve the account.
- **Observable result:** The coach sees verification and approval status without being told private account information about other users.
- **State change:** Coach account, verification record, and audit/email delivery records.
- **Key files:** `src/swimresults/access/accounts_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `src/swimresults/clubs/repository.py`, `src/swimresults/access/email.py`, `templates/signup.html`, `templates/verify_email.html`, `tests/test_auth_service.py`, `tests/test_auth_repository.py`, `tests/test_webapp.py`.

### F03 — Sign in and sign out

- **Actor:** Coach, admin, owner, or verified coach awaiting approval.
- **Entry point:** `/login`, `/club/<slug>/logout`, and `/admin/login` for the global owner console. Retired `/club/<slug>/login` bookmarks redirect to `/login`.
- **Preconditions:** A coach account exists for the submitted email; owner credentials are required for `/admin/login`.
- **Inputs:** Email and password; CSRF token for submitted forms.
- **Logic:**
  1. IF credentials match one eligible club membership, THEN the session stores the account, club, role, and assigned scopes.
  2. IF the same credentials match multiple eligible memberships, THEN the coach chooses one club before a session is created.
  3. IF credentials fail, THEN the user remains signed out and receives a generic authentication error.
  4. IF logout succeeds, THEN the authenticated session is cleared.
- **Observable result:** Successful coach sign-in opens the matching club's Home page; successful owner login opens the owner console; logout removes authenticated access.
- **State change:** Session state and authentication audit data.
- **Key files:** `src/swimresults/access/accounts_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `src/swimresults/access/session_security.py`, `src/swimresults/access/admin_login.py`, `templates/login.html`, `templates/admin_login.html`, `static/auth.js`, `tests/test_webapp.py`, `tests/test_web_security.py`.

### F04 — Reset a forgotten password

- **Actor:** Visitor with a coach account.
- **Entry point:** `/club/<slug>/forgot-password` and `/club/<slug>/reset-password/<token>`.
- **Preconditions:** A reset can complete only for a valid, unexpired, unused token.
- **Inputs:** Email address, reset token, new password, and confirmation.
- **Logic:**
  1. The request response is identical for known and unknown email addresses.
  2. IF the account is eligible, THEN a time-limited reset token is emailed.
  3. IF the token is valid and the new passwords match policy, THEN the password hash is replaced and the token becomes unusable.
- **Observable result:** Sign-in succeeds with the new password; the old password and reused token fail.
- **State change:** Password hash, password-reset token state, and audit/email records.
- **Key files:** `src/swimresults/access/accounts_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `src/swimresults/access/email.py`, `templates/forgot_password.html`, `templates/reset_password.html`, `tests/test_auth_service.py`, `tests/test_webapp.py`.

### F05 — Navigate the club workspace

- **Actor:** Authenticated club user or family user.
- **Entry point:** Shared desktop and mobile navigation in `templates/base.html`.
- **Preconditions:** The destination must be allowed by the current session.
- **Inputs:** Navigation link or mobile-drawer control.
- **Logic:**
  1. Visible links are derived from role and session type.
  2. Backend authorization is applied even when a link is hidden.
  3. Switching between Individual Times and Group Times removes the source view's filters and opens the destination at its default filter state.
  4. Escape closes the mobile drawer and returns focus to its trigger.
- **Observable result:** The destination remains inside the same club; mobile navigation does not trap focus or leave body scrolling locked.
- **State change:** Browser history and page-local UI state only.
- **Key files:** `templates/base.html`, `static/nav.js`, `static/dynamic_pages.js`, `static/team_results.js`, `static/lib.js`, `static/app.css`, `tests/test_browser_workflows.py`, `tests/test_routes_auth_matrix.py`.

## Home and roster

### F06 — View the club dashboard

- **Actor:** Authenticated club user.
- **Entry point:** `/club/<slug>/` or `/club/<slug>/dashboard`.
- **Preconditions:** Valid club session.
- **Inputs:** None.
- **Logic:**
  1. IF the current course-season roster is not configured, THEN Home displays the exact setup action for that season and course.
  2. IF it is configured, THEN Home displays current roster and meet summary data allowed by the user's scopes.
  3. Shortcuts point to Meets, Team Results, Family Access, and Quick Tour when the session permits them.
- **Observable result:** Home presents one current-season state and the next available workflow; it does not render the Individual Times page as the club landing page.
- **State change:** None.
- **Key files:** `src/swimresults/clubs/dashboard/web.py`, `src/swimresults/clubs/dashboard/service.py`, `src/swimresults/clubs/dashboard/repository.py`, `templates/dashboard.html`, `static/app.css`, `tests/test_dashboard_service.py`, `tests/test_webapp.py`.

### F07 — Set up a course-season roster

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** `/club/<slug>/current-season/setup`.
- **Preconditions:** The target course-season roster is not already configured.
- **Inputs:** Target season year, course type, setup mode, source roster or CSV/XLSX file, retained swimmers, and manual additions.
- **Logic:**
  1. `shared/season.py:CourseSeason` defines the exact current roster pair, labels, availability date, and competition window for every consumer.
  2. Short Course becomes available August 1; Long Course becomes available March 1, one month before April competition. A future pair cannot be selected or saved.
  3. Within one season year, selectors order Long Course before Short Course.
  4. Copy mode starts from the chosen historical roster and writes a new membership snapshot.
  5. Upload mode requires First Name, Last Name, DOB, Gender, and USA Swimming ID for every swimmer row.
  6. IF validation fails, THEN no partial profile or membership changes are committed.
  7. IF setup succeeds, THEN the target roster becomes configured and its membership is saved.
- **Observable result:** A validated preview precedes save; success returns to Home with `Current season saved.`
- **State change:** Seasonal roster, roster memberships, identity profiles created or updated by the submitted data, and audit record.
- **Key files:** `src/swimresults/athletes/rosters/web.py`, `src/swimresults/athletes/rosters/service.py`, `src/swimresults/athletes/rosters/repository.py`, `src/swimresults/athletes/rosters/file.py`, `src/swimresults/athletes/profiles/importer.py`, `src/swimresults/shared/season.py`, `templates/current_season_setup.html`, `templates/season_roster_additions.html`, `templates/season_roster_review.html`, `static/season.js`, `tests/test_seasonal_roster.py`, `tests/test_roster_file.py`, `tests/test_browser_workflows.py`.

### F08 — Edit the configured current roster

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** `/club/<slug>/current-season/edit`.
- **Preconditions:** The current course-season roster is configured.
- **Inputs:** Authoritative correction CSV/XLSX, retained swimmers, and additions.
- **Logic:**
  1. Season year and course type remain locked.
  2. The submitted roster becomes the exact current membership after validation.
  3. A swimmer omitted from the correction loses only this roster membership.
  4. A matching archived swimmer is restored only when stored identity and USA Swimming ID satisfy the restoration rules.
  5. IF any identity conflict exists, THEN the complete edit rolls back.
- **Observable result:** The Roster and Home pages show the same updated current membership.
- **State change:** Current roster memberships, applicable identity updates, archive restoration state, and audit record.
- **Key files:** `src/swimresults/athletes/rosters/web.py`, `src/swimresults/athletes/rosters/service.py`, `src/swimresults/athletes/rosters/repository.py`, `templates/current_season_setup.html`, `static/season.js`, `tests/test_seasonal_roster.py`, `tests/test_browser_workflows.py`.

### F09 — Browse and filter a roster

- **Actor:** Authenticated club user.
- **Entry point:** `/club/<slug>/roster`.
- **Preconditions:** The selected course-season roster exists.
- **Inputs:** Roster season, gender, one or more canonical age groups, search text, and sort column/direction.
- **Logic:**
  1. Roster season selects exact `team_roster_members` membership for that season and course.
  2. Search matches swimmer name or USA Swimming ID.
  3. Age controls always display the full canonical list for unscoped coaches; scoped sessions receive only permitted data.
  4. Historical rosters use saved seasonal group assignments and remain read-only; recorded eligibility age remains separate evidence.
  5. Current roster rows expose edit and removal actions to users with write access.
  6. Stored future course-season pairs remain hidden until their canonical availability date.
- **Observable result:** The continuously scrolling table contains only swimmers matching every active filter and permitted scope.
- **State change:** Filter preferences in browser storage only.
- **Key files:** `src/swimresults/athletes/profiles/web.py`, `src/swimresults/athletes/service.py`, `src/swimresults/athletes/repository.py`, `src/swimresults/shared/time_utils.py`, `src/swimresults/shared/championship_calendar.py`, `templates/roster.html`, `static/roster.js`, `static/app.css`, `tests/test_swimmer_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F10 — Add or edit a swimmer manually

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** Add and Edit dialogs on `/club/<slug>/roster`.
- **Preconditions:** Current roster exists; submitted identity is not archived or assigned to a conflicting swimmer.
- **Inputs:** First name, last name, optional preferred name, gender, DOB, and USA Swimming ID.
- **Logic:**
  1. All fields except preferred name are required.
  2. USA Swimming ID must be unique within the club.
  3. Add creates the identity and current membership in one successful operation.
  4. Edit updates the selected identity; it does not create a second swimmer.
  5. IF identity validation fails, THEN no change is committed.
- **Observable result:** The saved display name and identity details appear in the roster row and profile dialog.
- **State change:** Swimmer record, identity profile, current membership for Add, and audit record.
- **Key files:** `src/swimresults/athletes/profiles/web.py`, `src/swimresults/athletes/profiles/service.py`, `src/swimresults/athletes/profiles/repository.py`, `templates/roster.html`, `static/roster.js`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F11 — Import swimmers from the Roster page

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** Import roster dialog on `/club/<slug>/roster`; submission target `/club/<slug>/roster/import`.
- **Preconditions:** Uploaded file is `.csv` or `.xlsx` and contains the required identity columns.
- **Inputs:** One roster file.
- **Logic:**
  1. The browser submits one multipart `POST` request to the club-scoped import route.
  2. Non-swimmer roster rows are skipped.
  3. Exact USA Swimming ID is the durable match key.
  4. IF the ID matches and DOB/gender do not conflict, THEN changed first or last names update the existing profile instead of producing a false identity conflict.
  5. IF the ID matches but DOB or gender conflicts, THEN the import is rejected.
  6. New identities are created and added to the configured current roster.
- **Observable result:** Roster displays exact created, updated, and already-matched counts; imported or updated names appear in the table; invalid data displays a validation error instead of HTTP 405.
- **State change:** Swimmer identities, current roster memberships, and import audit record.
- **Key files:** `src/swimresults/athletes/profiles/web.py`, `src/swimresults/athletes/rosters/file.py`, `src/swimresults/athletes/profiles/importer.py`, `src/swimresults/imports/repository.py`, `templates/roster.html`, `static/roster.js`, `tests/test_roster_file.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F12 — Remove swimmers from the current roster

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** Row removal and bulk `Remove Selected` actions on `/club/<slug>/roster`.
- **Preconditions:** Every submitted swimmer belongs to the current roster and the user's scope.
- **Inputs:** One swimmer ID or a set of selected swimmer IDs.
- **Logic:**
  1. Removal deletes only the current course-season membership.
  2. Identity, USA Swimming ID, results, meet history, entries, and other roster memberships remain unchanged.
  3. Bulk removal is all-or-nothing; an out-of-scope or missing member prevents a partial change.
  4. Removed swimmers remain eligible for re-addition without owner archive restoration.
- **Observable result:** Removed swimmers disappear from current-roster views and remain available in historical results and other rosters.
- **Authorization and atomicity:** Single and bulk commands validate the same current-membership and saved seasonal gender/group scope inside one writer transaction. A malformed, missing or forbidden member rejects the whole batch; CSRF and feature capability are checked separately.
- **State change:** Current `team_roster_members` rows and audit record only.
- **Key files:** `src/swimresults/athletes/profiles/web.py`, `src/swimresults/athletes/profiles/service.py`, `src/swimresults/athletes/rosters/service.py`, `src/swimresults/athletes/rosters/repository.py`, `templates/roster.html`, `static/roster.js`, `tests/test_seasonal_roster.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F13 — Review and restore archived swimmers

- **Actor:** Owner.
- **Entry point:** `/club/<slug>/current-season/archive` and `/club/<slug>/current-season/archive/<swimmer_id>`.
- **Preconditions:** Swimmer has owner-archive membership.
- **Inputs:** Archived swimmer and Restore action.
- **Logic:**
  1. Archive pages list identity and preserved history.
  2. Restore removes archive status without deleting results or identity data.
  3. Non-owner sessions are forbidden from archive management.
- **Observable result:** Restored swimmer no longer appears in Archive and becomes eligible for normal roster membership.
- **State change:** Archive membership and audit record.
- **Key files:** `src/swimresults/athletes/rosters/web.py`, `src/swimresults/athletes/rosters/service.py`, `src/swimresults/athletes/rosters/repository.py`, `src/swimresults/athletes/repository.py`, `templates/archive.html`, `templates/archive_history.html`, `tests/test_seasonal_roster.py`, `tests/test_webapp.py`.

## Meets and entries

### F14 — Plan, edit, and delete a meet

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** `/club/<slug>/meets` and `/club/<slug>/meets/<planned_meet_id>`.
- **Preconditions:** Selected meet belongs to the current club.
- **Inputs:** Name, start date, end date, venue, course, status, and season context.
- **Logic:**
  1. Create validates submitted meet fields and writes one planned meet.
  2. Edit updates that meet and returns to a detail URL without `edit=1` after success.
  3. Edit validation failure retains edit intent and shows the invalid fields.
  4. Delete confirms linked time/entry counts, removes exact linked source contributions and unsupported times/participation/eligibility, and preserves other source support and historical roster/identity data. The global Admin Console links each club's owner-only unlinked-result preview, which does not mutate data.
  5. A retained import review for a deleted meet is labeled as a historical snapshot with removed results, and a concurrently deleted planned-meet target is rejected before an import can leave review.
- **Observable result:** Meet list and detail page show the saved values; a successful save does not reopen the edit dialog; retained import history never claims deleted results are still saved.
- **State change:** Planned-meet record and audit data.
- **Key files:** `src/swimresults/meets/web.py`, `src/swimresults/meets/service.py`, `src/swimresults/meets/repository.py`, `src/swimresults/shared/season.py`, `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `static/meets.js`, `static/dynamic_pages.js`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F15 — Use the course event catalog

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** Planned-meet detail and meet-entry Group Times mode.
- **Preconditions:** Planned meet exists.
- **Inputs:** The planned meet's pool course.
- **Logic:**
  1. Entry mode derives every valid individual event from the standards catalog for SCY, SCM, or LCM.
  2. A meet without a course has no editable event columns until its course is chosen.
  3. There is no per-meet offered-event program or event-program mutation.
- **Observable result:** The meet-entry grid always shows the complete course-valid catalog (17 events for LCM; 18 for SCY/SCM, where 100 IM is valid).
- **State change:** None.
- **Key files:** `src/swimresults/meets/service.py`, `src/swimresults/results/standards/service.py`, `templates/spreadsheet.html`, `static/sheet.js`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F16 — Build and save meet entries

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** Group Times → Edit → Edit entries, or Mark entries on a meet.
- **Preconditions:** Planned meet exists and entry rows are within the user's roster scope.
- **Inputs:** Season, gender, age groups and swimmer/event selections across planned meets.
- **Logic:**
  1. Each checked swimmer/event pair represents one saved entry.
  2. Save and exit commits changed cells across all edited meets together. A rejected change rolls back the entire save.
  3. Duplicate pairs are stored once.
  4. Unsaved changes trigger a leave/cancel warning.
  5. Changing gender or age filters preserves drafts for hidden swimmers.
  6. The first linked results file replaces the entire plan, even for a partial meet. Entries becomes read-only and shows each individual swimmer/event pair once across all linked files, including DQs. Later files update the marks.
  7. Group Times keeps PBs, recorded swims and selected filters visible while editing. It reveals all unlinked, non-cancelled meets in the selected course season, including empty and past meets. Mark entries opens the same grid with the meet highlighted and all authorized groups selected.
  8. Entries shares the results grid's scroll-only immersive mode. Desktop controls collapse proportionally over 240px of grid scrolling; mobile retains natural page scrolling. Exit smoothly returns to the top (instant with reduced motion), restoring filters and Save/Cancel without losing marks; navigation clears immersive state.
  9. Saved seasonal groups and live coach permissions bound the roster. The meet date selects the competition roster. The pool course selects the event catalog. The grid and meet-page counts use the same snapshot of saved entries before linking and exact source contributions afterward. Relay-only, unknown-stroke and missing-distance results establish participation without creating individual event marks; only catalog-valid individual pairs receive X marks. Scoped saves preserve entries belonging to hidden swimmers.
- **Observable result:** Reopening entry mode reproduces the saved checked pairs; imported historical pairs appear for the historical roster season.
- **State change:** Planned-meet entry rows and audit data.
- **Key files:** `src/swimresults/meets/entries_web.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/results/groups/repository.py`, `src/swimresults/meets/service.py`, `src/swimresults/meets/repository.py`, `templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `tests/test_spreadsheet_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `tests/test_real_hy3_pipeline.py`.

### F17 — Export meet entries

- **Actor:** Coach, admin, or owner with access to the planned meet.
- **Entry point:** Planned-meet entry export action.
- **Preconditions:** Planned meet exists.
- **Inputs:** Planned meet and export format (`csv` or workbook route supported by the page).
- **Logic:** Export uses the complete course event catalog with saved pairs before results are linked and recorded pairs afterward. Unsaved browser changes stay out of downloads.
- **Observable result:** Download contains the entered swimmers and events for the selected meet and no other tenant's data.
- **State change:** None.
- **Key files:** `src/swimresults/meets/entries_web.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/meets/exports.py`, `src/swimresults/results/exports/repository.py`, `templates/spreadsheet.html`, `templates/planned_meet_detail.html`, `static/sheet.js`, `tests/test_spreadsheet_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

## Result imports

### F18 — Upload a meet-results source

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** `/club/<slug>/upload/`.
- **Preconditions:** File satisfies configured request, archive, and parser safety limits.
- **Inputs:** Direct `.hy3`, direct supported Meet Manager `.mdb`, ZIP containing HY3, or supported Meet Manager backup ZIP; optional planned-meet context.
- **Logic:**
  1. File type, total size, archive entry count, expanded size, compression ratio, and supported structure are validated before import.
  2. Accepted uploads are stored under the club namespace outside public static files.
  3. Rejected uploads do not create result rows.
  4. A planned-meet context locks a single-file preview only; multi-file previews independently match or create their own planned meets.
  5. Browser and server independently enforce at most 100 selected/extracted files and 100 MB per batch; server request intake is paced at 5 MB/s.
  6. Upload acceptance, job status transitions/actions, and completed or reopened reviews use shared dynamic navigation. Polls refresh HTML only when the ordered job statuses change, replace history rather than adding entries, and stop when their component is removed.
- **Observable result:** Accepted source opens saved background status and then an import preview; a multi-file upload shows one meet pane at a time, with Add only this meet and Do not add this meet actions; rejected source displays the specific count, size, empty-file, type, archive, or parser reason.
- **State change:** Private retained upload and staged import metadata; no results until confirmation.
- **Key files:** `src/swimresults/imports/web.py`, `src/swimresults/imports/upload.py`, `src/swimresults/imports/upload.py`, `src/swimresults/imports/service.py`, `src/swimresults/imports/repository.py`, `src/swimresults/imports/formats/meet_manager.py`, `templates/import_upload.html`, `static/imports.js`, `tests/test_hy3_service.py`, `tests/test_meet_manager.py`, `tests/test_web_security.py`, `tests/test_webapp.py`.

### F19 — Preview and confirm a result import

- **Actor:** Coach, admin, or owner with write access.
- **Entry point:** `POST /club/<slug>/api/v1/meet-results/submissions/{id}/confirm`.
- **Preconditions:** A valid staged upload exists.
- **Inputs:** Club-team selection, planned-meet link, and one decision per unresolved identity: existing swimmer, create, ignore, or leave unresolved when permitted.
- **Logic:**
  1. Exact saved decision, exact USA Swimming ID, or one exact roster-name match is eligible for automatic preselection.
  2. Preview checks saved decisions and USA IDs before indexed exact names; only unresolved identities need the full fuzzy search. Resolved rows omit unrelated fuzzy alternatives. Fuzzy candidates remain suggestions and are never silently committed.
  3. Other-team records are excluded unless the workflow explicitly identifies them as club swimmers.
  4. Confirm persists decisions; the durable worker atomically writes only included identities and results.
  5. Re-import duplicate protection prevents duplicate result rows.
  6. Linking results replaces coach selections with the individual events in the linked files.
  7. Leaving an active review through Back to meet(s) or Choose a different file requires unsaved-work confirmation.
  8. A conflicting date of birth puts the swimmer in Need your decision. Matching imports their swims and keeps the existing roster birthdate. Save a verified correction through Edit swimmer.
- **Observable result:** Confirmation summary reports connected, created, ignored, and unresolved records and the number of written results; review actions remain pinned above the bottom content with reserved scroll clearance, and the Past result files list stays hidden during review.
- **State change:** Swimmer identities, aliases/decisions, meets, results, planned-meet link, reconstructed entries, and audit record.
- **Key files:** `src/swimresults/imports/web.py`, `src/swimresults/imports/upload.py`, `src/swimresults/imports/formats/hy3.py`, `src/swimresults/imports/service.py`, `src/swimresults/imports/repository.py`, `src/swimresults/meets/service.py`, `src/swimresults/meets/repository.py`, `templates/import_upload.html`, `static/imports.js`, `tests/test_hy3_importer.py`, `tests/test_real_hy3_pipeline.py`, `tests/test_webapp.py`.

### F20 — Review a retained upload

- **Actor:** Authenticated coach, admin, or owner in the upload's club.
- **Entry point:** `/club/<slug>/upload/review/<filename>`.
- **Preconditions:** The completed import belongs to the selected club. Its original source file need not exist once the normalized artifact has been saved.
- **Inputs:** Review URL.
- **Logic:** Completed review uses its persisted snapshot without parsing the source; older runs show aggregate-only totals. When the durable submission retains its normalized artifact, Update decisions reopens the same submission with remembered identity/meet/mode choices and no upload or parse. Confirmation reruns the ordinary atomic postprocessing. No source is exposed as a public download.
- **Observable result:** User sees saved decisions without an outer framed panel and can reopen an available retained submission; aggregate-only, missing-source, deleted, or foreign-club imports do not claim they can be updated.
- **State change:** Optional submission transition back to parsing/review; results change only after reconfirmation.
- **Key files:** `src/swimresults/imports/web.py`, `src/swimresults/imports/repository.py`, `src/swimresults/imports/upload.py`, `templates/import_upload.html`, `static/imports.js`, `tests/test_hy3_service.py`, `tests/test_webapp.py`.

## Individual Times and analysis

Pages load shared shell behavior plus their own declared feature scripts/styles. In-app navigation downloads a destination feature once, preserves the document and reuses its loaded assets thereafter. Individual Times renders its list with shared delegated interactions, creates only the active desktop/mobile result layout, and uses detail-provided standards metadata without another catalog request; build-versioned static assets can be reused from browser cache across visits.

### F21 — Select an exact roster in Individual Times

- **Actor:** Authenticated club user or family user whose link permits Individual Times.
- **Entry point:** `/club/<slug>/team-results/swimmers`.
- **Preconditions:** Selected roster key has format `<season_id>:<short|long>` and is allowed by the session.
- **Inputs:** Roster season, gender, one or more age groups, and swimmer search.
- **Logic:**
  1. `roster_key` controls only the swimmer list and roster membership validation.
  2. Selecting a roster returns exact membership; it does not silently fall back to another roster.
  3. Swimmers with zero matching results remain visible when they belong to the selected roster.
  4. Roster selection is stored in the URL and survives opening a swimmer.
  5. Name search derives card visibility from the complete authorized list without a request. It uses trimmed, case-insensitive literal name substrings; `%` and `_` are literal. Hiding a selected card keeps its detail open. Roster/gender/age changes still reload from the server and validate selection.
  6. Explicit missing rosters are empty. Implicit current-roster fallback remains available to existing non-selected-roster consumers; it is not used to substitute an explicit Individual Times selection.
- **Observable result:** Sidebar names match the selected course-season roster exactly; an unconfigured or empty roster shows an intentional empty list.
- **State change:** URL and browser component state only.
- **Key files:** `src/swimresults/athletes/web.py`, `src/swimresults/athletes/service.py`, `src/swimresults/athletes/repository.py`, `src/swimresults/shared/roster_scope.py`, `templates/index.html`, `static/results.js`, `tests/test_swimmer_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F22 — Open and filter one swimmer's result history

- **Actor:** Authenticated club user or permitted family user.
- **Entry point:** Swimmer selection within Individual Times; data route `/club/<slug>/api/v1/athletes/<swimmer_id>` (`data.results`).
- **Preconditions:** Swimmer belongs to the selected roster and session scope.
- **Inputs:** Result season, meet set, event search, and Personal Bests flag.
- **Logic:**
  1. `result_season_key` filters result rows only; it never changes `roster_key`.
  2. `All seasons` is represented by an empty result-season key.
  3. Season options contain only course-season pairs for which the swimmer has an official result, seasonal roster membership, or coach-entered manual result.
  4. A school year is not expanded into both course types; for example, `2026-2027 Long Course` is absent when the swimmer has only `2026-2027 Short Course` membership and no Long Course result.
  5. A pair backed by data is still omitted until its canonical roster availability date.
  6. Meet filters are limited to meets available inside the selected result-season filter and show newest dates first.
  7. Personal Bests returns tied fastest positive official performances in the server-selected event/course scope, plus the active coach-entered unlinked result when applicable. Manual results have null meet/date/source, a separate origin, and never appear in ordinary history or analysis.
  8. Event-name search is local, trimmed, case-insensitive and literal. Each canonical row owns its computed delta and sparkline, so desktop/mobile filtering cannot change its insight association. Meet selection filters loaded authorized result rows without another detail request; season and PB changes remain server requests.
  9. Closing or changing detail invalidates its pending request. List replacements accept only the latest scope; initialization and cached URL application share one state transition and avoid duplicate detail loads.
  10. Initial and dynamically loaded pages start roster and URL-selected swimmer reads before feature initialization finishes. Each response is consumed once, pending reads are cancelled on superseded navigation, and detail is displayed only after the authorized roster validates the selection.
- **Observable result:** Detail shows the selected swimmer's matching event, meet date, course, time, place, and standards context; changing result filters leaves the roster and swimmer selection unchanged.
- **State change:** URL and browser component state only.
- **Key files:** `src/swimresults/athletes/web.py`, `src/swimresults/athletes/service.py`, `src/swimresults/athletes/repository.py`, `src/swimresults/results/standards/service.py`, `templates/index.html`, `static/bootstrap.js`, `static/results.js`, `tests/test_swimmer_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `tests/test_real_hy3_pipeline.py`.

### F23 — Explore swimmer progress analysis

- **Actor:** User permitted to open the swimmer in Individual Times.
- **Entry point:** Analysis panel; data route `/club/<slug>/api/v1/athletes/<swimmer_id>?include=history,standards` (`data.history`).
- **Preconditions:** Swimmer is in scope and has analysis-compatible results.
- **Inputs:** Swimmer and event/filter context supplied by the Individual Times page.
- **Logic:**
  1. Results are grouped into event-specific chronological series.
  2. Chart points preserve the underlying meet/result identity.
  3. Personal-best, standard, championship, point, and age-up fields appear only when their source data produces a value.
  4. SVG chart markup is generated as SVG strings and injected into an SVG group so nodes retain the SVG namespace under Alpine.
  5. The chart includes the nearest strictly faster and slower applied standards around each time, plus any equal cuts. Personal-best and hover guidance show the gap to the next faster standard; empty references and achieved fastest cuts have explicit presentation. Manual goal-time controls and lines are absent; no goal value is stored. Standard lines and labels use the darker badge accent without transparency, preserving saved text formatting.
- **Observable result:** Hover and selection expose the exact result represented by each point; supporting tables match the plotted series.
- **State change:** None.
- **Key files:** `src/swimresults/api/dispatcher.py`, `src/swimresults/athletes/history.py`, `src/swimresults/athletes/service.py`, `src/swimresults/results/standards/service.py`, `src/swimresults/shared/championship_calendar.py`, `templates/index.html`, `static/analysis.js`, `static/results.js`, `tests/test_api_contracts.py`, `tests/test_browser_workflows.py`, `tests/test_championship_age_integration.py`.

## Group Times and exports

### F24 — Build a Group Times grid

- **Actor:** Authenticated club user or family user whose link permits Group Times.
- **Entry point:** `/club/<slug>/team-results/group-sheet`.
- **Preconditions:** Season, course, gender, and age filters are valid for the session; the page renders data after required selections are made.
- **Inputs:** Season, course, gender, one or more age groups, meets, event criteria, and optional planned-meet ID.
- **Logic:**
  1. Roster and result filters are applied by the backend to the selected tenant.
  2. The selected course-season must have reached its canonical availability date; future pairs are rejected even if stale data exists.
  3. The selected age group uses the swimmer's saved assignment for the explicit CourseSeason, independently of birthday age and recorded swim ages.
  4. Ordinary viewing includes meets with an eligible result or a saved unlinked entry in the selected group. Inline editing also includes empty eligible planned meets.
  5. Once a meet is included, every swimmer in the selected group receives that meet row; swimmers who did not attend have `participated: false` and blank cells.
  6. Meet event-age eligibility does not add a meet where nobody in the selected group swam and does not remove a meet where a selected-group swimmer swam.
  7. The grid includes selected-roster swimmers with no matching result.
  8. Each populated cell represents the selected best/current result and retains its meet/result metadata. The grid and inspector compare both meet times and Previous Bests against the cuts and saved competition age for the selected course-season roster.
  9. Previous best uses the immediately preceding season and the selected event course (SCY, SCM, or LCM); the meet's calendar course season does not exclude an otherwise matching swim.
  10. A coach-entered result from an earlier effective season may carry forward. Coaches and club admins edit one or more Previous Best cells inline, may replace an earlier manual value with a slower correction, and must save or cancel to leave the isolated edit grid. The latest applicable manual effective season wins over older manual edits regardless of elapsed time. It has no meet/date/imported source, contributes as a swum relay time, and an equal-or-faster eligible official result on the same actual pool course supersedes it while slower or DQ results do not.
  11. Result flags are canonical facts. `DQ` rows preserve meet participation and entry evidence but their elapsed times are excluded from Individual Times, Group Times, PBs, analysis, exports, roster result counts, and relay candidates.
  12. Large grids virtualize visible browser rows without changing the server payload.
  13. Gender choices are All, Male, Female; an empty gender means All, while season/course and age groups remain required. All combines the authorized roster, classifies each swimmer with their own gender, labels reference rows by gender and selects both genders for exports. Effective coach/family restrictions override All on the server.
- **Observable result:** Age-group-only meets do not appear for Senior groups, Senior-only meets do not appear for younger groups, and one participating group swimmer makes the meet visible with blank cells for every non-participating teammate in that group.
- **State change:** URL/browser filter state only unless meet-entry mode is active.
- **Key files:** `src/swimresults/results/groups/`, `src/swimresults/results/personal_bests/`, `src/swimresults/shared/meet_filters.py`, `src/swimresults/shared/championship_calendar.py`, `templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `tests/test_spreadsheet_service.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F25 — Inspect all results behind a Group Times cell

- **Actor:** User permitted to view the Group Times row.
- **Entry point:** Populated time cell in Group Times.
- **Preconditions:** Cell has at least one matching result.
- **Inputs:** Cell's swimmer and event identity.
- **Logic:**
  1. Inspector requests the matching result collection for that swimmer/event/filter scope.
  2. Prelim, final, time-trial, and other round rows remain distinct.
  3. Inspector dismissal restores interaction to the grid on desktop and mobile.
  4. The next standard uses the nearest strictly faster cut and shows the label the app awards at that time when multiple cuts tie.
- **Observable result:** Inspector lists exact times, rounds, meets, dates, places, and classification context supporting the selected cell.
- **State change:** Browser dialog state only.
- **Key files:** `src/swimresults/results/groups/web.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/results/groups/repository.py`, `templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `tests/test_spreadsheet_service.py`, `tests/test_real_hy3_pipeline.py`, `tests/test_browser_workflows.py`.

### F26 — Export a Group Times result view

- **Actor:** Authenticated club user with export access.
- **Entry point:** Group Times export form.
- **Preconditions:** Submitted filters are valid and within session scope.
- **Inputs:** Active season, course, gender, age groups, meet selection, roster scope, and format (`csv`, `xlsx`, or ZIP route offered by the page).
- **Logic:**
  1. Export rebuilds data from submitted server-side filters; it does not scrape rendered cells.
  2. Workbook/CSV sheets use the same group-participation meet set as Group Times.
  3. Exact-age workbook tabs inside one standards group share that group's meet set; for example, a meet attended by one 11–12 boy appears on both Boys 11 and Boys 12 tabs with blank cells for non-participants.
  4. Workbook/CSV sheets preserve swimmer ordering, event labels, and formatted times from the selected view. Excel colors meet times and Previous Bests using the cuts and saved competition age for the exported course-season roster.
  5. Tabs follow the selected roster. Saved X marks appear in Group Times and downloads only for unlinked meets. After linking, events without eligible times stay blank, even on previously imported meets.
  6. Tenant and coach/family scopes are enforced again on the export request.
  7. The export rejects a course-season that has not reached its canonical availability date.
  8. Every linked meet uses its current club-owned planned title for timed and blank rows; workbook/current-view CSV/CSV ZIP match Group Times, Individual Times/options and analysis. HY3/re-import retains original source titles without overwriting the planned title, actual swim dates, facts or standards classification. Unlinked or ambiguously linked sources retain imported result names without duplicate rows.
  9. Workbook and grouped CSV selections resolve authorized exact-age tabs before loading history. Absent group tokens mean every permitted group; a supplied selection with no valid authorized tabs returns 400. Repeated/overlapping tokens do not duplicate tabs. Selected tabs share one request-local data load and one projection per required gender/standards context, retaining each band's common meet set. Ungrouped CSV remains the current-view download.
- **Observable result:** Download contains the same selected result set as Group Times and excludes hidden tenant or scope data.
- **State change:** None.
- **Key files:** `src/swimresults/results/groups/web.py`, `src/swimresults/results/groups/service.py`, `src/swimresults/results/exports/service.py`, `src/swimresults/results/exports/repository.py`, `src/swimresults/results/exports/models.py`, `templates/spreadsheet.html`, `static/sheet.js`, `tests/test_spreadsheet_service.py`, `tests/test_webapp.py`, `tests/test_championship_age_integration.py`.

## Standards and relays

### F27 — View time-standard and qualification context

- **Actor:** User permitted to view the underlying result.
- **Entry point:** Individual Times, Group Times inspector/grid, swimmer analysis, and `/api/v1/standards`; club administrators manage collections under Manage → Your Standards.
- **Preconditions:** Result has enough course, age, gender, stroke, and distance data to resolve a standard.
- **Inputs:** Result identity and applicable age/championship context.
- **Logic:**
  1. Standard lookup uses exact course, gender, age band, distance, and stroke dimensions.
  2. Championship qualification uses the configured championship calendar and age basis.
     Individual Times and analysis points show historical achievement using the championship-based age group for the official swim date and the published edition applicable on that date. The saved assignment takes precedence when present. Older swims can derive the group from birth date and the season’s championship cutoff. Missing group or cut evidence leaves the achievement unavailable. Explicit club corrections re-evaluate only swims within their applicable result seasons, preserving every stored swim fact. Coach-entered undated previous bests use the selected comparison season.
  3. The relay solver and display consumers read classifications; they do not rewrite result times.
  4. Missing standard rows produce an unclassified result rather than a fabricated cut.
  5. Manage lists the shared reference collections and club-owned collections with Apply, View, and trash actions with confirmed deletion. New standard asks for a name and export-style age/gender selections before opening attached SCY/SCM/LCM and age/gender tabs. A plus beside age tabs adds unselected scopes without losing drafts; separate close controls confirm removing all three course tables for an age/gender. Save sits beside the title; Add achievement sits beside course tabs. Achievement rows have custom names, optional event times, and color plus combinable bold/italic/underline styling. Named visual choices include the app presets, No color, and the exact 80-color Sheets grid; saves validate all tables atomically and reject stale revisions. Keyboard tab/color navigation and confirmed discard protect drafts; deletion stays beside achievement names during scrolling.
  6. Enabled collections control comparisons for their applicable result seasons, reference rows, analysis lines and undated manual previous bests. Explicit club corrections also recalculate matching recorded-date achievements. Current labels use the fastest qualifying cut across applicable enabled tables; current club badges, reference rows and chart lines carry saved appearance. Individual Times and analysis points show the recorded-date edition and applicable correction appearance. Group Times and workbook colors show the result against cuts applicable to the selected sheet and its saved roster age group. Illinois Regional and Age Group qualifications remain separate; when both qualify, Age Groups/Championships presentation takes precedence. Exact-age custom cuts retain their scope, including empty-result views. Illinois youth Age Groups/Regionals are one managed collection. Copy and edit preserves scopes and qualification levels in a club draft and allows disjoint applied season versions, retaining a published fallback outside correction ranges. No color preserves the underlying achieved fill; palette presets match the existing B–AAAA colors. Reference and club collections share explicit appearance metadata and the same tinted badge treatment; editor, Group Times and Excel fills use that same palette, with matching chart colors. Removing references affects the current club only and exposes Recover in a bounded deleted-standards disclosure; deleting custom collections removes their owned tables. Meet event catalogs do not depend on enabled standards.
- **Observable result:** Historical labels agree across Individual Times and analysis points. Group Times and workbook fills use the same comparison for current-season swims and Previous Bests. Analysis standard lines and gap guidance use current cuts only; they never add younger-age or historical-edition standard lines. Current club comparisons remain separately labeled; recorded-date corrections expose their applied version and revision in the historical basis.
- **State change:** Result reads are read-only; Manage saves club-owned collection settings and tables.
- **Key files:** `src/swimresults/results/standards/service.py`, `src/swimresults/results/standards/models.py`, `src/swimresults/results/standards/loader.py`, `src/swimresults/results/standards/queries.py`, `src/swimresults/shared/championship_calendar.py`, `src/swimresults/shared/time_utils.py`, `resources/standards.sqlite`, `static/results.js`, `static/sheet.js`, `static/analysis.js`, `templates/standards.html`, `static/standards.js`, `tests/test_club_standards.py`, `tests/test_standards_service.py`, `tests/test_championship_age_integration.py`, `tests/test_real_hy3_pipeline.py`.

### F28 — Generate and adjust relay lineups

- **Actor:** Authenticated coach, admin, or owner.
- **Entry point:** `/club/<slug>/relays` and `/club/<slug>/api/v1/reports/relays`.
- **Preconditions:** The exact current course-season roster is configured and contains eligible swimmers. No previous-roster fallback.
- **Inputs:** Pool course (SCY/SCM/LCM), gender, age group, relay type, included/excluded swimmers, and optional custom freestyle times. There is no season filter.
- **Logic:**
  1. Use current roster membership and the fastest positive individual time per swimmer/stroke from **any result season**, within the chosen pool course. Freestyle suggestions select eligible legs from those times.
  2. Medley suggestions assign one swimmer per stroke.
  3. Medley search retains at most the best four candidates per stroke, so at most 256 assignments are evaluated.
  4. A swimmer cannot occupy multiple legs in one lineup.
  5. Browser edits are what-if state and do not overwrite meet entries or result times. Estimated flying-start splits subtract 0.5 seconds after the lead-off; the page discloses this assumption.
  6. Candidate history is bounded before ranking by the exact authorized roster, saved seasonal groups, actual pool course, leg distance and eligible positive individual strokes. The latest applicable manual effective season wins over older manual entries; future manual seasons are excluded. An equal-or-faster eligible official individual swim on the same actual course supersedes it. Winner-only title resolution retains the exact linked source contribution and does not discard a swim without meet metadata.
- **Observable result:** User sees the fastest valid suggestion and valid alternates; editor changes recalculate the displayed lineup.
- **State change:** Browser editor state only.
- **Key files:** `src/swimresults/results/relays/web.py`, `src/swimresults/results/relays/service.py`, `src/swimresults/results/relays/models.py`, `templates/relays.html`, `static/relays.js`, `tests/test_relays_service.py`, `tests/test_browser_workflows.py`, `tests/test_real_hy3_pipeline.py`.

## Family Access

### F29 — Create a read-only family link

- **Actor:** Coach, admin, or owner.
- **Entry point:** `/club/<slug>/share-links` or `POST /club/<slug>/api/v1/access/family-links`.
- **Preconditions:** Submitted scope values are valid for the creator's own access.
- **Inputs:** Label, results-page scope, optional season, optional gender, optional age group, and expiration choice.
- **Logic:**
  1. Server validates CSRF, requested view scope, season, gender, age group, and expiration.
  2. Created link stores a token hash for lookup and token plaintext for later display.
  3. The link grants read-only access no broader than its stored restrictions.
  4. Both creation surfaces default to a true no-expiration value stored as `NULL` and rendered as **Never**.
- **Observable result:** Family Access lists the link's URL, scope, active/revoked state, expiration, and last-use time.
- **State change:** Share-link record and audit record.
- **Key files:** `src/swimresults/access/family_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `src/swimresults/shared/roster_scope.py`, `templates/share_links.html`, `templates/_context_share.html`, `static/share.js`, `tests/test_auth_service.py`, `tests/test_auth_repository.py`, `tests/test_webapp.py`.

### F30 — Open a family link

- **Actor:** Family user.
- **Entry point:** `/club/<slug>/share/access/<token>`.
- **Preconditions:** Token exists, is not revoked, and is not expired.
- **Inputs:** Share token.
- **Logic:**
  1. Valid token starts a restricted family session and records last use for an unauthenticated visitor. Returning access survives the coach seven-day timeout and browser restarts until link expiry/revocation, subject to browser cookie retention.
  2. Session opens only the stored Individual Times or Group Times scope.
  3. Stored season, gender, and age restrictions are enforced on page data and APIs.
  4. State-changing roster, meet, entry, import, account, share, and administration routes remain forbidden.
  5. Invalid, expired, or revoked token does not authorize access.
  6. A coach/admin preview retains that identity, applies the live family scope to reads and controls, denies writes, and offers Return to coach instead of logout; returning preserves the account and works after link revocation.
- **Observable result:** Family user sees only permitted result data and no writable club controls.
- **State change:** Restricted session and share-link last-used timestamp.
- **Key files:** `src/swimresults/access/family_web.py`, `src/swimresults/access/session_security.py`, `src/swimresults/shared/roster_scope.py`, `src/swimresults/athletes/web.py`, `src/swimresults/results/groups/web.py`, `templates/index.html`, `templates/spreadsheet.html`, `static/results.js`, `static/sheet.js`, `tests/test_routes_auth_matrix.py`, `tests/test_webapp.py`, `tests/test_web_security.py`.

### F31 — Revoke a family link

- **Actor:** Coach, admin, or owner.
- **Entry point:** `/club/<slug>/share-links/<share_link_id>/revoke`.
- **Preconditions:** Share link belongs to the current club.
- **Inputs:** Share-link ID and CSRF token.
- **Logic:** Revocation sets the link's revocation timestamp; it does not delete the management record.
- **Observable result:** Link displays as revoked and no longer authorizes current or future family access.
- **State change:** Share-link revocation state and audit record.
- **Key files:** `src/swimresults/access/family_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `templates/share_links.html`, `static/share.js`, `tests/test_feature_acceptance.py`, `tests/test_webapp.py`.

## Help and administration

### F32 — Follow the Quick Tour

- **Actor:** Authenticated coach or family user.
- **Entry point:** `/club/<slug>/help`.
- **Preconditions:** Valid club or family session.
- **Inputs:** Tour navigation controls.
- **Logic:**
  1. Coach sessions receive the coach workflow covering roster setup, results, Group Times, and family sharing.
  2. Family sessions receive the read-only result workflow.
  3. Tour controls change the visible step without changing club data.
- **Observable result:** The number, labels, and destinations of steps match the session type.
- **State change:** Browser tour state only.
- **Key files:** `src/swimresults/access/web.py`, `templates/help.html`, `templates/base.html`, `static/walkthrough.js`, `static/app.css`, `tests/test_routes_auth_matrix.py`, `tests/test_webapp.py`.

### F33 — Approve and manage club coaches

- **Actor:** Club admin or owner.
- **Entry point:** `/club/<slug>/manage` and its coach action routes.
- **Preconditions:** Target account belongs to the current club; actor has permission for the requested role change.
- **Inputs:** Account, action (`approve`, `deny`, `role`, `remove`, or `scope`), role, gender scope, and age-group scope.
- **Logic:**
  1. Manage offers Search settings and section navigation for Current season, Club branding and appearance, Club details, Your standards, and Coach accounts. Search and switching use already-authorized browser data without requests. Section URLs survive refresh and browser history; successful account actions return to Coach accounts, while standards saves return to Your standards.
  2. Approve activates a verified pending account.
  3. Deny removes the pending account according to account lifecycle rules.
  4. Role changes accept only supported club roles.
  5. Scope changes constrain backend reads and writes on subsequent requests.
  6. An admin cannot modify accounts outside the current club.
- **Observable result:** Manage page shows the account's new status, role, and scopes; forbidden operations return an authorization error.
- **State change:** Coach account/role/scope records and audit events.
- **Key files:** `src/swimresults/admin/members_web.py`, `src/swimresults/access/service.py`, `src/swimresults/access/repository.py`, `src/swimresults/access/session_security.py`, `src/swimresults/shared/roster_scope.py`, `templates/club_manage.html`, `static/manage.js`, `static/dynamic_pages.js`, `static/auth.js`, `tests/test_auth_service.py`, `tests/test_routes_auth_matrix.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`.

### F34 — Manage clubs and accounts globally

- **Actor:** Owner.
- **Entry point:** `/admin`, `/admin/clubs/new`, and `/admin/clubs/<slug>/edit`.
- **Preconditions:** Valid owner session.
- **Inputs:** Club display/public configuration and global coach actions.
- **Logic:**
  1. Owner creates a club with a stable namespace and public routing configuration.
  2. Editing public slug/name does not rename the stable tenant namespace.
  3. Deactivation removes a club from active selection without merging its data into another club.
  4. Delete follows service safeguards and removes only the selected non-protected club.
  5. Owner coach actions apply to the selected account and club.
  6. Each club row links the owner-only unlinked-result-source review from the global control plane.
  7. The searchable Admin sidebar groups Clubs, Coach accounts, Activity, and Diagnostics.
- **Observable result:** Owner console lists updated clubs/accounts while normal club pages continue to resolve to isolated data.
- **State change:** Club registry/configuration, account state, and audit events.
- **Key files:** `src/swimresults/admin/members_web.py`, `src/swimresults/admin/web.py`, `src/swimresults/admin/service.py`, `src/swimresults/clubs/service.py`, `src/swimresults/clubs/repository.py`, `src/swimresults/platform/tenants.py`, `templates/admin_dashboard.html`, `templates/admin_club_form.html`, `tests/test_routes_auth_matrix.py`, `tests/test_shared_athletes.py`, `tests/test_webapp.py`, `tests/test_infra_database.py`.

### F35 — Review diagnostics and runtime health

- **Actor:** Owner for detailed diagnostics; anonymous probe for minimal health response.
- **Entry point:** `/admin/diagnostics`, `/admin/diagnostics/metrics`, and the public health route.
- **Preconditions:** Owner session for detailed data.
- **Inputs:** Optional browser sampling action for response-time metrics.
- **Logic:**
  1. Detailed diagnostics read runtime measurements, database sizes, tenant counts, and failure information.
  2. Metrics sampling updates while Diagnostics is visible and stops when the owner leaves.
  3. Public health response exposes readiness only and omits owner diagnostic details.
  4. Diagnostics summarizes recent rate limits and environment-file probes by IP. Scrolling the audit and crash log loads older retained records.
- **Observable result:** Owner sees current diagnostic values; non-owner sessions cannot access the page.
- **State change:** Runtime metrics/crash records where configured; health probe itself does not migrate or mutate schema.
- **Key files:** `src/swimresults/admin/web.py`, `src/swimresults/admin/service.py`, `src/swimresults/platform/runtime_metrics.py`, `src/swimresults/platform/health.py`, `templates/admin_diagnostics.html`, `static/diagnostics.js`, `tests/test_runtime_metrics.py`, `tests/test_health.py`, `tests/test_browser_workflows.py`.

### F36 — Review application activity

- **Actor:** System; owner is the operational consumer.
- **Entry point:** Admin → Activity. Committed domain changes, spreadsheet downloads, and import outcomes supply entries.
- **Preconditions:** An audited action succeeds or reaches the explicitly logged security outcome.
- **Inputs:** Trusted actor identity, club, action, category, request metadata, and action-specific metadata.
- **Logic:**
  1. Audit actor and client address come from trusted session/request handling, not arbitrary form fields.
  2. Events remain associated with the action's club or global owner context.
  3. Audit logging does not replace the domain transaction's authorization checks.
  4. The owner filters by actor, club, action, and UTC date range. Scrolling loads older retained entries.
  5. Audit writes run after the change and use a separate connection. Audit failures go to the backend log and the original action keeps its outcome.
- **Observable result:** The owner can trace changes, spreadsheet generation, and import outcomes. Routine page views are absent from Activity.
- **State change:** Audit-log row.
- **Key files:** `src/swimresults/admin/audit/`, `templates/admin_activity.html`, `static/admin_audit.js`, domain web adapters, `src/swimresults/imports/worker.py`, `tests/test_admin_activity.py`, `tests/test_submission_api.py`.

## Safety, errors, and accessibility

### F37 — Receive recoverable error responses

- **Actor:** Any visitor or authenticated user.
- **Entry point:** Missing route, oversized upload, or unhandled server failure.
- **Preconditions:** Request reaches the corresponding error condition.
- **Inputs:** Failing request.
- **Logic:**
  1. Browser 404 renders a missing-page response with a route back to the site.
  2. API 404 returns an API-appropriate error response.
  3. Upload-limit failure renders the configured 413 response.
  4. Unexpected errors render a generic 500 response and do not expose stack traces or secrets.
- **Observable result:** User receives the correct status code and a practical recovery path.
- **State change:** Crash/runtime record when configured; no domain write from the failed operation.
- **Key files:** `src/swimresults/runtime/factory.py`, `templates/404.html`, `templates/413.html`, `templates/500.html`, `static/app.css`, `tests/test_feature_acceptance.py`, `tests/test_web_security.py`, `tests/test_webapp.py`.

### F38 — Enforce protected forms, sessions, and uploads

- **Actor:** System for every request.
- **Entry point:** All state-changing browser routes and protected authentication/upload routes.
- **Preconditions:** None.
- **Inputs:** CSRF token, session cookie, client request rate, and uploaded body/archive.
- **Logic:**
  1. Every state-changing browser route rejects a missing or invalid CSRF token.
  2. Authentication and share-entry endpoints apply configured rate limits.
  3. Session cookies and session validation apply configured security policy.
  4. Upload request and archive limits are enforced before unsafe parsing.
  5. Authorization is checked server-side after session resolution.
- **Observable result:** Valid requests proceed. Invalid request/CSRF data returns 400; forbidden access returns 403; an oversized body returns 413; rate-limit exhaustion returns 429. No rejected request commits a partial domain change.
- **State change:** Rate-limit/session/audit state only when applicable.
- **Key files:** `src/swimresults/access/session_security.py`, `src/swimresults/shared/web_security.py`, `src/swimresults/imports/upload.py`, `src/swimresults/runtime/config.py`, `src/swimresults/runtime/factory.py`, `static/lib.js`, `tests/test_web_security.py`, `tests/test_server_config.py`, `tests/test_webapp.py`.

### F39 — Use keyboard and mobile-friendly controls

- **Actor:** Any website user.
- **Entry point:** Shared layout, navigation, dialogs, filters, tables, and data workspaces.
- **Preconditions:** JavaScript and CSS assets load under the configured CSP.
- **Inputs:** Keyboard, pointer, touch, and viewport size.
- **Logic:**
  1. Skip navigation moves focus to main content.
  2. Dialogs expose labels and close controls; Escape or the supported close action dismisses them.
  3. Mobile navigation transfers focus into the drawer and returns focus to its trigger on close.
  4. Interactive pages use Alpine handlers and external scripts; inline scripts and `onclick` handlers are not required.
  5. Page-level workspaces own scrolling with `flex: 1`, `min-height: 0`, and an explicit overflow region.
- **Observable result:** Core workflows remain operable by keyboard and at mobile viewport sizes without horizontal page overflow or inaccessible controls.
- **State change:** Browser focus, dialog, and layout state only.
- **Key files:** `templates/base.html`, page templates, `static/lib.js`, `static/nav.js`, `static/app.css`, `static/sheet.css`, `tests/test_browser_workflows.py`.

## Feature-to-code index

| Feature area | Primary implementation |
| --- | --- |
| Authentication, roles, coach management, family links | `src/swimresults/access/` |
| Club selection and dashboard | `src/swimresults/clubs/dashboard/`, `src/swimresults/clubs/`, `src/swimresults/platform/tenants.py` |
| Seasonal roster and archive | `src/swimresults/athletes/rosters/`, `src/swimresults/athletes/` |
| Meet planning, programs, and entries | `src/swimresults/meets/`, `src/swimresults/results/groups/` |
| Result upload and identity resolution | `src/swimresults/imports/`, `src/swimresults/imports/formats/` |
| Individual Times | `src/swimresults/athletes/`, `src/swimresults/results/standards/` |
| Swimmer analysis | `src/swimresults/athletes/history.py`, `src/swimresults/results/standards/` |
| Group Times and exports | `src/swimresults/results/groups/`, `src/swimresults/results/exports/` |
| Relay Builder | `src/swimresults/results/relays/` |
| Owner console and diagnostics | `src/swimresults/admin/`, `src/swimresults/clubs/`, `src/swimresults/platform/` |
| Audit records | `src/swimresults/admin/audit/` |
| Tenant isolation | `src/swimresults/platform/club_routing.py`, `src/swimresults/platform/request_db.py`, `src/swimresults/platform/club_namespace.py` |

## Cleanup acceptance additions

F19 confirmation is atomic per file: identity decisions, new planned meet, results, roster evidence, source link and successful review record commit together; a failed file rolls back independently from prior successful batch files. F20 completed review and completion totals work with the source file removed. F14 deletion retains bounded audit/review history and preserves duplicate swims supported by another source. F23 uses `swimmer.detail` with the same scoped result rows, historical ages and standards; the browser computes PB milestones/age guides once. All read APIs use versioned resource endpoints backed by the registered query layer; see [query-api.md](query-api.md).


## Structural reform additions

### F40 — Resume durable result work

Uploads persist unique source/parser jobs before reading begins. The backend-owned processor parses outside the write transaction, saves a private normalized artifact and review, and applies confirmed files atomically. Users can leave/reload, cancel eligible work, retry failures, and use the explicit reprocess API when needed. Upload byte progress is measured; internal parsing remains indeterminate. Completed snapshots survive source removal. See `src/swimresults/imports/worker.py`, `src/swimresults/imports/application.py`, `src/swimresults/imports/web.py`, `tests/test_import_worker.py`.

### F41 — Transfer a canonical athlete

System owners preview origin swimmer, destination club/season roster, effective date and history policy at `/admin/athletes/transfers`. Confirmation records membership periods and a snapshot grant of existing history only when explicitly selected. It creates no new athlete/result facts. Origin history remains intact; destination family/coach scope still applies. Future transfers are not scheduled automatically. See `src/swimresults/athletes/transfers/`, `tests/test_shared_athletes.py`.

### F42 — Sign in globally or choose a registration club

`/login` accepts email and password once, opens the matching club directly when unambiguous, and offers a club choice only after the credentials match multiple eligible memberships. The retired `/club/<slug>/login` route redirects to this unified entry point. The public root contains no club table; `/signup` provides the searchable registration-club table, and the selected club's form uses the same credential-field and password-visibility system as sign-in while retaining its domain/approval policy. Family links retain their direct scoped flow. See `src/swimresults/access/web.py`, `templates/login.html`, `templates/login_account_choice.html`, `templates/entry_signup.html`, `templates/signup.html`, `static/auth.js`, `tests/test_entry_pages.py`, `tests/test_browser_workflows.py`.

The owner-only unlinked-source preview is linked from each club row in the global Admin Console, not tenant coaching pages.

Cancelled uploads can reuse their normalized artifact after being uploaded under a new filename. Application binds identity evidence to the current retained source so matching results, historical roster membership and swimmer history are persisted together.

Re-upload after meet deletion: a completed submission whose latest import run is deleted returns to unapproved review when its file is uploaded again. The upload command refreshes the source location and meet context, reuses the saved parser artifact, and clears prior approval. Intact completed imports remain deduplicated; reviewing does not restore a meet until confirmation.

## Coach audit refinements (September 2026)

Global password recovery opens a club picker. The five-step coach tour begins with roster setup and describes HY3, MDB and ZIP imports. Roster CSV/XLSX guidance includes a downloadable header template. Uploaded season setup/correction first validates a replacement inside a rolled-back transaction, presents profile/member counts, then requires a signed, account/club/roster-bound confirmation before committing; membership changes since review require another review. Manual roster editing and roster copy retain their existing preview/save workflow.

Meet detail counts the entries visible in the scoped grid. Home shows saved planned entries for upcoming unlinked meets and “Results added” once linked. Entry columns always use the full course-valid event catalog. Open results carries the fixed roster/result season and linked meet IDs into the shared Individual Times framework, lists only meet participants with valid-result counts, removes general results controls, and provides one return-to-meet action.

Quick Share blocks multiple age groups and incomplete group scope; wider access requires an explicit choice in Family Access. A single group link covers its year, gender and age group across Short and Long Course; the recipient preview states this. Analysis, Quick Share and relay editing use native modal dialogs.

### F43 — Customize club branding and appearance

- **Actor:** Club admin or owner.
- **Entry point:** Manage → Club branding and appearance (`?section=branding`).
- **Preconditions:** Current club and manager permissions.
- **Inputs:** Club display name, short name, logo, named preset theme, save/reset and current revision.
- **Logic:** Preview changes locally. Save validates names, theme, image size/format, and revision, then updates canonical name and owned settings atomically. Reset restores appearance defaults and removes the logo while retaining display name. Club scope prevents another club's writes.
- **Observable result:** Names/logo/theme apply to coach and family pages with readable controls; shared achievement colors remain independent. Save/reset use shell navigation without document reloads.
- **State change:** Club display name and revisioned `club_branding` row.
- **Key files:** `clubs/branding/`, `shared/branding.py`, `_branding_settings.html`, `base.html`, `static/manage.js`, `tests/test_club_settings.py` and browser workflows.

### F44 — Invite and cancel full-access coach signup

- **Actor:** Club admin or owner sends/cancels; invited recipient accepts.
- **Entry point:** Manage → Coach accounts → Invite a coach; emailed `/club/<slug>/invite/<token>`.
- **Preconditions:** Recipient has no account/pending invitation in the club; email sending is configured.
- **Inputs:** Recipient email; password and confirmation through valid invitation; cancel action with CSRF.
- **Logic:** Any email domain is allowed for invitations. Link is club/email-bound, expires after seven days, and is consumed only when account creation succeeds. Acceptance creates a verified active coach with full scopes, not an admin. Existing accounts cannot be promoted or overwritten. Cancel, expiry, reuse, wrong club, or send failure denies signup. Ordinary registration keeps its existing checks.
- **Observable result:** Email contains Create account. Manage shows invitation state and contextual cancellation; successful signup signs in with full coach access.
- **State change:** Hashed invitation lifecycle and atomically created coach account; security audit events.
- **Key files:** `access/invitations/`, `access/email.py`, `shared/invitations.py`, `invitation_signup.html`, `club_manage.html`, and settings/browser tests.


### F45 — Club codes and signup domains

- **Actor:** Club admin or owner.
- **Entry point:** Manage → Club details.
- **Inputs:** Comma-separated club codes and email domains; current update timestamp.
- **Logic:** Shared club validation normalizes codes/domains and rejects invalid or stale writes. Save refreshes the runtime tenant registry, so new imports and registrations use the saved rules immediately. Empty domains require invitations. Existing memberships and personal email changes are unaffected.
- **Key files:** `clubs/repository.py`, `clubs/service.py`, `clubs/settings_web.py`, `_club_configuration.html`, account settings integration/browser tests.

### F46 — Personal account settings

- **Actor:** Signed-in coach, club admin or owner, including verified read-only coaches.
- **Entry point:** Account name/icon → Account settings; mobile account link.
- **Inputs:** Optional display name, new email/current password, or current/new/confirmed password.
- **Logic:** Self-account ID comes from the refreshed session. Settings apply to this club membership. Email allows any domain and requires an email-bound 24-hour confirmation link; resend/cancel/failure/password change invalidate older links. Confirmation changes only the email and verified timestamp, retaining identity/role/scopes. Password/email changes advance credential revision, invalidate outstanding reset/change tokens, and revoke other sessions. A successful password change retains the current session. Bootstrap login preserves its materialized account ID and never overwrites personal credentials.
- **Observable result:** Shared searchable settings layout; name in navigation; pending email cancellation; explicit confirmation; no document reload after normal saves.
- **Key files:** `access/profile/`, `shared/account_settings.py`, account templates, `session_security.py`, auth repositories/adapters, `static/manage.js`, integration/browser tests.

### Current age and seasonal groups

Current numeric age advances at midnight in fixed UTC−05:00, with startup catch-up for missed days. A Roster profile shows this value and refreshes while visible without replaying swim history. Imported fallback ages are identified when DOB is unavailable.

Seasonal group labels, filters and coach scope use saved championship-based assignments for the selected seasonal roster, including multiple groups when cutoffs differ. Birthdays and rejoining the same season preserve those assignments. Saving a verified birthdate through Edit swimmer refreshes that swimmer’s assignments for every season, including completed seasons. Individual Times and analysis can show a different historical grade against the original season’s cuts, and Group Times and Excel use the corrected selected-season age immediately. Individual Times performs no birthday-only reads or renders. Unknown assignments remain visible in unrestricted rosters and fail closed under group restrictions. Meet-date eligibility and recorded swim ages retain their own meanings.

Club standards have inclusive applicable result seasons. Coaches can correct a season version, inspect revision summaries, or create a later season version without changing earlier cuts. Individual Times and analysis points apply corrections for the season of the official swim. Group Times and workbook styling apply corrections for the selected sheet season, including on Previous Bests. Swim facts and published reference cuts remain unchanged. Overlapping enabled versions are rejected. See [standards corrections](historical-standards.md).

Global and club standards share inclusive applicable-season fields. Global collections show the same range controls read-only; Copy and edit inherits the range into an editable club collection.
