# Usability Feedback

Tested against `http://localhost:6324` on 2026-08-11.

## Method

- Three fresh agents performed independent black-box tests from a swim coach's point of view.
- Their only project-specific context was the `/admin/` entry route and a test login. They did not inspect source code, repository files, project documentation, configuration, or the database.
- The three lenses were first-time learnability, time-pressured coach efficiency, and accessibility/responsive behavior.
- Authenticated testing used an owner-level FMC session. The agents preferred read-only and reversible interactions and did not save edits, upload files, create or revoke links, change accounts, or delete data.
- Desktop coverage included 1440×1000 and 1280×800. Responsive coverage included 780px and 390×844, plus an earlier public-page check at 320px and 375px.
- An initial unauthenticated pass also covered club selection, coach sign-in, signup, password reset, validation, and keyboard navigation.

No blocker, crash, or unrecoverable state was observed.

## Executive Summary

The site is visually strong, generally calm to scan, and uses language that often maps well to coaching work. The club Home page, meet-detail page, roster search, swimmer result detail, and Analysis drawer were the strongest areas.

The largest usability risk is trust. Two independent testers found that Home advertises an upcoming meet that the default Meets view hides, and another found conflicting current-roster counts across core pages. A coach cannot easily tell whether data is missing, filtered, assigned to a different season, or incorrectly eligible for entry.

The second major risk is meet-entry work. The entry matrix has good spreadsheet mechanics, but a 280-swimmer by 18-event grid lacks name and training-group filters, loses the originating meet context, and can discard edits without warning.

The accessibility pass found one high-severity semantic problem on Individual Times: hundreds of swimmer headings, no page-level heading, duplicate main landmarks, and unlabeled complementary regions. It also found several medium issues involving dialogs, filter state, mobile navigation, link names, and mobile result-table discoverability.

## Priority Snapshot

| Priority | Finding | Signal |
|---|---|---|
| High | Home and Meets disagree about the current season's upcoming meet | Independently found by two authenticated testers |
| High | Current-roster counts disagree across Home, Roster, Individual Times, and meet entry | Found across four core workflows |
| High | The 280×18 meet-entry matrix lacks swimmer search and group filters | Independently found by two testers; rated High by the novice tester and Medium by the efficiency tester |
| High | Individual Times has an overwhelming and invalid heading/landmark structure | Accessibility-tree inspection found 283 headings, no `h1`, and two main landmarks |
| Medium | Meet-entry Cancel loses meet context and can discard unsaved work without warning | Independently found by two testers |
| Medium | Filter, scope, and empty-data states are often ambiguous | Seen in Group Times, Individual Times, Quick Share, entry age filters, and public auth flows |
| Medium | Several controls are visually understandable but not fully conveyed to assistive technology | Dialog names, filter selection, sort direction, drawer background, and repeated admin links |

## Resolution Status

All 32 findings below were addressed on 2026-08-11. The original observations remain in this document as the black-box record.

| Findings | Resolution |
|---|---|
| F01–F04 | Upcoming meets now use the August coaching-season view without changing September-based meet attribution; Home and Roster share the exact seasonal membership source; blank Group Times selections explain that no times exist; URL filters override saved state and rehydrate cached result views. |
| F05–F09 | Meet entries gained swimmer search, entered-only filtering, explicit age-filter guidance, persistent meet context, meet return behavior, and dirty-state warnings. Product terminology now consistently uses Individual Times and Group Times. |
| F10–F17 | Owners get a primary club-dashboard action, Quick Tour is on Home, Analysis is explained in the tour, and public club/login/signup pages now show club context, tenant-specific domains, support guidance, direct club switching, and product value. |
| F18–F21 | Swimmers are real keyboard links, Quick Share states the exact roster/filter scope, the full eligible roster stays in predictable last-name order, and sync timestamps are labeled. |
| F22–F30 | Individual Times now has one main and one h1, labeled regions, list semantics, named/focus-trapped dialogs, announced filter/sort state, inert mobile backgrounds, stacked mobile result cards, unique admin link names, equivalent Roster href/click behavior, and 44px public form controls. |
| F31–F32 | Authentication errors preserve email, focus the error summary, leave passwords cleared, show password length requirements, and provide accessible reveal controls. |

## Detailed Findings

### Data Consistency and Trust

#### F01 — Home and Meets disagree about the upcoming meet

- Severity: **High**
- Observed by: first-time and time-pressured authenticated testers
- Observed: Home showed `2026-2027 Short Course`, `Upcoming 1`, and the Aug. 19 meet `jialidun`. Opening Meets kept `2026-2027 Short Course` selected but showed `Meets (0)` and “No meets match these filters.” Clearing filters revealed the meet, and explicitly selecting `2025-2026 Short Course` showed it.
- Expected: A meet advertised on Home under the current season should appear when the coach opens Meets in that same season context.
- Recommendation: Use one canonical season assignment across Home and Meets. Deep-link Home cards with the exact matching filter, handle season-boundary dates consistently, and offer a recovery such as “Show 1 meet in another season.”

#### F02 — Current-roster counts disagree across core pages

- Severity: **High**
- Observed by: time-pressured authenticated tester
- Observed: Home showed `280` active swimmers for `2026-2027 Short Course`; Roster showed `Swimmers (276)` for `2025-2026 Long Course`; Individual Times and Group Times could fall back to the 280-person current roster after selecting the 276-person Long Course roster.
- Expected: Every view using `2025-2026 Long Course` should use the same 276 eligible swimmers from the official XLSX, excluding College rows; a different season may legitimately have a different count.
- Recommendation: Define a canonical roster scope for each workflow, label all-squad versus current-season counts, and exclude non-current swimmers from meet entry unless the coach deliberately includes them.

#### F03 — Group Times can look like broken or missing data

- Severity: **Medium**
- Observed by: time-pressured authenticated tester
- Observed: A valid season, gender, and age selection populated swimmer names and “Previous Best” rows while leaving every event cell blank, with no explanation.
- Expected: The page should explicitly say when the selected cohort has no results in the selected season.
- Recommendation: Show a clear empty-data message, offer a one-click season with available results, or provide a “Has results” filter.

#### F04 — Cross-view result filters are not preserved

- Severity: **Medium**
- Observed by: time-pressured authenticated tester
- Observed: Switching from Group Times with Male and age 13 selected to Individual Times retained `gender=M&age_group=13` in the URL, but the destination controls showed all genders, no age selection, and all 280 swimmers.
- Expected: The selected cohort should remain active when moving between the two result views.
- Recommendation: Hydrate destination controls from the URL and preserve compatible filters consistently across views.

### Meet Planning and Entry

#### F05 — The meet-entry matrix does not scale to a large roster

- Consolidated severity: **High**
- Original ratings: High from the first-time tester; Medium from the time-pressured tester
- Observed: “Mark entries” opened all `280 swimmers × 18 events`. Gender and age filters were available, but there was no swimmer-name search, training-group filter, entered-only view, or persistent selected count. Coaches must scroll heavily in both directions to locate and review athletes.
- Expected: A coach should be able to jump to a swimmer, practice group, or current selection while retaining the useful bulk-edit matrix.
- Recommendation: Add name search, saved/training-group filters, selected/entered-only filters, and persistent selected-swimmer and entry totals.

#### F06 — Meet entry loses its originating meet context

- Severity: **Medium**
- Observed by: first-time and time-pressured authenticated testers
- Observed: `jialidun` → “Mark entries” opened a page titled “FMC Spreadsheet,” highlighted Team Results, and did not retain a clear meet breadcrumb. Cancel returned to generic Group Times rather than the `jialidun` meet detail.
- Expected: Entry editing should remain visibly part of the meet and return to that meet on Cancel or Save and exit.
- Recommendation: Keep the meet name and breadcrumb visible, align the active navigation state with meet preparation, and return both exit actions to the originating meet.

#### F07 — Cancel can discard entry changes without warning

- Severity: **Medium**
- Observed by: time-pressured authenticated tester
- Observed: After toggling an entry, Cancel navigated away immediately with no confirmation.
- Expected: A dirty entry session should warn before discarding unsaved work.
- Recommendation: Track dirty state and show “Discard unsaved entry changes?” while keeping Cancel immediate when nothing changed.

#### F08 — Workflow terminology changes between screens

- Severity: **Medium**
- Observed by: first-time authenticated tester
- Observed: “Mark entries” opened “FMC Spreadsheet.” The Quick Tour referred to “Swimmers” and “Group Sheet,” while the visible tabs were “Individual Times” and “Group Times.”
- Expected: Navigation, page titles, calls to action, and help content should use one stable vocabulary.
- Recommendation: Choose one naming system and update the meet actions, result tabs, page title, and tour copy together.

#### F09 — The entry age-filter default is ambiguous

- Severity: **Low**
- Observed by: first-time authenticated tester
- Observed: All age pills appeared unselected while all 280 swimmers were visible. A novice could read this as “no ages selected” rather than “all ages.”
- Expected: The unfiltered state should be explicit.
- Recommendation: Add an “All ages” option or visible “No age filter” text.

### Navigation, Orientation, and Onboarding

#### F10 — The owner landing emphasizes global administration over coaching work

- Severity: **Medium**
- Observed by: first-time authenticated tester
- Observed: Signing in through `/admin/` landed on a global Admin Console with two clubs and account controls. The tester had to infer that FMC was the relevant club and choose one of several row actions to reach normal coaching work.
- Expected: The primary next action into the coach's assigned club should be obvious, even for an owner account.
- Recommendation: Add a prominent “Open FMC dashboard” action or redirect single-club users to their club, with Global admin available as a secondary destination.

#### F11 — The Quick Tour is useful but hidden

- Severity: **Medium**
- Observed by: first-time authenticated tester
- Observed: Quick Tour was under More beside Relay Builder, Family Access, and Manage Club. Nothing on the Admin Console or first club landing prompted a new coach to open it.
- Expected: First-time guidance should be visible at the moment of initial orientation.
- Recommendation: Offer the tour on first club entry or place a persistent Help/Tour action or Home card in a more prominent location.

#### F12 — Analysis is valuable but not readily discoverable

- Severity: **Low**
- Observed by: first-time and time-pressured authenticated testers
- Observed: The first-time tester did not discover Analysis in the sampled navigation. The time-pressured tester found it only after entering an individual swimmer and considered the drawer the strongest feature in the app.
- Expected: Coaches should be able to discover a high-value feature without already knowing the exact drill-down path.
- Recommendation: Surface Analysis in relevant navigation, swimmer-card actions, contextual help, or the Quick Tour while retaining the useful drawer workflow.

#### F13 — Coach sign-in does not visibly confirm the selected club

- Severity: **Medium**
- Observed by: initial unauthenticated tester
- Observed: After choosing FMC or Rise, both coach login pages were headed only “Sign In.” A failed login leaves uncertainty about whether the coach chose the wrong club or entered the wrong credential.
- Expected: The sign-in page should keep the selected tenant visible.
- Recommendation: Use headings such as “Sign in to FMC Swim” and retain a clear “Change club” link.

#### F14 — Signup domain guidance makes club assignment ambiguous

- Severity: **Medium**
- Observed by: initial unauthenticated tester
- Observed: The FMC signup page said it was creating an FMC account but listed both FMC and Rise email domains as accepted; the Rise page did the same.
- Expected: The relationship between selected club, accepted email domain, and resulting account should be clear.
- Recommendation: Show only the selected club's domain or explain why both are accepted and how club assignment is determined.

#### F15 — Coaches with access problems have no support path

- Severity: **Medium**
- Observed by: initial unauthenticated tester
- Observed: A disallowed signup email received the domain list, but no instructions for obtaining access. Login also lacked a visible club-admin or support route.
- Expected: A blocked coach should know who can grant access or correct an account issue.
- Recommendation: Add “Need access? Contact your club administrator” with club-appropriate instructions.

#### F16 — Changing club from signup is indirect

- Severity: **Low**
- Observed by: initial unauthenticated tester
- Observed: Signup offered a link to sign in but no direct route back to club selection. Correcting an accidentally selected club required browser Back or navigating through login.
- Expected: Club selection should be directly reversible.
- Recommendation: Add a visible “Change club” link to signup.

#### F17 — The public landing explains the next click but not the product

- Severity: **Low**
- Observed by: initial unauthenticated tester
- Observed: The club-selection page clearly asked the user to select a club but did not explain what SwimResults does, what a coach should have ready, or where to get help.
- Expected: A first-time visitor should understand the product's value and support path before choosing a club.
- Recommendation: Add a short value statement and Help/Support link without cluttering the clean selection screen.

### Results, Swimmer Detail, and Sharing

#### F18 — Individual swimmer cards are not keyboard-operable

- Severity: **Medium**
- Observed by: time-pressured authenticated tester
- Observed: Swimmer cards behaved as mouse-clickable articles but were not focusable as links or buttons, so they could not be opened with Tab and Enter.
- Expected: Every interactive swimmer card should work from the keyboard and expose its role correctly.
- Recommendation: Render cards as real links or buttons with visible focus.

#### F19 — Quick Share does not state the exact exposed scope

- Severity: **Medium**
- Observed by: time-pressured authenticated tester
- Observed: With Swimmer1 Example selected, Quick Share described only `Scope: Results Page`. It was unclear whether the link would expose Blake, the active filters, or all team results.
- Expected: The coach should understand exactly which swimmers and data a family link will expose before creating it.
- Recommendation: Name and preview the scope, for example “Swimmer1 Example only” or “All FMC swimmers,” while retaining the sensible seven-day default.

#### F20 — Individual Times defaults to many zero-result swimmers

- Severity: **Low**
- Observed by: time-pressured authenticated tester
- Observed: The default list included all 280 swimmers, many with `0 results / 0 events / 0 meets`.
- Expected: A results workflow should prioritize swimmers who have results.
- Recommendation: Add a prominent “Has results” toggle, consider enabling it by default, or sort swimmers with results first.

#### F21 — Swimmer metadata uses an ambiguous timestamp

- Severity: **Low**
- Observed by: time-pressured authenticated tester
- Observed: Swimmer1 Example's secondary line read `M · 17-18 · 16:26 May 1`; the last value was unlabeled and not immediately coach-readable.
- Expected: Athlete metadata should use labeled, familiar fields.
- Recommendation: Label the field and use an unambiguous format such as `DOB May 1, 2008` or `Updated May 1 at 4:26 PM`.

### Accessibility and Responsive Behavior

#### F22 — Individual Times has an overwhelming heading and landmark structure

- Severity: **High**
- Observed by: accessibility tester
- Observed: The accessibility tree exposed 283 headings, including every swimmer as an `h3`, but no `h1`. It also exposed two `main` landmarks and multiple unlabeled asides.
- Expected: One page-level heading, one main landmark, labeled complementary regions, and swimmer entries represented as a list or interactive options rather than hundreds of headings.
- Recommendation: Add a descriptive `h1`, convert roster entries to list items/links/buttons, reserve headings for real sections, label complementary regions, and ensure there is exactly one `main`.

#### F23 — Dialogs lack accessible names

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: Meet Edit details, meet more-actions, and Roster swimmer-profile overlays were exposed as dialogs but had empty accessible names despite visible headings.
- Expected: Screen readers should announce the purpose or subject of each dialog.
- Recommendation: Connect each dialog to its heading with `aria-labelledby` or provide a specific `aria-label`.

#### F24 — Filter selection and sort direction are visual-only

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: Meet timing filters and Roster gender filters were plain buttons without an announced selected state. Sort arrows were visible, but accessible names announced only the column name, not ascending or descending order.
- Expected: Assistive technology should announce active filters and sort direction.
- Recommendation: Add `aria-pressed` to segmented filters and `aria-sort` to the active sortable column.

#### F25 — Mobile navigation leaves background content exposed

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: Focus was trapped within the mobile drawer, but the accessibility tree still contained the underlying Team Results controls and headings while the drawer was open.
- Expected: Background content should be inert and hidden from assistive technology for the duration of the modal navigation state.
- Recommendation: Apply `inert` and/or `aria-hidden` to the page behind the drawer while retaining the working focus trap and Escape behavior.

#### F26 — Mobile result columns are difficult to discover

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: At 390px, Individual Times showed Meet, Date, Event, and part of Time. Standard, Round, Place, and Flags required horizontal scrolling, but the scrollbar sat at the bottom of a tall, mostly empty pane with no nearby cue.
- Expected: Coaches should immediately recognize that more data is available or receive a layout designed for narrow screens.
- Recommendation: Prefer stacked result cards or prioritized mobile columns. Otherwise, add a strong scroll cue and keep the horizontal scrollbar close to the table.

#### F27 — Repeated admin action links are indistinguishable out of context

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: Both club rows exposed links named only “Results,” “Spreadsheet,” “Family Access,” “Manage,” and “Edit Club.” A screen-reader link list cannot tell which club each link opens.
- Expected: Link names should remain unique outside their visual table-row context.
- Recommendation: Include the club in each accessible name, such as “FMC Swim results,” using visible or visually hidden text.

#### F28 — A Roster swimmer link points somewhere different from its normal click

- Severity: **Medium**
- Observed by: accessibility tester
- Observed: After arriving at Roster from a meet detail, the swimmer row's rendered link target pointed back to the prior meet with `?swimmer_id=…`, while a normal click was intercepted and opened a profile on the Roster URL. Copying the link or opening it in a new tab would produce a different destination.
- Expected: The fallback `href` and enhanced click behavior should have equivalent destinations.
- Recommendation: Generate the fallback URL from the current Roster page and use JavaScript only to enhance it into a modal.

#### F29 — Backward focus briefly escapes Edit Meet

- Severity: **Low**
- Observed by: accessibility tester
- Observed: Shift+Tab from the initially focused Close button moved focus to the document body; the next Tab returned to Close.
- Expected: Focus should wrap directly to the dialog's last control.
- Recommendation: Include backward wrapping in the dialog focus trap.

#### F30 — Public mobile inputs have small touch targets

- Severity: **Low**
- Observed by: initial unauthenticated tester
- Observed: Public-page inputs were approximately 26px tall while primary buttons were about 44px. The layout remained readable with no horizontal overflow, but text fields felt undersized for touch.
- Expected: Primary form controls should offer comfortable touch targets.
- Recommendation: Increase input height and interactive area toward 44px.

### Forms and Error Recovery

#### F31 — Authentication errors clear too much state and do not guide focus

- Severity: **Medium**
- Observed by: initial unauthenticated tester
- Observed: Invalid login, disallowed signup email, and password mismatch cleared every field, including email. Focus returned to the page rather than the error or first invalid control.
- Expected: Recoverable values should remain, passwords should clear, and focus should move to actionable error feedback.
- Recommendation: Preserve email, clear only password fields, associate errors with controls, and focus the error summary or first invalid field.

#### F32 — Password requirements and reveal controls are missing

- Severity: **Medium**
- Observed by: initial unauthenticated tester
- Observed: Signup did not show password requirements before submission and provided no show-password control.
- Expected: A coach should be able to choose and verify a valid password confidently before submitting.
- Recommendation: Display requirements beside the field and add an accessible password reveal control.

## What Worked Well

- Club selection was clean, immediately understandable, and responsive down to 320px. Sign In and Sign Up actions were prominent.
- Public forms were short, clearly labeled, used useful autocomplete and native required-field validation, and had logical keyboard order. Error wording was plain and security-conscious. The skip link became visible on focus.
- The admin login had correctly labeled fields, `lang="en"`, one clear `h1`, and a working skip link with strong visible focus.
- Password reset was especially strong: it explained the one-hour expiry, suggested checking spam, used the same confirmation regardless of account existence, and linked clearly back to sign-in.
- The visual hierarchy was consistent and credible. Club and account context generally remained visible, and the main navigation mostly matched coach concepts.
- The Admin Console made cross-club access fast with direct links to Results, Spreadsheet, Family Access, Manage, and Edit Club.
- The FMC Home page was highly scannable once reached: season, roster count, today/upcoming activity, recent meets, and task-oriented shortcuts were easy to find.
- Meets clearly separated “Add past meet” from “Plan future meet,” with useful explanations of result upload versus advance planning. Search, season, timing filters, sorting, statuses, empty-state text, and Clear filters were understandable.
- Meet detail was excellent: date, course, location, entries, results, deadline, readiness guidance, and next actions were visible without hunting.
- The entry grid had strong spreadsheet ergonomics: sticky swimmer/event headers, immediate entry feedback, horizontal and vertical scrolling, keyboard instructions, gender and age filtering, export, and descriptive control names such as “Swimmer1 Example, 50 FR, not entered.”
- Roster management was well organized. Season, gender, age, bulk selection, archive controls, and name/USA Swimming ID search were discoverable; searching immediately narrowed the list.
- Roster checkboxes and row actions had strong contextual accessible names, and destructive batch actions stayed disabled until a selection.
- Individual result detail aligned meet, date, event, time, improvement, standards, round, place, and flags in a compact table.
- The Analysis drawer was the standout feature for the time-pressured tester: personal best, trend wording, standards, chart, event selection, goal time, and history appeared without losing the swimmer page.
- Quick Share was concise and defaulted to a seven-day expiration rather than permanent access.
- The four-step Quick Tour was concise and action-oriented. Its explanation that family links are read-only and revocable increased confidence.
- Destructive actions were not presented casually, meet deletion was visually distinguished, and Relay Builder was appropriately labeled Experimental.
- Mobile navigation had useful labels and expanded state. Escape closed it and restored focus. Dialogs generally moved focus inside, hid background content, closed with Escape, and restored focus.
- Core Roster mobile layouts stacked cleanly without document-wide overflow, and admin tables retained visible horizontal scrolling rather than clipping data.

## Coverage Limits

- Testing used one FMC owner-level account. Rise, ordinary coach/admin role differences, and multi-club permission variations were not tested.
- No meet, swimmer, entry set, share link, account, permission, or club setting was created, saved, revoked, archived, removed, or deleted.
- Upload validation and real HY3 ingestion were not tested.
- Parent-facing link rendering, email delivery, slow-network behavior, and concurrent editing were not tested.
- Accessibility coverage used browser keyboard behavior and accessibility-tree inspection, not screen-reader audio. Browser zoom, high-contrast modes, and cross-browser behavior were not tested.
- The agents sampled, but did not exhaustively exercise, Relay Builder, Family Access, Manage Club, account management, and every result/analysis combination.
- Findings describe what the rendered UI communicated with the current local test data. They do not assume a particular implementation cause.
