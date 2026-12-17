# Product and interaction design

Historic swim badges and analysis points use the swim date’s championship-based seasonal group and published cuts. Your standards shows season ranges, a New season version action, and a revision-history disclosure. Saving a correction can reclassify historical swims within its applicable seasons. Analysis draws current standard lines and labels its next-current-standard guidance. Current editable club comparisons use a separate `Current:` badge. Group Times cells, Previous Bests, workbook fills, reference rows, and inspector gaps use the selected sheet’s cuts and saved roster age groups. See [historical standards](historical-standards.md).

This document is the canonical product, visual, and interaction contract implemented by the active templates, shared CSS, and JavaScript maintainers. It is a reference for consistent changes, not a historical design diary. Current requested changes and known mismatches live in [GitHub Issues](https://github.com/boatflyer/fmc-swim-tracker/issues); when one is implemented, update this baseline instead of adding a page-local style exception.

## Product goal

Give coaches one reliable workflow from roster and meet planning through imported results, review, export, and family access, while keeping family views simple and read-only.

The app should answer these questions quickly:

- Who is on this course-season roster?
- What meets are planned, who is entered, and are results still missing?
- What has one swimmer done, improved, or qualified for?
- What does an age/gender group look like across events and meets?
- Which imported identities need coach judgment?
- What exact result view can a family safely see?

## Design principles

1. **Dense, not cramped.** Coaching work is table- and comparison-heavy. Preserve vertical space with compact toolbars and headers, while keeping primary form controls and destructive confirmations comfortably usable.
2. **One shared pattern per job.** Meets and Roster use the same table shell, search/sort behavior, and header density. Gender filters offer **All, Male, Female**, using the existing page control styling rather than a gender-only size override. Preserve required identity/relay choices and permission scope. Meet dropdowns and searchable pickers show newest dates first, with alphabetical ties and undated meets last. The Meets table retains its independent sorting. Pages may specialize content, not rebuild the interaction.
3. **Context before decoration.** Course season, meet, swimmer, event, and permission scope should be visible where they affect an action. Remove eyebrow text, helper copy, and badges that merely restate the heading.
4. **Progressive actions.** Show the likely next action. Group closely related secondary choices under a labeled split menu such as **Add** or **Edit**; do not hide unrelated or frequent actions in a generic overflow menu.
5. **Facts stay distinct.** A roster course season, result pool course, meet course, saved entry, imported swim, and coach-entered unlinked swim are different concepts and must look and read differently.
6. **Quiet confidence.** Use warm neutral surfaces, dark text, restrained rust accents, thin rules, minimal shadows, and short direct copy. Status and standards colors always retain a text or icon cue.
7. **Usability before repetition.** Minimize page redundancy and clutter: show context once, keep controls beside their data, and remove headings or helper paragraphs that repeat selected tabs, fields, or adjacent values. Age groups sort numerically, including under-age groups first. Put rarely used, potentially long recovery lists in a slim disclosure with bounded scrolling; frequent actions stay visible.
8. **Consistent readable typography.** Section headings use primary dark text and sentence case. Reserve uppercase and subdued text for a functional distinction such as disabled state or secondary metadata, never as a competing heading style. Forms and editors use the shared warm paper/rust controls; do not expose native browser chrome as the main color-choice interface.
9. **Reusable choices and local ownership.** Offer named visual color swatches with an explicit No color choice; hexadecimal codes are storage values, not the primary choice interface. Shared references are immutable; Copy and edit creates a club-owned draft, preserving all scopes and meanings. Object page URLs use stable opaque identifiers consistently, while authorization remains server-enforced.
10. **Permission-preserving preview.** A higher-permission user previewing family or result context keeps that identity. Preview must not silently replace a coach/admin session.

## Page delivery and performance

Loading speed is part of usability. Measure when the selected swimmer's results can actually be read and the controls respond, alongside document delivery and data completion. HTML arrival, DOMContentLoaded, network idle and a disappearing spinner are not substitutes for visible result readiness.

The Individual Times acceptance goal remains an uncached benchmark athlete load below **500 ms at 50 ms simulated network latency**, preserving the complete authorized result set. It has not been achieved. The October 11 cold-load audit measured 82 results and a 284-swimmer roster: bootstrap enabled approximately **857 ms** desktop readiness and **2,308 ms** with 4× CPU slowdown and configured 80 ms/1.6 Mb/s mobile networking. These are different scenarios from the 500 ms target and must be compared separately. See [the cold-load audit](audits/individual-times-cold-load-2026-10-11.md) and [timing evidence](test_timing_summary.md).

The main remaining concern is rendering and layout work. Mobile samples spent about 1.2 seconds in long main-thread tasks, while roster/detail JSON transfers were only about 7.7 KB and 5.3 KB compressed. Optimize in this order:

1. Reuse existing roster cards and result nodes, update only changed fields, and compute stable date/label/style presentation once per data revision. Render the layout required by the current viewport.
2. Bound initial roster DOM to the useful viewport when profiling supports it; keep the complete authorized dataset for local search and filtering. Any batching or viewport-based list must preserve selection, sorting, keyboard/focus behavior, counts and access to every item. Keep individual render batches below 50 ms where practical and yield so controls can respond.
3. Start independent scoped reads alongside page initialization through `bootstrap.js`. Reuse its state/query builders and consume each response once. Abort superseded work and display detail only after authorized roster validation.
4. Initialize optional analysis/share interfaces on demand when measurement shows a benefit. Preserve shared asset loading, accessible dialogs, cleanup and real response CSP. Optimize SQL only after examining query plans; preserve exact roster membership, result history and supplied achievement appearance.

Performance acceptance requires an unchanged source tree and comparable repeated runs with fresh browser/app processes, disabled HTTP caching, fixed viewport/network/CPU settings and the same authorized data. Record median/range, request start/completion, result rendering, main-thread long tasks, DOM counts and cache limitations. Keep direct loads, dynamic navigation and cached revisits as separate measurements. If only the visible viewport is rendered initially, report that milestone separately from full-result rendering; fewer returned or reachable results do not count as an improvement.

Chromium verification must cover direct and dynamic entry, cached Team Results switching, stale navigation cancellation, roster/season/age scope changes, empty and zero-result states, search, resize and keyboard use. Assert exact results and zero duplicate or presentation-only API requests, capture CSP violations and page errors, and reuse passing checks unless relevant implementation changes require another run.

## Navigation and terminology

Coach navigation is intentionally small:

| Navigation | Purpose |
| --- | --- |
| **Home** | Current course-season status, next action, recent/upcoming meets, shortcuts |
| **Meets** | Plan meets, edit entries, import/link results, export entries |
| **Roster** | View historical/current course-season membership; edit the current roster |
| **Team Results** | Workspace containing **Individual Times** and **Group Times** |
| **More → Relay Builder · Experimental** | Estimated free/medley lineups |
| **More → Family Access** | Create, copy, filter, and revoke read-only links |
| **More → Manage Club** | Searchable club settings: current season, branding, club details, standards, and coach accounts |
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

Group Times → Edit → Edit entries keeps the current filters, previous bests and recorded times in the grid. Coaches can mark multiple meets with a click, Space or Enter and navigate with arrow keys. Opening Mark entries from a meet highlights its rows and selects the full authorized roster. Saving or cancelling returns to that meet.

PB and entry editing share the same editing bar, Cancel and Save and exit controls. Use the existing group filters without adding a search field or meet selector. For linked results, show **View entries** on the meet, display **Read-only · From results**, keep filters and downloads, and offer **Done** to exit. Do not add a second swimmer/event/entry-count banner or persistent instruction text. Entries shares the results grid's scroll-only immersive mode; there is no enter button. On desktop, controls slide out continuously over the first 240px of grid scrolling and return along the same path when scrolling back. On mobile, preserve natural page scrolling rather than switching abruptly into a fixed viewport. **Exit Immersive** smoothly returns to the top (instant for reduced-motion preferences). Editing remains keyboard-accessible, marks survive scrolling, and leaving the workspace clears immersive state.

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

**All** is a valid gender filter, not an incomplete selection. It combines the authorized roster, uses each swimmer's gender for standards/inspector calculations, labels Male/Female reference rows separately, and selects both genders in the export dialog. Scoped accounts remain restricted by the backend; identity forms and relay construction still require a specific gender.

The grid supports:

- selected-roster blank rows and actual results;
- current/previous best context, with coach/admin editing directly in Previous Best grid cells;
- prelim/final/swim-off history in the inspector while the headline cell remains the meet's fastest swim;
- national standard and Illinois cut presentation;
- keyboard navigation and a dismissible inspector;
- virtualization for large result grids;
- browser/export parity for meet eligibility and swimmer ordering.

Exports are available once a valid export season/course context exists, even before a screen sheet has been generated. Current-view XLSX and CSV ZIP exports must retain reference rows, qualifier styling, swimmer boundaries, and the same selected roster/eligibility rules as the browser.

Editing a Previous Best asks only for a time. Edit mode hides meet-result rows and keeps the Previous Best rows as inline inputs until the coach explicitly saves or cancels. A saved value may replace an earlier manual value with either a faster or slower correction. It is an explicitly manual unlinked result with no meet, swim date, or imported source; PB views render an em dash instead of inventing a meet. The latest applicable effective season carries forward to later sheets, supplies a swum-time candidate to Relay Builder, and is superseded by an equal-or-faster eligible official swim, never by a DQ. Family links can read the resulting projections but never see the edit control.

Meet-scoped Individual Times reuses the same results component with a narrower presentation: its swimmer list contains only meet participants and shows their valid-result counts, the meet fixes the roster/result context, and general season, event, meet, share, and view-switch controls are hidden behind one Back to meet action. A DQ still makes the swimmer a participant, but its elapsed time is not rendered or analyzed.

The current implementation can restore per-club local selections and can carry explicit filter context across Team Results URLs. Filter-persistence follow-ups are tracked in [GitHub Issues](https://github.com/boatflyer/fmc-swim-tracker/issues); do not silently redefine that behavior in unrelated work.

### 5. Analyze a swimmer

Analysis is opened from a swimmer/event context. It should show:

- event/course selector;
- chronological trend chart;
- absolute personal best and improvement context;
- hover/touch details for meet, round, date, and time;
- standards/cut reference lines spanning the nearest faster and slower applied cut around every plotted time, including equal cuts and single-swim histories;
- age-up markers and a next-standard gap for the personal best and hovered swim;
- a table that retains multiple rounds/swims.

Same-day swims must remain distinguishable. Only the absolute fastest swim gets the final PB emphasis, while cumulative milestone PBs may still be represented in history.

Show “X.XXs away from [label] standard ([time])” for the next strictly faster applied cut. When every applied cut is achieved, say so; when none apply, omit the gap and reference lines. Expand the chart's time range to include the surrounding cuts. Analysis has no manual goal-time input or goal line; goal times are not persisted in the database.

### 6. Share with families

Family Access creates a bearer link for one of three scopes:

- Individual Times, optionally filtered by gender and one age group;
- all Group Times;
- one year/gender/age-group Group Times view across Short and Long Course.

The creation flow should state exactly what is and is not shared, default to **Never**, show Copy + Done after creation, and keep existing live URLs retrievable. **Never** is a genuine no-expiration state and must render as that word, never as a distant date. Manage Links/Family Access lists active/revoked/expired state, scope, created/expiry/last-used times, URL availability, and a revoke action.

Family access persists across browser restarts until its link expires or is revoked, subject to browser cookie retention. Returning parents should not have to reopen a live link after the coach session timeout. Family navigation contains only the allowed result view, Quick Tour, club context, and End Session. Families never see coach edit/upload/admin controls.

## Page-level design rules

### Sign in

- Keep the unified sign-in card focused on email, password, the primary sign-in action, and one account-signup link.
- Resolve the club from valid credentials. Ask for a club only when the same credentials match more than one eligible membership.
- The password visibility control is an accessible eye icon embedded in the password field and must survive dynamic navigation.
- Authentication errors and account-status messages appear above the form without changing the compact default state.

### Registration

- Keep the public root free of club listings. The SwimmerTracker homepage centers one headline and sentence above its actions in a fixed order: **Sign in** (primary, because returning users outnumber one-time signups), **Sign up**, then **Try the demo** when an export is configured, with a one-line fabricated-data note beneath that links to the footer disclaimer. The first screen is the one deliberate exception to the paper palette: a full-bleed deep-teal water ground (`static/home/water.svg`) with white type, a white pill for **Sign in**, and plain text links for the other two actions. It has no borders, cards, or panels. The rest of the first screen is one borderless capture of the real Individual Times demo (`static/home/shots/individual.png`) rising from the bottom and fading out above the **How it works** arrow; on narrow screens it crops to the result table. The tour and disclaimer stay below the fold. Do not add eyebrow text, feature icons, hand-drawn sample charts, or unmeasured claims.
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
- Use the shared data-table panel, compact toolbar, sticky thin column header, and common search/sort maintainer also used by Roster.
- Treat the meet workspace as the center for entries, imports, and results follow-up.
- Entry editing exposes the complete pool-course event catalog and shows every eligible planned meet, even with zero marks.
- Primary actions are visible; destructive actions remain confirmed and visually secondary.
- Saving should return to a predictable state and preserve explicit origin/return context.

### Roster

- Show the selected course-season in the heading/control.
- Use the same data-table panel, compact toolbar, sticky thin column header, and common search/sort maintainer as Meets.
- Historical membership is read-only; current membership exposes add/edit/import/bulk actions according to permissions.
- Consolidate single-swimmer creation and file import under **Add**. Show bulk removal only after a selection, with a trash icon; do not repeat the separate current-season editor on the Roster page.
- Search, gender/age filtering, last-name sorting, continuous scroll, selection count, and explicit bulk confirmation must work together.
- Identity detail should use dialogs/panels with clear Cancel/Save and focused error summaries.

### Imports

- Use the standard padded, scrollable content container.
- Show filename, format/version where known, meet metadata, source teams, automatic decisions, and attention count.
- Long server paths should not be the primary visible label.
- Saved-file review should show whether the file was imported, linked, duplicated, failed, or still needs attention.
- Review content belongs directly in the page flow, without an extra framed panel around the whole review UI. It uses the same font, palette, rules, and buttons as the rest of the application.
- A saved snapshot offers **Update decisions** when its durable submission retains the normalized artifact. Reopening preserves prior choices and reruns only confirmation/postprocessing; it does not upload or parse the source again.

### Admin and diagnostics

- Club admins manage only their selected club.
- Global owners use the shared searchable settings sidebar to switch between Clubs, Coach accounts, Activity, and Diagnostics.
- Activity shows meaningful changes and generated downloads. Filters cover club, actor, action, and UTC dates. Scrolling to the end fetches older records. The Older actions link also supports keyboard use and retry.
- Diagnostics shows process metrics, database summaries, flagged requests by IP in the past 24 hours, and the Audit & Crash Log. Metrics refresh in place while the page is visible. Activity and diagnostic log filters remain in the URL.
- Never expose diagnostics to ordinary coaches or families.
- The owner-only restart control requires CSRF, exact confirmation, and current-password reauthentication. It can signal only the current managed app process; it never accepts a command or controls another service.

## Interaction system

### Dynamic navigation

Same-origin links, forms, and programmatic actions normally update the page shell without a full document reload. API success transitions use `SwimNavigation.navigate(url, {historyMode, preserveScroll})`; they must not call `location.assign`, `location.href`, or `location.reload`. The shared navigator owns pending requests, unsaved-change guards, document metadata, history, and Alpine cleanup. Downloads remain downloads. Components must behave correctly both on first load and after shell replacement. Full document loads are reserved for public/workspace asset-boundary changes, stale-build recovery, and navigation that cannot safely complete dynamically.

Upload acceptance, job actions, final review completion/reopening, standards Save/Discard, meet saves, and entry returns follow this shared path. Job polling compares ordered statuses with the rendered job state; a status transition refreshes the shell with history replacement and preserves scroll, while unchanged statuses do not request another HTML page. Automatic refreshes use `background: true` and defer to pending user navigation. Leaving a job page aborts its poll and clears its timer.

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
- A labeled split menu is appropriate for two or three closely related creation/edit choices. Its summary remains meaningful without the disclosure arrow, and every choice states its outcome.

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

Target controls should remain comfortably usable on touch screens (roughly 42–44 px where practical). Dense sortable table headers are the deliberate exception: keep their vertical footprint small, make the button span the full header cell, and retain a clear focus outline and `aria-sort` state.

## Accessibility contract

- One semantic page heading and one main content region.
- Visible swimmer names/actions are real links or buttons, not clickable headings/divs.
- Sortable tables expose `aria-sort`; segmented controls expose pressed/selected state.
- Filter menus expose expanded state, support Escape/outside close, and keep labels tied to inputs.
- Dialogs and the mobile drawer manage focus and inert background content.
- Repeated icon-only actions receive meaningful `aria-label`/title text with club/swimmer context when needed.
- Use native hover tooltips (`title`) for compact icon actions when the visible label would add clutter; keep the accessible name. Remove supplementary copy entirely when it only repeats the adjacent heading or value.
- Color never carries qualification, gender, status, or error meaning alone.
- Screen-reader-only text uses the shared `.sr-only` utility.

## Visual language

The application is a compact editorial workspace, not a collection of independent dashboard themes. All ordinary UI, headings, forms, review screens, tables, and dialogs use Geist through `--font-sans`. Geist Mono is reserved for times, IDs, counts, and other genuinely tabular or machine-shaped values. Do not introduce page-specific serif, system-font, or saturated dashboard styles.

The canonical palette is defined in `static/app.css`:

| Token | Value | Use |
| --- | --- | --- |
| `--paper` | `#faf8f4` | App background |
| `--paper-raised` | `#fffdfa` | Cards, menus, inputs, table bodies |
| `--paper-2` | `#f3efe7` | Quiet headers and secondary surfaces |
| `--ink` / `--ink-2` | `#16140f` / `#3d3a32` | Primary and supporting text |
| `--ink-3` / `--ink-4` | `#6b675c` / `#9a9588` | Metadata and disabled states |
| `--rule` / `--rule-strong` | `#e3ddd0` / `#c8c0ad` | Dividers and input/table boundaries |
| `--accent` / `--accent-soft` | `#b54323` / `#f1d9cf` | Primary emphasis, active state, PB editing |
| `--gold` / `--teal` | `#b08828` / `#2d6e6c` | Limited qualification/status accents |

Geometry is intentionally restrained: 3–4 px base radii, thin rules, low-opacity shadows, a 44 px top navigation, and compact data rows. Larger radii or elevated cards need a functional reason such as a modal boundary, not merely a different page.

Maintain:

- one obvious primary action per section;
- quiet secondary links/buttons;
- labeled Add/Edit split menus only where they reduce adjacent button clutter;
- compact status pills with text labels;
- consistent panel spacing and border radius;
- thin sticky table headers and compact table toolbars for data-heavy pages;
- tabular numerals for times/counts;
- standards colors that remain readable and are paired with labels.

Table column headers share one 12px, semibold, sentence-case style in dark ink, using Geist with normal spacing. Page selectors own layout and surfaces rather than separate header typography; dark spreadsheet bands retain contrasting text. Section headings use plain semibold dark text (H2 18px, H3 14px), without decorative underlines, italics, or uppercase tracking. Keep functional color, status badges, active-tab markers, and coach-selected achievement formatting.

Avoid decorative eyebrow/kicker text when it repeats the heading. Use it only to add context such as club, workflow stage, or status.

### Page composition

- A page root owns scrolling and uses the shared shell inset.
- A hero introduces a workspace only when title, context, and actions genuinely need room. Data tools should begin near the top rather than sit below decorative cards.
- Panels group a real boundary such as a form, summary, or table. Do not nest a bordered panel around content that already has its own headings and rules.
- Table workspaces use `data-table-panel`, `data-table-toolbar`, `data-table-scroll`, and `data-table`, with domain classes only as modifiers.
- Search fields sit beside the data they filter. Presentation-only search filters the authorized browser dataset locally and does not trigger a request.
- Outside clicks and Escape dismiss navigation/split menus. Content disclosures such as deleted standards, history, and import details remain expanded until their summary is toggled; changing a settings section preserves their state.

### Buttons, icons, and copy

- Primary buttons advance or save the current task. Secondary buttons cancel, navigate, or expose a lower-priority action. Danger styling is reserved for destructive mutations.
- Prefer a short verb and optional icon: **Add**, **Edit**, **Export**, **Save and exit**. Do not place five peer buttons in one toolbar when two are variants of the same verb.
- Pencil means edit; plus means add; the external-arrow icon means a new tab. The icon supplements rather than changes the action name.
- UI glyphs live only in `static/icons.svg`. Use `_icons.html:icon()` / `icon_button()` in Jinja and `SwimIcons.render()` for runtime markup. Both renderers reference the same sprite; Alpine inserts complete SVG markup with `x-html` to preserve the SVG namespace. Charts and the favicon retain their own geometry.
- The icon family uses a 24×24 viewBox, 1.8 rounded strokes, and `currentColor`. Control icons are 18px; explicit compact and decorative roles are 16px and 32px. Every X uses the control role. Never use a text ×, handwritten UI SVG, CSS data SVG, or page-specific glyph dimensions.
- Icon-only buttons use the shared `ui-icon-button` component with a 44×44px target, precise accessible label, tooltip, focus, hover and disabled states. Dialog/inspector close and Share controls explicitly opt into the round bordered shape, with a transparent resting background matching their surface. Drawer close, search clear, and inline age/swimmer removal remain borderless. Shape belongs to the control context, never the X glyph. Quiet and danger variants retain the shared target size. Icon colors inherit the action/status color; shared defaults must not overwrite contextual color or surface treatments. X dismisses/closes; trash deletes; plus adds. Keep actions beside their context; a larger hit area does not enlarge the glyph.
- Compact contextual navigation may be icon-only when it has a precise accessible label and native tooltip. The swimmer inspector’s external-arrow link is the reference pattern.
- Helper copy explains consequence, scope, or an irreversible distinction. Remove phrases such as “Meet readiness,” “ready,” or “including imported swims” when the surrounding layout already communicates that fact.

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

Completed upload review opens as a read-only snapshot and remains available when the original file is absent. When the durable submission retains its normalized artifact, **Update decisions** explicitly reopens that submission with its prior choices without another upload or parse; otherwise the page explains that the artifact is unavailable. Legacy imports honestly show aggregate totals instead of reconstructed decisions. Upload uses measured XHR byte progress. Saved job pages allow background continuation and reload. Reading/saving use honest indeterminate states; batch labels count actual ready/finished files. Saved review omits the repeated Complete/Results added banner and does not warn about unsaved choices until editing is reopened.

A linked meet has one editable club-owned display title across Individual Times, analysis, Group Times/inspector and downloaded rows, including blank rows. HY3 titles remain source provenance and never overwrite a saved planned title. A title edit does not change actual swim dates, season/course or standards classification.

Meet deletion confirmation states linked time and entry counts and explains that another saved source can preserve a time. Owner unlinked-result review explicitly warns that candidates may be legitimate history and makes no changes. The analysis panel retains chart, event/course picker and PB behavior while requesting the shared swimmer-detail history projection with the selected roster.

Review links show Opening review… and block repeat clicks while navigation is in flight. The shared navigation guard applies to links even without a custom pending label. Reviews display persisted suggestions; opening a page never reprocesses uploaded files.

## Individual Times search and navigation

Name search changes card visibility without clearing selected detail. Event and meet filters change visible result rows without changing their deltas, sparklines, badges or analysis targets. These presentation controls make no request. Roster, season and Personal Bests controls still fetch authorized data. A closed detail stays closed when an older response arrives; repeated equivalent navigation reuses its accepted scope. In-page Back controls always follow their labeled parent URL.

## Coach audit interaction rules

Use native modal dialogs for Analysis, Quick Share and relay editing: browser focus containment, Escape dismissal and trigger focus restoration apply on direct and dynamic navigation. Quick Share must never silently expand multiple selected age groups to all-group access. Describe a single group link as year/gender/age across both course seasons.

On phones Group Times pins only a compact swimmer column, lets meet identity scroll, and provides a group-filter collapse toggle. Meets, Roster and Family Access use compact rows with visible actions. Group Times and Relay Builder have an H1; primary share/filter actions retain touch-sized targets while dense table sort headers follow the compact-header exception above. Dates include year and timezone; uploaded-file labels favor the original name with storage detail in disclosure. Owner transfers use searchable swimmer names and readable club/history labels.

### Your Standards

Manage is a settings workspace with a left navigation column and Search settings above its section links. Current season is the default; Club branding and appearance, Club details, Your standards, and Coach accounts each open one panel in the same content area. On phones, search and wrapping section links sit above the content. Section names derive from their actual headings; search matches names and descriptive keywords locally, ignoring case and surrounding whitespace and requiring all query words. Search displays a matching section or a clear empty state without changing club data. Selecting a section clears search and sets `?section=season|branding|club-details|standards|coaches`; direct links, refresh, and Back/Forward preserve the requested section. Search and section switching make no requests and retain existing panel state. Standards view/save/discard returns to Your standards, and coach mutations return to Coach accounts. New settings belong in this structure, with nearby controls and one existing typography/control palette, rather than another stacked page or separate style family.

Manage uses consistent dark, sentence-case headings for Current season, Your standards, and Coach accounts. Your standards lists Apply, View / edit, Copy and edit, and visible trash controls. Deleted references live in a collapsed **Show deleted standards** disclosure with a bounded scrolling table and contextual Recover buttons. Confirmations use the shared opaque dialog card with Close, Cancel, and a clear destructive action.

Club branding and appearance edits the existing club display name, short navigation name, logo, and a named theme dropdown: Warm paper, Ocean, Forest, Plum, or Slate. Themes coordinate page surfaces, rules, accent, and readable text; they never change achievement colors. Preview updates locally. Save applies the theme across coach/family pages without reloading the document; Reset restores Warm paper and the default short name and removes the logo, preserving display name. Logos accept PNG/JPEG/WebP up to 1 MB and 2048 pixels and normalize to a metadata-free PNG thumbnail. Club details edits comma-separated club codes used for imports and signup email domains. Clearing domains means invitations only, without revoking existing accounts.

Account settings opens from the account name/icon or mobile account link. It reuses Manage's searchable sidebar and controls for Profile, Email, and Password. Section URLs, history, direct loads, local search, and dynamic form submissions preserve the shared navigation contract. Name is optional. Email accepts any domain, requires the current password, and changes only after confirmation at the new address; show one pending address with Cancel. Confirmation GET is a preview; the button submits a CSRF-protected POST. Password changes require current password and matching new passwords. Avoid duplicate account/club identity headings and extra typography. Bootstrap server credentials remain separately managed.

Coach accounts includes Invite a coach and a bounded Invitations disclosure. Invitations accept any email domain, disclose full coach access and seven-day expiry, and show a nearby Cancel action while pending. Invite signup fixes the recipient email and grants access only when the one-time link creates the account. Family Preview uses the same read-only scope as the live link, with Return to coach in desktop/mobile navigation instead of logout. Leaving preview restores the original identity; revoked previews still offer Return to coach.

Reference and club collection pages both use opaque IDs. Published references offer Copy and edit; club collections offer New season version in the editor and Manage row. It opens an unsaved club draft with all ages, genders, courses, achievement names, cuts, and qualification levels preserved; the global reference remains immutable. Each collection displays its inclusive applicable result seasons. Saving a correction replaces the published series within that range; published references remain fallback outside it. New season version starts a later range and atomically closes the earlier one when needed. Enabled sibling ranges cannot overlap. Editing an existing version recalculates matching historical classifications while retaining recorded facts and an append-only revision history. New standard starts with a name and the age/gender grid. Supported reference age bands remain available when copying. Course and numerically ordered age/gender tabs use attached folder shapes, selected states, associated panels, roving focus, and Arrow/Home/End navigation. The active panel does not repeat its tab labels in a second heading. Only the active table mounts, retaining all other drafts locally. Save uses an icon and label beside the title; Discard changes uses a trash icon and confirms unsaved loss. Add achievement sits at the right of the course-tab row. Each editable age tab has a separate close control; removal confirms that all three course tables for that age and gender will be removed. A nearby plus opens only unselected age/gender choices and preserves existing tables. Removing the final scope leaves Add ages available and disables Save. Achievement names/trash controls remain pinned during horizontal scrolling. Table headers use the same neutral `--paper-2` surface as the age-tab bar, dark sentence-case text, and visible `--rule-strong` column dividers. Folder-tab contents fit vertically with no negative offsets or visible scrollbar; horizontal touch/keyboard scrolling remains available for overflowing age tabs.

The Style column groups a color choice and combinable Bold/Italic/Underline controls. The color dialog offers B–AAAA presets (B pink `#f4cccc`, BB pale yellow `#fff2cc`, A pale green `#d9ead3`, AA pale blue `#cfe2f3`, AAA lavender `#d9d2e9`, AAAA gray `#cccccc`), **No color**, and the 8×10 Google Sheets swatch grid with descriptive color names, visible selection, and Arrow/Home/End navigation. Arbitrary colors already saved remain visible as Custom color. The exact palette lives in `shared/color_palette.py`, cross-checked against [the Google Sheets color table](https://kierandixon.com/google-sheets-colors/) and [an exported Sheets palette](https://ncbce.org/wp-content/uploads/2024/02/Activity-04-2b_-Hexcodes-Of-All-Colors-in-Google-Sheets-Color-Picker-Sheet1.pdf). No color means no fill override: a faster colorless State cut can supply the label and bold emphasis while the achieved AA standard supplies the fill. Regional and State/Championship qualification rows default to no color. Saved appearance follows Individual Times tags, Group Times references/swimmer cells/inspector, analysis, and Excel. Reference and club achievements carry the same explicit `AchievementAppearance` metadata. Source ownership controls editing and permissions, never appearance. `shared/standard_tables.py` owns the B–AAAA defaults; consumers do not maintain another label-based palette. `SwimLib.achievementStyle()` renders by context: tinted background with a darker hue-matched border and text for badges (light fills retain 60% of their source color; border/text darken until reaching 4.5:1 contrast against the badge background), solid contrast-aware fills for editor/spreadsheet cells, and the same darker badge border/text accent for SVG chart lines and labels, without line transparency. Excel uses the same appearance and contrast rules. A colorless winner inherits the first achieved colored cut, including a reference donor, while retaining its own text formatting. Qualification emphasis is resolved in the backend cell payload rather than reconstructed from qualification booleans by each renderer. Copying an unchanged reference preserves appearance.

Group actions by the object they affect and keep important commands visible; use familiar icons with readable action labels, and separate destructive actions from Save. This adapts [Apple's toolbar](https://developer.apple.com/design/human-interface-guidelines/toolbars) and [button guidance](https://developer.apple.com/design/human-interface-guidelines/buttons) to the app's existing warm paper/rust web controls.

Illinois youth Age Groups and Regionals are one managed collection per reference season, with both achievement rows in each scoped table. They share Apply, copy, delete, and recovery behavior. Their distinct cutoff values and qualification evidence remain available; within this collection, the higher achieved qualification supplies the displayed badge. Blank cells mean no cut. Empty course tabs stay available, unsaved navigation asks to discard, and backend validation/revision errors preserve entered drafts. Meet event catalogs remain independent of enabled standards.

Page templates declare only their own feature scripts and styles through `page_assets`. Keep shared presentation rules in `app.css`; feature styles must not supply controls used on unrelated pages. Defer initial scripts and load destination assets before dynamic page initialization. Use classifications and appearance already supplied in result data; Individual Times must not fetch the separate standards catalog. Render only the active responsive layout and avoid thousands of repeated framework bindings in dense lists.

Individual Times clones roster cards from one cached template and uses keyed native roster/result nodes with component-owned presentation reuse. Compact result identity and rendered-field comparisons preserve in-place text and nested achievement-style edits without serializing entire result documents. Selection updates the old/new active roster cards; unchanged links, result markup and focused nodes stay intact. Changes to result values invalidate their formatted markup and supplied achievement styles, including after cached navigation and viewport changes. Keep the complete authorized roster and result history available; local search, filtering and resize must not fetch them again. Use `scripts/benchmark_individual_times.py` for separate fresh-process measurements against an isolated SQLite backup. The current production diagnosis uses an already-running browser/server with HTTP caching cleared and disabled between visits; report it separately from process startup.

Initial roster construction appends up to 24 cards on narrow screens or 96 on desktop and yields to a browser frame between batches. Recheck the viewport before each batch. The complete authorized list is available for validation/search immediately; all cards eventually enter the normal DOM, including the final swimmer. Stop queued work on search/scope replacement, detached roots and destruction. Preserve the all-result readiness measure and report full-roster paint separately when batching leaves cards pending.

Roster cards enter without per-card animations. Supported browsers use `content-visibility: auto` with a remembered intrinsic block size to defer off-screen layout while retaining every card in the normal DOM. The initial content-height estimate is 37.25px: two 14px/11px text rows at 1.45 line height plus the 1px gap, excluding padding/borders. Unsupported browsers retain ordinary rendering. Search, focus, keyboard activation and scrolling to the final swimmer remain available. Roster timing based on complete DOM count plus two frames describes DOM readiness, not a claim that off-screen cards were painted.

Mobile results use the same browser feature with an initial content-height estimate of 247px. Cards keep their natural height once laid out, and every result is available for scrolling, browser search and keyboard focus.

## Age display

Individual Times cards and detail headers show saved seasonal age groups, including multiple memberships; they never show actual numeric age or refresh because of a birthday. Recorded ages may appear beside historical swims. The Roster profile labels numeric age explicitly as Current age, alongside the separately labeled seasonal group. While that dialog is visible, update age at fixed UTC−05:00 midnight or foreground catch-up using the age-only query; preserve the selected swimmer, focus and keyed nodes. Close/navigation removes timers, listeners and pending reads. A failed refresh retains its prior freshness and retries.

Global and club standards share the same applicable-season controls and labels. Global scope disables editing; the Source column identifies ownership without repeating the applicable range.
