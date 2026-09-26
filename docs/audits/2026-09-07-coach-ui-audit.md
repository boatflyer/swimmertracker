# Coach UI audit — September 7, 2026

**Perspective:** an experienced swim coach learning the app for the first time.

**Verdict:** This is a capable desktop results workspace with useful coaching depth. Individual history, analysis, group comparisons, and spreadsheet exports are its strongest features. I would use those features at my desk today. I would want the mobile Group Times obstruction, sharing-scope surprises, and inconsistent meet-entry counts resolved before relying on it throughout a meet weekend.

The main problem is not localhost speed. It is preserving context and making the interface's promises match its behavior.

## Scope and method

Audited the running site at `http://localhost:6321` using real Chromium, its actual response CSP, and the repository's feature contracts, templates, and JavaScript. Used the authorized owner session to inspect coach workflows in FMC, and inspected the unconfigured Rise dashboard. Also opened family views in separate browser contexts.

- Desktop: 1440 × 1000. Phone: 390 × 844. Public forms also checked at 320 × 640.
- Exercised direct loads and dynamic navigation, filters, dialogs, keyboard interactions, downloads, result analysis, entry toggling, and retained import review.
- Observed 284 current-roster swimmers and 25 meets across all seasons. The default current-season meet view was empty.
- Captured screenshots and browser measurements locally. No JavaScript page errors or CSP violations were observed in the instrumented workflows; this is not a guarantee for untested branches.
- Created one temporary family link, inspected it, revoked it, and verified reopening returned **403**. The inactive record remains in Family Access/audit history. Existing-link previews may update last-opened timestamps.
- Did not save roster/meet/entry changes, import results, transfer athletes, modify accounts, send registration/reset emails, or exercise destructive actions. Entry toggles were restored without saving. The downloaded workbook was opened successfully.

This is a broad UI and usability audit, **not an end-to-end certification of every data mutation or authorization role**. Owner access cannot establish exactly what a restricted or pending coach sees. Conclusions below distinguish browser evidence from source review and design judgment.

## Prioritized findings

### 1. High — Mobile Group Times hides all time cells

**Reproduce:** At 390 px width, open Group Times; select 2025–2026 Short Course, Male, 15–16. Scroll the grid horizontally.

The grid viewport measures **322 px**, but its pinned Athlete and Row columns measure **208 + 176 = 384 px**. They cover the entire available width. After scrolling 800 px horizontally, hit-testing found **zero exposed result cells**. This is more than an inconvenient wide table: the coach cannot use the central feature in this phone layout.

**Change:** On phones, combine or collapse the pinned identity columns, or provide an event-focused results list. Keep an actual time column visible and tappable. Collapsing the large filter area after selection would also recover useful vertical space.

**Evidence:** [sheet.css](/home/boatflyer/projects/swimresults/static/sheet.css:63), [pinned-column rules](/home/boatflyer/projects/swimresults/static/sheet.css:829). Browser screenshot: `/tmp/swim-ui-audit/mobile-grid-scrolled.png`.

### 2. High — Meet readiness and the entry editor disagree

**Reproduce:** Open `/club/fmc/meets/15`, then **Mark entries**.

The meet page reports **0 entries / 0 swimmers**. Its editor reports **146 swimmers · 18 events · 561 entries**, with existing X marks. A new coach cannot tell which count to trust.

The source explains the difference: the meet summary counts saved entry rows, while the editor combines those rows with entries derived from linked results. Their roster scopes also differ. This finding does not imply the 561 selections were lost or newly written.

**Change:** Use a consistent effective-entry definition, or explicitly distinguish “saved planned entries” from “participation inferred from results.” Show the distinction before the coach opens the editor.

**Evidence:** [meet counts](/home/boatflyer/projects/swimresults/src/swimresults/meets/repository.py:33), [editor assembly](/home/boatflyer/projects/swimresults/src/swimresults/meets/service.py:93), [readiness display](/home/boatflyer/projects/swimresults/templates/planned_meet_detail.html:57).

### 3. High — Quick Share can broaden a carefully selected group

**Reproduce:** In Group Times, select Male and both 15–16 and 17–18, then open Quick Share.

The dialog switches to **“Group Times · all available groups”** and says the recipient can choose among all available filters. The broadening is disclosed in the dialog, but it is a surprising consequence of selecting a second age group. A coach expecting to share the visible training group could easily overlook it.

**Change:** Preserve the selected groups, or stop creation with an explicit choice of supported scope. Do not automatically turn a narrow selection into all-group access.

**Evidence:** Browser reproduction; [share context](/home/boatflyer/projects/swimresults/static/sheet.js:1537), [fallback scope](/home/boatflyer/projects/swimresults/static/share.js:93).

### 4. Medium — The single-group sharing promise includes a restriction the request does not save

For an SCY group, Quick Share says **“Shares only this season, gender, age group, and course.”** The creation request sends season ID, gender, and age group, but no course restriction. The temporary family link offered both Short Course and Long Course for the same year.

Selecting Long Course was possible. This probe did **not** establish that a populated opposite-course result sheet was returned, so this report does not claim a demonstrated disclosure of those results. The visible promise and permission representation nevertheless need reconciliation.

**Change:** Enforce the advertised course restriction through creation and reads, or accurately describe the broader scope. Include a recipient preview before creation.

**Evidence:** Temporary-link browser test; [scope copy](/home/boatflyer/projects/swimresults/static/share.js:89), [creation fields](/home/boatflyer/projects/swimresults/static/share.js:123), [family-link handling](/home/boatflyer/projects/swimresults/src/swimresults/access/family_web.py:130).

### 5. Medium — Several overlays break keyboard expectations

Three separate browser observations:

- **Analysis:** Escape does not close the panel; focus remains on the background Analyze button when it opens.
- **Relay editor:** Escape does not close it; focus remains outside. The editor has no dialog role, and its swimmer checkboxes lack individual accessible labels.
- **Quick Share:** Focus starts inside, but tabbing past Create Link moves into the background roster filters despite `aria-modal="true"`.

Native meet/export dialogs behaved better, including accessible names. The mobile navigation drawer also passed Escape, focus restoration, and navigation after allowing its close transition to finish.

**Change:** Apply the app's existing dialog/focus behavior consistently: focus inside on open, contain focus, Escape to close, restore focus, and make the background inert where appropriate.

**Evidence:** [analysis.js](/home/boatflyer/projects/swimresults/static/analysis.js:43), [relay editor](/home/boatflyer/projects/swimresults/templates/relays.html:133), [Quick Share](/home/boatflyer/projects/swimresults/templates/_context_share.html:9).

### 6. Medium — “Open results” loses the meet I was working on

The action on a meet with imported results points to the general results page without a meet filter. The coach must find a swimmer and reconstruct the meet context manually.

**Change:** Carry the meet and relevant roster/result season into the destination. Give the results view a clear return-to-meet action.

**Evidence:** [meet action](/home/boatflyer/projects/swimresults/templates/planned_meet_detail.html:26).

### 7. Medium — Password recovery exists but is undiscoverable from sign-in

`/login` has no Forgot password link. The club-specific reset-request page works when opened directly, but a signed-out coach has no visible path to it from the global login screen.

**Change:** Add recovery to global sign-in and handle club selection or membership resolution within that flow.

**Evidence:** Desktop and phone browser checks; [login.html](/home/boatflyer/projects/swimresults/templates/login.html:20).

### 8. Medium — The documented meet-program feature has no discoverable editor

Feature F15 describes defining offered events from meet detail/entry mode. I found no offered-event editor in either UI or their frontend handlers. The backend exposes an events command, and the entry builder falls back to the full catalog when no program is saved.

As a coach, I need to restrict selections to events actually offered at this meet. An API capability alone does not complete that workflow.

**Change:** Expose a program editor from meet setup or entries; make “all catalog events” an explicit choice. Reconcile the feature documentation if this UI is intentionally deferred.

**Evidence:** [events command](/home/boatflyer/projects/swimresults/src/swimresults/meets/entries_web.py:68), [catalog fallback](/home/boatflyer/projects/swimresults/src/swimresults/meets/service.py:103), `templates/planned_meet_detail.html`, `templates/spreadsheet.html`.

### 9. Medium — Roster onboarding assumes I already know the import format

The manual-add form clearly exposes identity fields. The roster import dialog only asks for a CSV/Excel file; no sample/template download is offered. Season setup documents required identity columns, but a new coach still has to construct the file and infer acceptable formatting. Authoritative replacement can archive omitted swimmers, making preview clarity especially valuable.

**Change:** Provide a downloadable template, example date/ID formats, and a preview stating added, retained, changed, and archived counts before committing a replacement.

**Evidence:** Browser inspection of Add swimmer/Import roster; [roster template](/home/boatflyer/projects/swimresults/templates/roster.html), [season setup](/home/boatflyer/projects/swimresults/templates/current_season_setup.html:105). The preview recommendation is a design improvement, not a claim that every import path lacks validation.

### 10. Medium — First-use help and empty states are slightly out of step with the app

- The tour starts with planning meets, although a new club first needs a roster. Rise's unconfigured Home handles this prerequisite more clearly.
- The tour says “HY3 or ZIP,” omitting supported direct MDB files.
- Individual Times' no-match message sends users to **Manage Club** for roster setup instead of offering a direct Roster/setup action.
- Home says “No meets yet” when the current season is empty, although 25 historical meets exist. “No meets in this course season” would avoid doubt about whether imports disappeared.

**Change:** Include the roster prerequisite in onboarding, use format-neutral import copy, and make empty-state actions specific to the current context and permissions.

**Evidence:** Browser tour, search and dashboards; [help.html](/home/boatflyer/projects/swimresults/templates/help.html:27), [dashboard.html](/home/boatflyer/projects/swimresults/templates/dashboard.html:75), `templates/index.html`.

### 11. Medium — Relay estimates need an explanation a coach can inspect

Free and medley lineups rendered; custom-edit apply/reset worked. The source subtracts **0.5 seconds for relay starts after the lead-off**, but the visible result is labeled “Expected Time” without explaining that assumption. Experimental status alone does not explain how to interpret the estimate.

**Change:** Display a short calculation note, distinguish recorded times from adjusted splits, and state that edits are what-if calculations rather than saved meet entries. Keep the existing solver limits.

**Evidence:** [relay service](/home/boatflyer/projects/swimresults/src/swimresults/results/relays/service.py:35), [client adjustment](/home/boatflyer/projects/swimresults/static/relays.js:11), [display label](/home/boatflyer/projects/swimresults/templates/relays.html:86).

### 12. Lower — Secondary presentation details add avoidable effort

- Roster and Family Access retain roughly 760 px tables on a phone; Meets uses a 920 px table. Horizontal scrolling is contained, but actions are hard to discover. Compact row cards would help.
- Sort buttons measured about 14.5 px high; the Quick Share icon is 30 px. Larger touch targets would suit poolside use.
- Group Times and Relays have no semantic H1. Relay Builder particularly needs a persistent page title.
- Family-link dates omit year and timezone. An active link appeared created Sep 6 and expiring Aug 13, an apparently reversed chronology without the year. This is a display ambiguity, not proof that expiration enforcement is broken.
- Retained uploads expose long storage-generated filename prefixes as primary labels. Show the original filename and meet/date prominently; put storage details in disclosure.
- Athlete transfers require a numeric swimmer ID and display numeric history identifiers. This owner-only tool would benefit from searchable swimmer selection and human-readable names.
- An unknown public URL returned bare “Not found”; the tenant 404 offers recovery navigation. Make public recovery equally useful.

## Speed and responsiveness

Fresh browser contexts, three samples per desktop page, local server, no network throttling. “Ready” means the page milestone used by the probe: loaded Home markup, initialized roster table, rendered swimmer cards, or rendered group cells. These are practical navigation measurements, not Lighthouse scores, INP measurements, or production SLAs.

| Page / task | Median | Observed range |
| --- | ---: | ---: |
| Home | 279 ms | 240–354 ms |
| Roster, 284 swimmers | 887 ms | 825–1,069 ms |
| Individual Times, 284 cards | 561 ms | 522–597 ms |
| Group Times, boys 15–16, 2025–2026 SCY | 596 ms | 564–618 ms |

Additional observations:

- Home/results HTML time to first byte was usually about 15–25 ms; the roster was about 106–109 ms in the three-sample run.
- A populated Group Times API request took about 102–120 ms in that run and transferred about 186 KB. The standards request transferred about 229 KB.
- One free-relay generation took **1.19 s**, with roughly 1.16 s in its API request. This is a single sample, not a comparative benchmark.
- Name search and event search made **zero fetches**. Name search also remained local after dynamic Group Times → Individual Times navigation.
- Excel export produced a valid 20,863-byte workbook with Boys 15 and Boys 16 sheets. This verified download and readability, not exhaustive cell-by-cell parity.
- CSV ZIP export also succeeded, containing Boys 15.csv and Boys 16.csv with a clean archive-integrity check.
- The public login page loaded 16 local JavaScript files and both stylesheets: about **351 KB transferred** for those local assets, before Alpine/font resources. Much of that code serves authenticated workflows.

With a fresh context, **150 ms simulated latency, 200 KB/s download, and 4× CPU slowdown**, Individual Times took **5.26 s** and Group Times **5.87 s** to the same ready milestones. Each is one synthetic phone-sized sample; actual phones and hosting will differ.

**Performance priorities:** avoid loading the entire coach workspace on public auth pages; consider cache/compression behavior for standards and result payloads; retain local filtering; investigate relay API cost if repeated measurements reproduce it. Preserve component registration order and dynamic-navigation behavior when changing script loading.

## Feature coverage

“Inspected” means the UI/source was assessed without committing its mutation. “Exercised” means an interaction was performed, with any narrower limit stated.

| Contract / area | Coverage and coach assessment |
| --- | --- |
| F01, F42 — Gateway, club directory, global login | Exercised public navigation, club search/no matches, password reveal, and authorized owner sign-in. Clean entry screens. Multi-membership coach choice not exercised. |
| F02, F04 — Signup, verification, password recovery | Forms inspected at desktop/phone sizes. No accounts created or mail sent; token completion not tested. Recovery discoverability needs fixing. |
| F03, F05, F39 — Sessions, navigation, keyboard/mobile | Sign-in, direct/dynamic navigation, mobile drawer, focus restoration exercised. Coach logout not exercised; roles beyond owner/family not validated. Overlay and mobile-grid issues above. |
| F06–F09 — Home, season setup/edit, roster browsing | Configured/unconfigured Home, configured season editor, roster filters inspected. Strong next action on unconfigured Home. No season or membership saved. |
| F10–F13 — Manual identity, roster import, remove/archive/restore | Add/import dialogs and Archive inspected; source contracts reviewed for removal/history. No swimmers changed, archived, or restored. Improve import guidance. |
| F14–F15 — Meet creation/detail/edit/program/deletion | All-season filtering, create dialog, meet detail and edit controls inspected. No meet saved/deleted. Program editor not discoverable. |
| F16–F17 — Entries and exports | Populated 146-swimmer/18-event editor opened. Click + Space toggling and unsaved-navigation warning exercised; changes restored, no save. Export controls inspected; entry-file contents not separately validated. |
| F18–F20 — Result upload, matching and saved review | Invalid extension rejected locally and Continue disabled. Past-file disclosure and retained review opened. New upload/ambiguous matching/confirmation not committed. |
| F21–F22 — Individual Times | Populated roster, local name/event search, swimmer detail, result-season selection, Personal Bests toggle, meet selection, mobile cards, and dynamic return exercised. Selected swimmer survived result filtering. Roster selection/history separation is useful but needs clear teaching. |
| F23, F27 — Analysis and standards | Real chart, PB/trend, standards, event/course controls and supporting history inspected. Entering a 1:40.00 goal against a 1:43.66 PB displayed a 3.66 s gap. Group inspector opened and dismissed. No independent recalculation of all standards or eligibility. |
| F24–F26 — Group Times and export | Historical populated grid, multiple age groups, horizontal scrolling, cell inspector, standards controls, and real XLSX/CSV ZIP downloads exercised. Both files opened successfully. Strong desktop utility; phone obstruction is the top usability defect. |
| F28 — Relays | Free and medley generation, editor, custom input/apply/reset exercised. No results changed. Needs accessible editor and explicit estimate assumptions. |
| F29–F31 — Family Access | Existing recipient view opened separately; temporary link created, recipient options inspected, revoked, and rejected on reopening. Broad existing family view had 284 cards and no visible Roster link. Scope findings above; not a full authorization audit. |
| F32 — Quick Tour | All four coach steps exercised on a phone. Clear and short, but omits roster-first onboarding and MDB copy. Family help template reviewed. |
| F33–F36 — Club management, owner console, diagnostics, audit | Pages and controls inspected. No approval, role, club, or diagnostic mutation performed. Transfer/admin tables are more technical than the coach workspace. |
| F37–F38 — Errors, protected forms/uploads | Public/tenant 404s, client file rejection, revoked-link 403, real CSP and browser errors observed. No adversarial security testing or forced server failures. |
| F40 — Durable import work | Upload queue/review surfaces and feature/source contract inspected. Worker restart, cancellation/re-upload, and job completion were not exercised. |
| F41 — Athlete transfer | Owner transfer form/history and review contract inspected. No transfer preview submission or confirmation; numeric identity selection is awkward. |

## Recommended work order

1. Restore phone access to Group Times and correct the sharing-scope behaviors/promises.
2. Reconcile entry counts and preserve meet context when opening results.
3. Standardize overlay keyboard behavior and expose password recovery.
4. Complete the meet-program UI and roster import guidance; align the tour and empty states.
5. Improve secondary mobile tables, relay explanations, dates, and filenames; then optimize measured loading costs.

Retain the app's strengths: fast local search, explicit result history, mobile individual-result cards, contextual standards, entry-change warnings, and useful spreadsheet exports. These already support real coaching work.
