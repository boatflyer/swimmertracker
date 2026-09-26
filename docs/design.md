# Product and interaction design

This document describes the current product structure and UI contract implemented by the active templates and JavaScript. It is a reference for consistent changes, not a historical design diary. Current requested changes and known mismatches live in [`bugs.md`](bugs.md); when one is implemented, update this baseline.

## Product goal

Give coaches one reliable workflow from roster and meet planning through imported results, review, export, and family access, while keeping family views simple and read-only.

The app should answer these questions quickly:

- Who is on this course-season roster?
- What meets are planned, who is entered, and are results still missing?
- What has one swimmer done, improved, or qualified for?
- What does an age/gender group look like across events and meets?
- Which imported identities need coach judgment?
- What exact result view can a family safely see?

## Navigation and terminology

Coach navigation is intentionally small:

| Navigation | Purpose |
| --- | --- |
| **Home** | Current course-season status, next action, recent/upcoming meets, shortcuts |
| **Meets** | Plan meets, edit programs/entries, import/link results, export entries |
| **Roster** | View historical/current course-season membership; edit the current roster |
| **Team Results** | Workspace containing **Individual Times** and **Group Times** |
| **More → Relay Builder · Experimental** | Estimated free/medley lineups |
| **More → Family Access** | Create, copy, filter, and revoke read-only links |
| **More → Manage Club** | Club admin/owner account approvals and permissions |
| **More → Quick Tour** | Short coach/family walkthrough |

Global owners also receive **Admin** and, outside a club, **Diagnostics** plus an **Open Club** menu.

Use these user-facing terms consistently:

- **Individual Times**, not Results page or swimmer inspector in visible copy.
- **Group Times**, not spreadsheet except where a file format is literally discussed.
- **Family Access**, not share-link manager in visible headings.
- **Import meet results**, covering HY3 and Meet Manager; do not label the whole workflow HY3-only.
- **Course season** for a saved roster choice such as `2026-2027 Short Course`.
- A **season year** runs September through August. A **course-season roster** is one exact season year plus `Short Course` or `Long Course`; it is not the same thing as a result's pool course (`SCY`, `SCM`, or `LCM`).
- Short Course becomes available August 1. Long Course becomes available March 1, one month before its April 1 competition start. Do not display a later course season before its availability date.
- **Planned meet** only in internal/technical text; visible UI normally says **meet**.
- **USA Swimming ID**, **DOB**, **SCY**, **SCM**, **LCM**.

Keep **Relay Builder · Experimental** marked experimental until its estimates and workflow are explicitly promoted.

## Core workflow

### 1. Configure the course-season roster

Home should make an unconfigured current roster the first task. Setup supports either:

- uploading a strict CSV/XLSX roster; or
- copying an earlier course-season roster and reviewing the resulting membership.

The edit screen needs a large, searchable preview because roster changes affect every downstream surface. The current roster is editable; historical rosters are reference views. Durable swimmer history survives course-season membership changes.

Required strict import identity fields are First Name, Last Name, DOB, Gender, and USA Swimming ID. Manual add/edit uses the same identity expectations. Error messages should identify missing/conflicting rows without exposing unrelated private identity data.

Archive is the current preservation mechanism: it hides a swimmer from active views without deleting past results or historical memberships. Archive history and restoration are owner-only. Any future roster-removal redesign must preserve those same history guarantees.

### 2. Plan a meet

Meets is the calendar/work queue. The list supports status filtering and two creation paths from the same surface. Each meet workspace prioritizes:

1. meet status and date;
2. course, location, entry deadline, entry/result readiness;
3. visible actions such as Edit meet, Mark entries, and Add results;
4. saved imports and meet information;
5. destructive actions in a quieter overflow area.

A meet may use the full event catalog or a selected program. Entry editing occurs in Group Times so the same swimmer/event grid can show saved selections, seed data, and existing times. Search, gender/age filtering, entered-only filtering, clear filters, unsaved-change warnings, and return-to-meet context are part of the workflow.

### 3. Import results

Import accepts direct HY3/MDB files or supported ZIPs. The flow should feel like one staged task:

1. choose file(s), optionally from a meet workspace;
2. inspect parsed meet/team/file metadata;
3. accept automatic identity matches and review only ambiguous/unaffiliated rows;
4. confirm import and optional planned-meet link;
5. see a saved-file/import summary with a clear route back to the meet or imports page.

The file chooser accepts at most 100 selected files and 100 MB total. It should reject unsupported, empty, over-count, or oversized selections before submission and explain the exact reason in the page. Server validation repeats those checks, including ZIP-expanded file count and bytes. Upload copy should disclose the 5 MB/s transfer pacing so a large valid batch does not appear stalled.

The upload page shows one Files in progress bar with a count and a Review files in progress action. Completed and cancelled files are excluded. Review one meet pane at a time with Previous/Next navigation, keeping each source file's target and unsaved choices independent. Add only this meet confirms the current pane; Do not add this meet cancels that pending submission without removing prior results. Either action advances and scrolls to a remaining pane; navigation disables directions with no unreviewed meets. A stale review keeps current choices and scrolls to a visible error before explicit retry. New club swimmers default to Create new swimmer. Keep the import and choose-file actions on a compact elevated bar pinned above the bottom edge, with enough reserved scroll space for the final review content to clear it. Leaving through Back to meet(s) or Choose a different file requires confirmation because review choices are not saved yet. Any active review omits the broader Past result files list.

Automatic matching may rely on a remembered decision, exact USA Swimming ID, or one exact roster name. Fuzzy candidates are suggestions, never silent matches. Other teams in multi-team files should stay out of the club unless the workflow explicitly resolves an unaffiliated swimmer.

Use format-neutral copy such as **meet file**, **import**, and **source file** except where the user needs a specific HY3/MDB/backup constraint.

### 4. Review Team Results

Team Results is one workspace with two cached views and tab-like navigation.

#### Individual Times

The left side represents the complete selected course-season roster in predictable suffix-aware last-name order, including swimmers with no results. Filters include roster season/course, gender, age group, search, meet multiselect, event search, and course-specific Personal Bests.

Selecting a swimmer reveals event/result history and links into analysis. URL parameters support deep links to filters and a selected swimmer. On narrow screens, results become stacked cards rather than requiring a wide horizontal table.

Quick Share scopes the roster filters, not merely the currently open swimmer. Copy must say this clearly so a coach does not accidentally believe a swimmer-only link was created.

#### Group Times

Group Times arranges swimmers by event and meet and can include multiple selected age groups. The season/course, gender, and age-group controls determine the sheet; empty required choices should show an instructional state rather than stale data.

The grid supports:

- selected-roster blank rows and actual results;
- current/previous best context, with coach/admin editing from the Previous Best inspector;
- prelim/final/swim-off history in the inspector while the headline cell remains the meet's fastest swim;
- national standard and Illinois cut presentation;
- keyboard navigation and a dismissible inspector;
- virtualization for large result grids;
- browser/export parity for meet eligibility and swimmer ordering.

Exports are available once a valid export season/course context exists, even before a screen sheet has been generated. Current-view XLSX and CSV ZIP exports must retain reference rows, qualifier styling, swimmer boundaries, and the same selected roster/eligibility rules as the browser.

Editing a Previous Best asks only for a time. Copy must state that the saved value has no meet or date, appears only in PB views, carries forward to later sheets, and is superseded by an equal-or-faster official swim. Family links can read the resulting projections but never see the edit control.

The current implementation can restore per-club local selections and can carry explicit filter context across Team Results URLs. Requested changes to filter persistence are tracked in `docs/bugs.md`; do not silently redefine that behavior in unrelated work.

### 5. Analyze a swimmer

Analysis is opened from a swimmer/event context. It should show:

- event/course selector;
- chronological trend chart;
- absolute personal best and improvement context;
- hover/touch details for meet, round, date, and time;
- standards/cut reference lines when meaningful;
- age-up markers and goal-time guidance;
- a table that retains multiple rounds/swims.

Same-day swims must remain distinguishable. Only the absolute fastest swim gets the final PB emphasis, while cumulative milestone PBs may still be represented in history.

### 6. Share with families

Family Access creates a bearer link for one of three scopes:

- Individual Times, optionally filtered by gender and one age group;
- all Group Times;
- one year/gender/age-group Group Times view across Short and Long Course.

The creation flow should state exactly what is and is not shared, default to **Never** when that is the product decision, show Copy + Done after creation, and keep existing live URLs retrievable. Manage Links/Family Access lists active/revoked/expired state, scope, created/expiry/last-used times, URL availability, and a revoke action.

Family navigation contains only the allowed result view, Quick Tour, club context, and End Session. Families never see coach edit/upload/admin controls.

## Page-level design rules

### Sign in

- Keep the unified sign-in card focused on email, password, the primary sign-in action, and one account-signup link.
- Resolve the club from valid credentials. Ask for a club only when the same credentials match more than one eligible membership.
- The password visibility control is an accessible eye icon embedded in the password field and must survive dynamic navigation.
- Authentication errors and account-status messages appear above the form without changing the compact default state.

### Registration

- Keep the public root free of club listings; it is a compact gateway to global sign-in or registration.
- Present active registration clubs in a semantic, locally searchable table at `/signup`. Filtering must not issue requests or alter tenant scope.
- Keep the selected-club registration form visually consistent with sign-in, show its allowed email domains beside the email field, and provide independent accessible eye controls for password and confirmation.
- Preserve a clear route back to the registration club directory and global sign-in across direct and dynamic navigation.

### Home

- Show the full course-season label, not an ambiguous year.
- If setup is required, lead with roster setup.
- Render **Next action** only for a real actionable reminder.
- Keep upcoming/recent meet links compact and status-oriented.
- Shortcuts should describe outcomes, not internal module names.

### Meets

- Keep list filters and creation actions visible without hiding the table/workspace behind a decorative fold.
- Treat the meet workspace as the center for program, entries, imports, and results follow-up.
- Primary actions are visible; destructive actions remain confirmed and visually secondary.
- Saving should return to a predictable state and preserve explicit origin/return context.

### Roster

- Show the selected course-season in the heading/control.
- Historical membership is read-only; current membership exposes add/edit/import/bulk actions according to permissions.
- Search, gender/age filtering, last-name sorting, continuous scroll, selection count, and explicit bulk confirmation must work together.
- Identity detail should use dialogs/panels with clear Cancel/Save and focused error summaries.

### Imports

- Use the standard padded, scrollable content container.
- Show filename, format/version where known, meet metadata, source teams, automatic decisions, and attention count.
- Long server paths should not be the primary visible label.
- Saved-file review should show whether the file was imported, linked, duplicated, failed, or still needs attention.

### Admin and diagnostics

- Club admins manage only their selected club.
- Global owners see all clubs, owner-safe account controls, club configuration, and Diagnostics.
- Diagnostics metrics update without a full refresh and clearly separate process/runtime data, database summaries, and audit entries.
- Never expose diagnostics to ordinary coaches or families.

## Interaction system

### Dynamic navigation

Same-origin links and forms normally update the page shell without a full document reload. Downloads remain downloads. Components must behave correctly both on first load and after shell replacement.

The UI should:

- show restrained pending feedback and prevent duplicate submits;
- preserve scroll only for same-page operations where it helps;
- honor link/form destination and submitter overrides;
- fall back to normal navigation if dynamic loading cannot safely complete;
- warn before discarding dirty meet-entry state;
- abort stale requests so old filters cannot overwrite new ones.

### Dialogs and menus

- Native `<dialog>` is the shared modal primitive.
- Every dialog needs an accessible name from a heading or explicit label.
- Focus wraps inside an open dialog and returns to the trigger on close where the component owns the trigger.
- Escape closes transient menus/dialogs; outside click closes menus where expected.
- Confirmation is mandatory for destructive account, club, meet, archive, revoke, and bulk actions.
- Three-dot/overflow menus are for secondary or destructive actions, not the main next step.

### Feedback and empty states

- Errors say what failed and the next useful action.
- Empty states distinguish “no data exists,” “choose filters,” “permission not assigned,” and “loading failed.”
- Success feedback should not trap the user in a modal or reopen an edit state unexpectedly.
- Server validation remains authoritative; browser controls are convenience, not security.

### Motion

Use short, restrained transitions for page/view changes, menus, rows, dialogs, cards, and progress. The global `prefers-reduced-motion` rule must collapse nonessential animation. Never use motion as the only state indicator.

## Responsive and scrolling rules

`.app-main` is a fixed flex child with `overflow: hidden`; each page owns its scroll container. New page roots normally need:

```css
flex: 1;
min-height: 0;
overflow-y: auto;
```

Use `--shell-pad-x` for consistent horizontal insets. Do not place main headings flush against the viewport.

At narrower widths:

- the desktop top navigation becomes an accessible drawer with inert background and focus trapping;
- large forms/cards stack without shrinking touch targets;
- Individual Times uses result cards;
- Group Times may retain a purpose-built grid/inspector interaction but must keep dismissal and keyboard access;
- action groups wrap without losing their primary/secondary hierarchy.

Target controls should remain comfortably usable on touch screens (roughly 42–44 px where practical).

## Accessibility contract

- One semantic page heading and one main content region.
- Visible swimmer names/actions are real links or buttons, not clickable headings/divs.
- Sortable tables expose `aria-sort`; segmented controls expose pressed/selected state.
- Filter menus expose expanded state, support Escape/outside close, and keep labels tied to inputs.
- Dialogs and the mobile drawer manage focus and inert background content.
- Repeated icon-only actions receive meaningful `aria-label`/title text with club/swimmer context when needed.
- Color never carries qualification, gender, status, or error meaning alone.
- Screen-reader-only text uses the shared `.sr-only` utility.

## Visual language

The current system uses warm paper surfaces, dark ink text, rust accent, restrained borders/shadows, Geist for UI text, Geist Mono for tabular/meta values, and serif display headings in selected areas.

Maintain:

- one obvious primary action per section;
- quiet secondary links/buttons;
- compact status pills with text labels;
- consistent panel spacing and border radius;
- tabular numerals for times/counts;
- standards colors that remain readable and are paired with labels.

Avoid decorative eyebrow/kicker text when it repeats the heading. Use it only to add context such as club, workflow stage, or status.

## Design verification

A user-visible change should be checked at minimum for:

- coach, scoped coach, family, club admin, and owner visibility as relevant;
- full-page load and dynamic navigation;
- cached Individual/Group Times switching when relevant;
- desktop and narrow/mobile layout;
- keyboard focus, Escape, dialogs/menus, and reduced motion;
- loading, empty, validation-error, server-error, and success states;
- browser/export parity for data filters;
- clear tenant/course-season context.

Put stable interaction assertions in `tests/test_browser_workflows.py` and server/markup/access assertions in the integration/API/auth matrix tests.

## Saved import review and meet deletion

Completed upload review is a read-only snapshot and remains available when the original file is absent. Legacy imports honestly show aggregate totals instead of reconstructed decisions. Upload a corrected source to change results. Upload uses measured XHR byte progress. Saved job pages allow background continuation and reload. Reading/saving use honest indeterminate states; batch labels count actual ready/finished files. Saved review omits the repeated Complete/Results added banner and Review decisions again button; leaving this read-only page does not prompt about unsaved choices. Explicit API reprocessing reuses a saved artifact.

Meet deletion confirmation states linked time and entry counts and explains that another saved source can preserve a time. Owner unlinked-result review explicitly warns that candidates may be legitimate history and makes no changes. The analysis panel retains chart, goal, event/course picker and PB behavior while requesting the shared swimmer-detail history projection with the selected roster.

Review links show Opening review… and block repeat clicks while navigation is in flight. The shared navigation guard applies to links even without a custom pending label. Reviews display persisted suggestions; opening a page never reprocesses uploaded files.

## Individual Times search and navigation

Name search changes card visibility without clearing selected detail. Event search changes visible result rows without changing their deltas, sparklines, badges or analysis targets. Both searches are trimmed, case-insensitive literal substrings and make no request. Scope controls still fetch authorized data. A closed detail stays closed when an older response arrives; repeated equivalent navigation reuses its accepted scope.

## Coach audit interaction rules

Use native modal dialogs for Analysis, Quick Share and relay editing: browser focus containment, Escape dismissal and trigger focus restoration apply on direct and dynamic navigation. Quick Share must never silently expand multiple selected age groups to all-group access. Describe a single group link as year/gender/age across both course seasons.

On phones Group Times pins only a compact swimmer column, lets meet identity scroll, and provides a group-filter collapse toggle. Meets, Roster and Family Access use compact rows with visible actions. Group Times and Relay Builder have an H1; share/sort targets are at least 44px high. Dates include year and timezone; uploaded-file labels favor the original name with storage detail in disclosure. Owner transfers use searchable swimmer names and readable club/history labels.
