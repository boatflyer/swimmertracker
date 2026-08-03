# Product Design Working Document

Status: brainstorming draft  
Last updated: 2026-08-01

This is a working document, not a settled specification. Its purpose is to help us decide what Swim Results should feel like before we start another large UI rewrite.

## The design problem

The app is powerful, but it currently makes people learn its structure before they can benefit from it.

A parent usually arrives with a simple question:

- How did my swimmer do?
- Did they improve?
- What was their best time?
- Are they close to a qualifying cut?

A coach usually arrives with a different job:

- Import the latest meet.
- Find a swimmer or group.
- Compare times.
- Build a relay.
- Share useful information with families.

The current navigation is organized around implementation features—Results, Spreadsheet, Relays, Upload, Links, and Manage. That is understandable to someone who already knows the app, but it does not naturally answer either user's questions.

## What seems difficult today

These are hypotheses based on the current screens and the parent's feedback. We should verify them with real users.

### 1. There is no true starting point

Most pages open with a large blank state and ask the user to make several choices. The interface does not tell a first-time user what is useful, what is new, or what to do next.

Examples:

- Results opens with hundreds of swimmers and an empty detail panel.
- Spreadsheet requires four correct selections before showing anything.
- Relays requires four selections before showing anything.
- Upload and Links use most of the screen for an otherwise small task.

### 2. Parent and coach experiences are too similar

Parents receive fewer permissions, but the visible information model still feels like a coaching database. A parent should not need to understand roster filters, course codes, standards tables, spreadsheet controls, or internal sharing scopes just to check a swimmer's latest meet.

### 3. The navigation describes features instead of goals

Several labels are accurate but unfamiliar:

| Current label | Likely interpretation problem | Possible label |
| --- | --- | --- |
| Results | Could mean meet results, team results, or one swimmer | Swimmers |
| Spreadsheet | Describes the format rather than the job | Group Times |
| Relays | Mostly clear, but does not imply recommendations | Relay Builder |
| Upload | Upload what? | Import Meet |
| Links | Too generic | Family Sharing |
| Manage | Manage what? | Club Admin |
| HY3 | Industry-specific file jargon | Meet File, with “HY3” as supporting text |

user: not a big issue

### 4. Powerful information is presented all at once

National standards, regional cuts, age-group cuts, personal bests, rounds, flags, sparklines, meet history, and filters compete for attention. Experienced coaches may want all of it. Parents and new coaches need a clear summary first and details on demand.

user: different user experience then, as in 2

### 5. The interface is calm but visually flat

Large white panels, small muted labels, and generous empty areas make the app feel clean, but they do not create a strong reading order. Primary actions, selected context, summaries, and next steps often have similar visual weight.

user: not a big issue currently

### 6. The app does not remember enough context

Users repeatedly select a season, course, age group, gender, and swimmer. Reasonable defaults and remembered choices could remove much of this work without hiding control from advanced users.

## Proposed product direction

Keep the powerful data engine, but build two clearly different experiences on top of it:

1. A focused family experience for understanding one swimmer or one shared group.
2. A task-oriented coach workspace for managing a team and exploring detailed data.

The goal is not to remove capability. It is to decide when each capability appears.

## Experience 1: families

### Default family landing page: Swimmer Overview

A swimmer-specific shared link should open directly to that swimmer, not to the full roster.

The first screen should answer the most common questions without filters:

- swimmer name, age group, and club;
- latest meet and date;
- number of swims and personal bests at that meet;
- biggest improvement;
- current best times in recent events;
- qualifying achievements or progress toward the next relevant cut;
- a clear button to see all results.

Possible layout:

```text
┌──────────────────────────────────────────────────────────────┐
│ Alex Morgan                                  FMC Swim        │
│ 13–14 Girls                                                  │
├──────────────────────────────────────────────────────────────┤
│ Latest meet: Spring Invite · May 12                          │
│ 6 swims      3 best times      Biggest drop: 2.14 sec        │
├───────────────────────┬──────────────────────────────────────┤
│ Recent best times     │ Championship progress                │
│ 100 Free     1:02.18  │ 100 Free · 0.82 sec from Regionals   │
│ 100 Back     1:11.42  │ 50 Free  · Regionals qualified       │
├───────────────────────┴──────────────────────────────────────┤
│ [View all results]          [What do these standards mean?]  │
└──────────────────────────────────────────────────────────────┘
```

This is a summary, not a replacement for detailed results.

### Family navigation

Keep it intentionally small:

- Overview
- Results
- Progress
- Quick Tour

For a group spreadsheet link:

- Group Times
- Standards explanation

Do not show coach navigation in a disabled or unfamiliar form.

### Family-friendly results

Default to cards or a simple event-grouped list on phones. The full table can remain available on larger screens or behind an “Detailed table” control.

Each result should lead with:

1. event and time;
2. improvement or personal-best status;
3. meet and date;
4. standard/cut information in plain language;
5. round, place, and technical flags as secondary details.

Instead of showing `AA`, `Regionals`, and `Age Groups` without explanation, a selected badge could say:

> Regional qualifying time · 0.54 seconds faster than the cut

or:

> 0.82 seconds away from the Regional cut

## Experience 2: coaches

### Default coach landing page: Team Dashboard

The first page after sign-in should show useful state and common actions:

- latest imported meet;
- whether the import succeeded and how many swimmers/results were added;
- pending verified access requests;
- recent share links;
- quick swimmer search;
- shortcuts for Import Meet, Group Times, and Relay Builder;
- possible data issues, such as swimmers without IDs or an import with zero matching team members.

This turns the app from a collection of tools into a workspace.

Implementation note (2026-08-02): the dashboard is now the coach landing page. It uses an automatically rotating suggestion carousel, upcoming/past meet tabs, permission-aware task cards in coaching-workflow order, task filters, and a remembered “continue where you left off” action. Decorative statistics and instructional carousel chrome were removed because they did not help a coach finish a task. Meet rosters now use direct swimmer search and filters instead of requiring reusable groups first. Quick swimmer search and data-quality warnings remain candidates for later refinement after coach feedback.

Family sharing is treated as an action rather than a primary destination. **Family Access** lives under More and remains available from contextual Share controls and the dashboard. Its workspace creates access directly, defaults to a seven-day expiration, and keeps copy, preview, last-opened, expiry, and revoke controls together.

### Proposed coach navigation

Desktop navigation should have four primary destinations and one overflow/admin area:

- Home
- Swimmers
- Group Times
- Relay Builder
- More

Inside More:

- Import Meet
- Family Sharing
- Club Admin, when permitted
- Quick Tour

An alternative is grouped navigation:

| Group | Pages |
| --- | --- |
| Team | Home, Swimmers |
| Performance | Group Times, Relay Builder |
| Operations | Import Meet, Family Sharing |
| Administration | Coaches, Export, Club Settings, Diagnostics |

The grouped version is clearer for large screens. The five-item version is simpler on mobile. We can use both presentations with the same underlying structure.

## Page-level redesign ideas

### Swimmers

Current strength: fast roster browsing and detailed results.

Proposed changes:

- Put one prominent search field at the top: “Find a swimmer.”
- Show recently viewed swimmers before the complete roster.
- Remember the last selected swimmer.
- Move gender and age group into an optional Filters panel.
- After selection, lead with a swimmer summary instead of immediately leading with a dense table.
- Use tabs: Overview, Results, Progress.
- Keep the detailed results table for coaches, but allow simpler event grouping for families.
- Move the standards legend beside the first place it is used or into a help popover; do not require users to decode nine pills before selecting a swimmer.

### Group Times

Current strength: it reproduces a workflow coaches already value.

Proposed changes:

- Preserve the actual spreadsheet grid.
- Add saved views such as “13–14 Girls · Short Course” and remember the last view.
- Make season default to the current or latest season.
- Ask for course only when both yard and meter data are available.
- Combine gender and age group into a single Group selector when that matches how coaches think about their roster.
- Show useful suggestions before the first sheet is generated, rather than an empty page.
- Add a visible “Reset view” action and a compact summary of the active choices.
- Keep advanced standards and fixed-column controls out of the initial visual hierarchy.

A possible first-run selection becomes two choices instead of four:

```text
Group: 13–14 Girls        Course: Short Course Yards
Season: 2025–26 is selected automatically
```

### Relay Builder

Proposed changes:

- Rename the page from Relay Manager to Relay Builder.
- Lead with “Build a relay” and explain that suggestions use recorded best times.
- Remember the current season and group from Group Times.
- Choose the relay event after the group is loaded, or show event cards instead of another dropdown.
- Display the recommended lineup first, then alternates and manual editing.
- Clearly mark missing-event data and why a swimmer was not considered.

### Import Meet

Proposed changes:

- Replace the browser's default file input with a large drop area.
- Use the title “Import Meet Results”; explain “Upload the HY3 meet file” below it.
- After selection, show filenames, sizes, and the number of files before import.
- Show a clear progress state and a useful completion summary.
- Put import history on the same page so coaches can confirm what has already been loaded.
- Replace “Sandbox” language with “Import History” or “Meet File Inspector,” depending on its actual purpose.

### Family Sharing

Proposed changes:

- Start from the question: “What do you want families to see?”
- Offer clear cards: One Swimmer, One Group, All Results.
- Show the selected people/group before creating the link.
- Use human expiration choices and explain the safety trade-off of Never.
- Put Copy, Preview, and Revoke actions together.
- Allow the coach to preview the exact family experience before sending.

### Club Admin

Proposed changes:

- Split the current long Manage page into task tabs or sections:
  - Access Requests
  - Coaches and Permissions
  - Roster
  - Export
  - Club Settings
- Show verified access requests as an inbox with a clear count and recommended next action.
- Keep destructive club settings visually separate.

## Visual design direction

The current paper, ink, and rust palette has personality and should not be discarded automatically. The redesign should make it easier to read and act, not turn the app into a generic blue dashboard.

Keep:

- warm neutral background;
- restrained rust accent;
- readable tables;
- compact standard colors;
- minimal animation;
- strong print/export presentation.

Improve:

- stronger contrast between page title, summary, controls, and detail;
- fewer large empty bordered panels;
- larger touch targets and primary actions;
- more obvious selected state;
- fewer all-uppercase micro-labels;
- clearer icons paired with text;
- consistent spacing and control height;
- one clear primary action per surface;
- meaningful empty states with an action, recent item, or example.

## Interaction principles

### 1. Show value before configuration

Use recent, current, or shared context to render something useful immediately. Ask for choices only when the app cannot infer them safely.

### 2. Prefer progressive disclosure

Show the summary first. Put technical detail, complete standards tables, and advanced filters behind deliberate controls.

### 3. Preserve context across pages

If a coach is looking at 13–14 Girls in Group Times, Relay Builder should start with that group. If a user returns to a swimmer, restore the swimmer and previous tab.

### 4. Use plain language first

Say “Short Course Yards (SCY)” the first time, then use SCY. Say “meet results file (HY3)” before relying on HY3 alone.

### 5. Explain unusual states at the point of use

Do not make users open the Quick Tour to understand why a time is italic, why a swimmer is absent, or why a page is empty.

### 6. Design mobile as a primary experience

Parents will commonly open shared links from a phone. The family experience should work as a comfortable single column without horizontally scrolling a desktop table.

### 7. Keep expert speed

Simplifying the initial interface must not slow down experienced coaches. Remembered views, keyboard navigation, compact tables, and advanced controls should remain available.

## Accessibility baseline

- Minimum 44px touch targets for primary interactive controls on mobile.
- Visible keyboard focus on every interactive element.
- Text alternatives for icons; important actions should not be icon-only.
- Color is never the only explanation of a standard or qualification.
- Tables have a usable card/list alternative on small screens when practical.
- Empty, loading, success, and error states are announced and visually distinct.
- Avoid low-contrast muted text for information users need to complete a task.

## Suggested redesign sequence

### Phase 1: observe and measure

- Ask the parent to repeat their first session while narrating what they expect.
- Ask two coaches to complete five common tasks without guidance.
- Record where they hesitate, backtrack, or ask what a term means.
- Identify the top three parent jobs and top five coach jobs.

### Phase 2: information architecture

- Decide parent navigation and coach navigation.
- Decide the default landing page for each role.
- Agree on user-facing page names.
- Decide whether swimmer-specific family links should become the default sharing workflow.

### Phase 3: low-fidelity prototypes

Prototype only these flows first:

1. Parent opens a swimmer link and understands the latest meet.
2. Parent finds a swimmer's best 100 Free time.
3. Coach imports a meet and confirms success.
4. Coach opens the 13–14 Girls group sheet.
5. Coach creates and previews a family link.

Do not start with a site-wide CSS rewrite. Validate structure and wording before polishing colors and shadows.

### Phase 4: design system and implementation

- Formalize typography, spacing, button, form, card, badge, table, and feedback-state patterns.
- Build shared Jinja/CSS components without adding a frontend build step.
- Implement one complete vertical slice, preferably the family swimmer experience.
- Test it on phone and desktop with real users before migrating every coach page.

## Decisions for us to make together

These questions materially change the redesign:

1. Should most family links open one specific swimmer, one group, or the entire team roster?
2. What did the parent try to do first, and where did they get stuck?
3. Do coaches think of the spreadsheet as the main product, or as one tool among several?
4. Should the coach home page prioritize recent activity, quick actions, or team performance summaries?
5. Which terms do real coaches already use: spreadsheet, group sheet, time sheet, standards, cuts, HY3?
6. How often are parents using phones versus laptops?
7. Should shared family pages use the club's name/colors more prominently than the coach workspace?
8. Is the desired personality closer to a polished sports app, a serious coaching tool, or a familiar modern spreadsheet?

## Initial recommendation

Start with the family experience, because it has the clearest job and the least need for dense controls. Build a swimmer-specific Overview that immediately shows the latest meet, improvements, best times, and qualifying progress. At the same time, rename the coach navigation and add a simple dashboard, but postpone a full spreadsheet visual rewrite until we observe how coaches actually use it.

The first success test should be:

> A parent opens a link on their phone and, without instructions, can explain how their swimmer did at the latest meet within 15 seconds.

## Decisions adopted for the current coach workflow

The first implemented slice follows the planning discussion without treating the whole redesign as finished:

- **Import is staged.** Coaches first review meet details, then resolve missing-ID swimmers, then commit the import. External/school files hide source-team controls; high-confidence identity matches are visibly preselected, while fuzzy suggestions require an explicit decision.
- **Identity is source-independent.** HY3 and roster imports can converge on the same swimmer profile; provisional profiles may exist before a USA Swimming ID becomes available.
- **Meet planning exists before results.** Coaches can schedule meets, search and filter the roster to add swimmers directly, capture attendance, and later connect imported results to that plan.
- **Team Results is one destination with two views.** Swimmer history and the group sheet have stable URLs and visible tabs, while the coach's last view is remembered.
- **New work follows domains.** Import identity and meet planning live in their own repository/service/web modules instead of growing auth or the HY3 parser into new monoliths.

Still intentionally deferred: a purpose-built family overview, saved result views, and deeper page-by-page visual refinement. Those need user observation rather than assumptions.
