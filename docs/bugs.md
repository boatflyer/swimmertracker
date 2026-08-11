## Bugs 4/24
Here's a list of bugs I want you to fix:
- [x] ~~Somehow rise and fmc's db are not independent, their swimmers overlap. can you clear the swimresults.sqlite swimmer times and info db~~
  - Fixed by isolating FMC/RISE into club-prefixed tenant tables and verifying RISE pulls RISE data. Existing FMC/RISE data was preserved rather than cleared.
- [x] ~~the scope of the parent share links is incorrect, and the share link ui gets cut off in swimmer results page~~
  - Fixed results share links to carry active roster filters (`gender`, `age_group`) and moved the share modal to a fixed overlay so it does not get clipped.
- [x] ~~rise's share links show up in fmc~~
  - Fixed by tenant-scoping share links and parent sessions with `tenant_slug`.
- [x] ~~make sure fmc and rise are actually two independent clubs that share db, but they should not interfere~~
  - Added session tenant checks and verified `club_fmc__*` and `club_rise__*` tables use matching schema but separate rows.
- [x] ~~If i log out add a button to that login screen so I can go back to the club selection~~
- [x] ~~in the top right corner just list the clubs name, like FMC or RISE~~
- [x] ~~remove 'ready results only'~~
- [x] ~~add [x] for the view in swimmer to close that swimmer's view~~
- [x] ~~remove the number of uses thing~~
  - Removed use count/max uses from UI, service logic, repository code, and schema migration. Kept `last_used_at`.
- [x] ~~custom scope in share button for results to add a checkbox field to only share the current swimmer view, but make sure if no swimmer is currently selected that checkbox greys out and if seen by the server default to tossing it out~~
  - Reworked per the later plan: no checkbox/current-swimmer sharing. Results links now automatically include only active roster filters (`gender`, `age_group`).
- [x] ~~configure the upload to allow multiselect in the file manager ui~~
  - Confirmed the HY3 file input already has `multiple`; no behavioral change needed.

## Bugs found and fixed while working
- [x] RISE login looked like it failed because the post-login page still showed FMC branding in the title/nav. Fixed templates to use the current club name/short name.
- [x] A stale FMC session could make `/club/rise/login` render as already authenticated. Fixed context/session checks so auth UI only trusts sessions matching the current tenant.
- [x] Old bare page endpoints like `/login`, `/results`, `/relays`, `/spreadsheet`, `/share-links`, and `/test/` could default into FMC. Deprecated those page endpoints and redirect them to club selection.
- [x] ~~Bare `/api/...` calls depended on the last club stored in the session.~~ This allowed an admin with two club tabs open to make an older tab read or mutate the other club. All frontend requests now use the tab's explicit `/club/<slug>` prefix through `SwimLib.clubUrl()`, and bare tenant APIs fail closed with a 404 (`templates/base.html`, `static/lib.js`, page scripts, `auth/web.py`).
- [x] Share-link activation redirected parents to bare `/` or `/spreadsheet`, which could drop tenant context. Fixed redirects to preserve `/club/<slug>/...`.
- [x] Added regression coverage for RISE login, FMC/RISE route symmetry, FMC/RISE schema symmetry, tenant-scoped bare API behavior, and deprecated bare page routes.

## plans 4/24
- [ ] test signup and doesn't go to spam
- [x] admin roles and coach hierarchy (implemented role-based model with owner/admin/coach and club manage controls)
  - [ ] properties for each user
    - [ ] name
    - [x] email
    - [x] email is verified
    - [x] club
    - [x] position in club (role)
- [ ] data analysis for each swimmer
  - [ ] So there is a historical graph for the event you click on.
  - [ ] can hover over points to view meet and time.
  - [ ] also has table list showing diff between events
  - [ ] search the web for swimmer time prediction algos, and then create a js to help estimate a goal time for next meet
  - [ ] essentially when clicking on a time the current swimmer time view is replaced by the data analysis view, and then there's a back button to go back.
  - [ ] you don't have to click on a specific event to look at the ui, there should be buttons on the swimmer's profile to open analysis page, and filters inside that page to select event

## bugs 4/25
 - [x] ~~the right pane for each time is broken~~
   - [x] ~~**Inspector "Regionals: —" / "Age Groups: —" never resolves to a time-gap.** `static/sheet.js` `cutText()` looks up `top_cut_rows` rows by `item.label === "Regionals"`, but `spreadsheet/builder.py:build_top_cut_rows` emits age-suffixed labels like `"Regionals 11"`.~~
     - Fixed by passing `athlete` to `cutText()` and looking up `${baseLabel} ${illinoisAgeLabel(swimmer_age)}`. Added an `illinoisAgeLabel` helper in `static/sheet.js` that mirrors the Python rule. Inspector now shows `"Regionals: 1.45s away"` for non-qualifiers.
   - [x] ~~**15+ qualifying cells get no cut row at all.**~~ Root cause was upstream: `parse_e2_line` was reading `swimmer_age` from random bytes at offset [27:30] of the E2 line (place/seed numbers, not age). 15-year-old swimmers were getting `swimmer_age=8`, which fell into Illinois `"9&U"` cuts and produced bogus `regional_qualified=True` flags.
     - Fixed `_parse_hy3_stream_full` in `intake/hy3tosqlite.py` to track `last_swimmer` across D1 rows and pass `last_swimmer.age` to `parse_e2_line` instead of reading garbage from the E2 line. Now `regional_qualified` only fires when the swimmer's actual age has cuts in the data, and `top_cut_rows` is consistent with the cell flags.
     - Note: existing rows in `results/swimresults.sqlite` still hold the bad `swimmer_age` values until the HY3 file is re-imported.

   Regression coverage: `tests/test_real_hy3_pipeline.py` — 11 tests that import the real `2025 SC Illinois Senior Championships` file end-to-end and validate the inspector's data dependencies (lookup keys, cut-row labels, qualifier consistency, 4-leg relays, swimmer detail standards, populated cells).

### What works (verified by `tests/test_real_hy3_pipeline.py`)
 The new test suite imports `2025 SC Illinois Senior Championships` end-to-end through `/club/fmc/api/hy3/import` and validates real outputs:
  - 71 FMC swimmers + 313 result rows imported.
  - Spreadsheet cells all carry `time_text` AND `time_seconds > 0` (inspector won't bail out of `parseCellSeconds`).
  - The inspector lookup key `[athlete.age_group, "Female", column_event, "SCY"]` resolves to a real entry in `/api/national-standards` for every column in the 15-16 F sheet — so `classifyCell` *does* find a label like "AAA Standard" for qualifying swims. The "no standard achieved" complaint is specifically the cut-gap issue above, not the standard label.
  - Swimmer detail rows carry server-side `standard_label` / `standard_class`.
  - Relays endpoint returns a complete 4-leg `optimal` lineup for at least one age/gender/relay combo.
  - All swimmers visible in `/club/fmc/api/swimmers`.
  - Spreadsheet columns include all common SCY events (50/100 FR, 100 BK/BR/FL).

## Bugs 4/30
- [x] ~~Quick Share creates `Invalid request token.`~~
  - Browser audit showed the share modal opens, but creating a link fails because `window.SwimContext.csrfToken` is never set.
  - Root cause: CSP blocks the inline script in `templates/base.html`, and the app logs CSP errors on every page.
  - Fixed by moving `SwimContext` values into CSP-safe meta tags, initializing them from `static/lib.js`, and replacing inline `onclick` handlers with shared data-attribute handlers.
- [x] ~~Package metadata misses current app packages.~~
  - `uv run serve-fmc-web ...` fails with `ModuleNotFoundError: No module named 'analysis'` unless `PYTHONPATH=.` is set.
  - Fixed by including `analysis*` and `groups*` in package discovery, adding `relays/__init__.py`, and setting pytest's local `pythonpath` so normal test collection can import shared test helpers; verified `uv run serve-fmc-web --help` imports successfully.
- [x] ~~Per-swimmer analysis chart collapses same-day swims.~~
  - Two swims on the same meet date produce an almost blank chart because the date-based x-axis has no range.
  - Fixed by falling back to swim order when all chart dates are identical, while keeping the shared meet date as the x-axis label.
- [x] ~~Spreadsheet and relay default selections can open empty/partial views even when real data exists.~~
  - The first options can land on `10 & under` standards with no athlete rows, or a relay with only open lanes.
  - Fixed by filtering spreadsheet age-group options to groups with results, auto-opening the first populated spreadsheet view, and having Relay Manager pick the first complete lineup before falling back to partial lineups.
- [ ] Static/frontend optimization follow-up.
  - Consider Vite for local bundled assets, Alpine CSP cleanup, selective htmx for server-rendered fragments, and caching for standards/spreadsheet payloads.

## Bugs 5/3
- [x] **Hover tooltip overflows the pane on the right edge.** `static/analysis.js:onChartMove` anchors the floating `.analysis-hover-tip` at the marker's screen X via `left: <screenX>px` + `transform: translate(-50%, …)`. When the hovered point sits near the right edge of the chart (e.g. the most recent swim, which is always at `pad.left + innerW`), the tooltip's right half extends past the chart-wrap and even past the analysis pane itself. Need to clamp the tooltip's horizontal position so it stays inside the chart-wrap.
- [x] **Chart point markers don't match the new design.** New CSS targets `.analysis-chart .point` (filled accent) and `.analysis-chart .point-pb` (filled gold) for small dots, but the SVG strings in `static/analysis.js:pointsSvg` still emit `<rect class="analysis-point">` / `<circle class="analysis-point">` with shape variants for Prelims/Finals/Swim-off and a paper-fill / ink-stroke styling left over from the old design. Result: outlined squares + a single accent-filled circle for PB instead of the new uniform colored dots.
- [x] **Hover tooltip always shows the PB pill.** `hoverTooltipLines()` in `static/analysis.js` reads `s.is_pb` (the server's cumulative flag — true on every milestone PB) instead of the absolute-PB check `isPbSwim(s)` that the swim-history table uses. The pill should only appear on the actual fastest swim.
- [x] ~~update the verify email ui to match the current ui~~
  - The `/verify-email/<token>` endpoint returned a bare `Response` with plain text on failure and a redirect on success — no styled UI on either path.
  - Added `templates/verify_email.html` (extends `base.html`, uses `auth-shell` + `auth-panel` to match login/signup), and updated `auth/web.py:verify_email` to render it on both success ("You're all set" → Sign In button) and failure ("Link invalid or expired" → Sign Up Again / Back to Sign In). Updated `tests/test_webapp.py` to expect the rendered template (200) instead of a redirect (302).
- [x] ~~the dropdowns shouldnt autofill in relays and spreadsheet~~
  - Both pages auto-picked the first valid season/gender/age-group combination on load (added in 4/30 to avoid empty initial views), so users would land on a pre-filled view instead of being prompted to pick.
  - Removed `autoSelectInitialSheet()` and `autoSelectInitialRelay()` from `static/sheet.js` and `static/relays.js` (and the now-unused helper `isCompleteLineup`). Cleared the hard-coded `courseFilter: "Y"` default in spreadsheet so all four dropdowns start empty, and added a `<option value="">Select course</option>` placeholder in `templates/spreadsheet.html` to match the other selects. Now both pages open with all dropdowns at their "Select …" placeholder until the user picks.
- [x] ~~no close button for share link after it is generated~~
  - Once `createdLinkUrl` was populated, the Quick Share modal showed the link callout but the only way to dismiss it was the small "Close" button up in the panel head.
  - In `templates/_context_share.html`, hid the "Create Link" button while the success callout is visible and added a primary "Done" button next to "Copy Link" inside the success block. After creating, "Copy Link" + "Done" sit together as the obvious next step.
- [x] ~~share link should default to never~~
  - `static/share.js` defaulted `expiresOption` to `"7d"` and the modal's `<select>` listed 24h/7d/30d/Never in that order, so "7 days" was preselected.
  - Changed `expiresOption` default to `"never"` and reordered the modal options so "Never" is first. Same backend mapping (`"never"` → 100 years).
- [x] ~~help page is non scrollable~~
  - `.app-main` is `overflow: hidden` so each page must define its own scroll container; `.help-page` was just a `width: min(...); margin: 0 auto`, so anything below the fold was clipped.
  - Made `.help-page` a flex-grow scroll container (`flex: 1; min-height: 0; overflow-y: auto;`) with horizontal `--shell-pad-x` padding, and centered its children with `width: min(100%, 62rem); margin-left/right: auto`.
- [x] ~~spreadsheet doesn't display prelim finals -- for that, keep the best time from the meet but in the event history do put both of these results~~
  - Spreadsheet cells already collapse to the meet's best time, but the inspector's "History" only had one row per meet — prelim/finals were invisible.
  - Added `r.round_name` to `spreadsheet/repository.py` SELECT and `round_name` to the cell payload (`standards/service.py`). Updated `spreadsheet/builder.py` to accumulate every round into a `rounds` list on the meet cell while still picking the fastest as the headline. The spreadsheet inspector now shows a sub-list of round name + time under each meet when there are multiple rounds (`templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`). Updated `tests/test_api_contracts.py` to expect the new keys.
- [x] ~~this share link error is popping up again — "Save the URL at creation — it can't be retrieved later."~~
  - `auth/web.py:create_share_link_submission` was passing `token_plaintext=None` to the DB, so the Manage Links page could never retrieve the URL after the first render — it always fell back to the warning text. The schema already has a `token_plaintext` column.
  - Now persists the plaintext token at creation. The Manage Links page renders the live URL for every link with a plaintext token. Retained a softer "URL not stored" message for legacy rows that pre-date this change. Updated `tests/test_webapp.py::test_share_link_url_only_displays_at_creation_time` (renamed to `test_share_link_url_is_retrievable_after_creation`) to verify the new behavior.
- [x] ~~headers of share links and upload are stuck on the edge of the screen, make it have margins same as spreadsheet~~
  - `share_links.html` and `hy3_upload.html` rendered their content directly under `{% block content %}` with no horizontal padding wrapper, so the hero was flush to the viewport edge — unlike spreadsheet/relays/results which wrap in a root with `padding: 0 var(--shell-pad-x)`.
  - Added a generic `.content-page` class in `static/app.css` (flex-grow scroll container with `--shell-pad-x` padding) and wrapped both templates' content in `<div class="content-page">…</div>`. Now both pages match the spreadsheet's inset.

## Bugs 7/31
- [x] ~~Production service enters a restart loop after deploying the export feature.~~
  - The code deploy introduced `openpyxl`, but rsync intentionally excludes `.venv` and the remote environment was not synchronized afterward. `swimresults-web.service` failed at import time with `ModuleNotFoundError: No module named 'openpyxl'` until systemd hit its start limit. Synchronized the deployment host environment from `uv.lock`, cleared the failed state, restarted successfully, and added `--deploy` to `scripts/rsync_deploy-host.sh` so future deploys sync dependencies and verify `/health` before reporting success (`scripts/rsync_deploy-host.sh`, `docs/README.md`).
  - The verification pass also found stale ARM wheel metadata for `greenlet` and `markupsafe` in deployment host's uv cache despite the x86-64 host. Cleared only those cached packages and resynchronized; `uv sync --check` now reports no changes.
- [x] ~~Mobile navigation icon renders as one horizontal line.~~
  - The three burger spans were flex items in the default row direction, so they sat side-by-side and visually merged. Added a column direction to `.topnav-burger` in `static/app.css`.
- [x] ~~A share-link label containing an apostrophe breaks Alpine filtering on Manage Links.~~
  - User text was interpolated inside a quoted `x-show` expression, so labels such as `Coach's Link` produced invalid JavaScript. Moved the filter values to escaped `data-*` attributes and read them through `$el.dataset` in `templates/share_links.html`; added integration coverage in `tests/test_webapp.py`.
- [x] ~~HY3 Sandbox has a blank import count and clipped, edge-to-edge source paths.~~
  - The template requested `counts.import_count` even though the service returns `source_count`, and the page lacked the shared scroll/padding container. Corrected the count, wrapped the page in `.content-page`, rendered filename-only paths, and added swimmer/ID search plus source-file and swimmer selection filters (`hy3/web.py`, `templates/test.html`, `static/app.css`, `tests/test_webapp.py`).
- [x] ~~Results export loses the reference sheet's qualifier rows and swimmer-boundary formatting.~~
  - The XLSX renderer only emitted Regionals/Age Groups when cut data existed and applied generic thin borders to every row. It now always retains both reference rows, styles Regionals italic and Age Groups bold with highlighted cut values, bolds the standards/event headers, preserves qualifier emphasis on result cells, adds the fixed-column divider, and gives every swimmer's Previous Best row double top/bottom rules (`exports/service.py`, `tests/test_webapp.py`).
- [x] ~~The HY3 JSON import endpoint can read arbitrary server files and write an arbitrary CSV path.~~
  - Root cause: `/api/hy3/import` trusted client-provided `Path` values, accepted `csv_path`, and omitted CSRF validation. It now accepts only `.hy3` filenames confined to the app-owned upload directory (including symlink resolution), rejects server-side CSV paths, and uses the shared form/header/JSON CSRF validator (`hy3/web.py`, `shared/web_security.py`, `app/factory.py`).
- [x] ~~Removed or demoted accounts keep their old session privileges for up to seven days.~~
  - Coach/admin identity and permissions were copied into the signed session only at login. Protected requests now refresh the account from SQLite; deletion ends the session, demotion removes admin access immediately, and inactive verified accounts are forced to read-only coach scope (`auth/session_security.py`, `auth/web.py`).
- [x] ~~All users share one login rate-limit bucket behind Caddy.~~
  - Flask-Limiter used the socket peer (`127.0.0.1`) while audit logging had separate proxy logic. Both now use one trusted-proxy-aware client-IP helper, with forwarded headers ignored unless `SWIMRESULTS_TRUST_PROXY_HEADERS=1`; the production installer exposes the safe opt-in as `--trust-proxy-headers` (`shared/web_security.py`, `auditlog/service.py`, `app/factory.py`, `scripts/install_systemd_service.sh`).
- [x] ~~Public health checks disclose database sizes, schema versions, and swimmer/member counts.~~
  - `/health` now opens the results/HY3 files with SQLite `mode=ro` and `PRAGMA query_only=ON`, returning only `{"status":"ok"}`. A separate HY3 database is initialized during app startup instead of by the public probe; detailed information remains in owner-only Diagnostics (`infra/health.py`, `infra/database.py`, `infra/bootstrap.py`, `app/factory.py`).
- [x] ~~The Manage group editor can render as an unbounded column and save an empty membership before loading finishes.~~
  - Added explicit responsive grid areas, bounded scrolling, loading/success state, stale-request protection, disabled save controls until a successful load, and useful empty-filter feedback. The editor is now an ARIA modal with a backdrop, body scroll lock, Escape handling, keyboard focus trap, initial focus, and trigger-focus restoration (`templates/club_manage.html`, `static/groups.js`, `static/app.css`).
- [x] ~~Tablet navigation clips links, omits Admin from the drawer, and leaves the closed drawer focusable.~~
  - The accessible drawer now takes over through 1040px, includes Admin, uses `x-show`/`inert` and ARIA state, traps focus, restores focus on close, and supports a skip link/main landmark (`templates/base.html`, `static/nav.js`, `static/app.css`).
- [x] ~~Uploads have no request-size ceiling and oversized requests fall into a generic error.~~
  - Added a configurable 25 MB default limit (`SWIMRESULTS_MAX_UPLOAD_MB`) and a friendly 413 page/JSON response. Production Waitress now enforces that same body cap before Flask dispatch and limits request headers to 64 KB (`infra/bootstrap.py`, `app/factory.py`, `templates/413.html`).
- [x] ~~Anonymous `/robots.txt` redirects through login.~~
  - Added the endpoint to the explicit public policy and regression coverage (`auth/web.py`, `tests/test_webapp.py`).
- [x] ~~Club admins can enter the global admin console and operate outside their club.~~
  - Global admin sessions did not enforce the owner role consistently. `/admin/login`, protected-session refresh, Diagnostics, and club configuration now require an active owner identity; club admins retain only tenant-scoped `/club/<slug>/manage` capabilities (`auth/web.py`, `auth/session_security.py`).
- [x] ~~Request and audit logs persist bearer tokens and concrete identifiers embedded in URL paths.~~
  - Both loggers stored `request.path`, which exposed matched share/verification tokens. A shared safe-path helper now records the Flask route template for matched requests while retaining the literal path only for unmatched routes (`shared/web_security.py`, `auditlog/service.py`, `app/factory.py`).
- [x] ~~HY3 uploads and separate HY3 database tables can bleed across club boundaries.~~
  - Uploads shared one directory and separate-DB connections were not consistently installed under the current tenant namespace. Files now live beneath each club's stable database namespace, HY3 tables stay tenant-prefixed in either database mode, and new/separate namespaces are initialized without copying another club's legacy rows (`hy3/web.py`, `infra/request_db.py`, `adminpanel/web.py`, `infra/database.py`, `app/factory.py`).
- [x] ~~Roster imports accept unbounded rows and unsafe XLSX ZIP expansion.~~
  - CSV/XLSX parsing now caps data at 10,000 rows; XLSX validation caps archives at 1,000 entries and 32 MB expanded data, rejects encrypted workbooks, and rejects suspicious compression ratios (`intake/roster_file.py`).
- [x] ~~HY3 uploads allow unbounded batches, disk growth, repeated requests, and inherited public file modes.~~
  - Upload/API batches now default to 20 files, with 30/hour upload and 60/hour re-import limits per client. Each club is capped at 2,000 retained files and 512 MB; writes are serialized, partial file-save batches are removed, directories are forced to `0700`, and source files to `0600` (`hy3/service.py`, `hy3/web.py`, `infra/bootstrap.py`, `app/factory.py`).
- [x] ~~Signup and login paths accept oversized credential input and signup can be spammed without a dedicated limit.~~
  - Signup POSTs now default to 5/hour per client. Login, signup, and owner login validate email syntax/length (254 maximum) and password length (128 maximum) before database lookups or password hashing; signup still requires at least 8 characters (`auth/service.py`, `auth/web.py`, `app/factory.py`).
- [x] ~~The production service inherits permissive process/file modes and leaves existing secrets/uploads unchanged.~~
  - The installer now writes `UMask=0077`, stores the unit as `0600`, and repairs known environment/login files, result databases, and the default HY3 upload tree to owner-only modes before restart (`scripts/install_systemd_service.sh`).
- [x] ~~Long-running exports and imports give no progress state and can be submitted twice.~~
  - A shared pending-form handler marks forms busy, disables submit buttons, swaps in task-specific labels, blocks duplicates, and safely restores controls after a timeout. Export, roster import, and HY3 upload forms opt into it (`static/lib.js`, `templates/club_manage.html`, `templates/hy3_upload.html`).
- [x] ~~A fresh non-default club can inherit swimmers, results, share links, or HY3 rows from legacy bare tables.~~
  - Namespace installation previously treated every newly created tenant table as eligible for legacy bootstrap. Only the configured default tenant may now inherit legacy rows; request connections and owner-created clubs explicitly disable bootstrap for every other tenant (`infra/club_namespace.py`, `infra/request_db.py`, `adminpanel/web.py`, `tests/test_webapp.py`).
- [x] ~~Visiting another club's GET route logs a coach out of the original club.~~
  - Tenant mismatch was handled by clearing the signed session, so opening a second club or landing on its login page destroyed otherwise valid credentials. Wrong-club GETs now render unauthenticated/forbidden for that tenant while preserving the coach session for its original club (`auth/web.py`, `tests/test_webapp.py`).
- [x] ~~Email verification tokens can be consumed through the wrong club and random-token scans immediately acquire a write transaction.~~
  - Verification lookup now joins the account and requires the URL's `club_slug`, rejects missing/expired/consumed tokens with a read-only preflight before `BEGIN IMMEDIATE`, rechecks inside the transaction, and limits verification GETs to 30/hour per client IP (`auth/repository.py`, `auth/web.py`, `app/factory.py`, `tests/test_webapp.py`).
- [x] ~~Denying or removing a signup-created coach fails with a foreign-key error.~~
  - Signup accounts retain email-verification rows, but account deletion previously removed only the parent row. Coach deletion now removes verification tokens in the same immediate transaction before deleting the account, with route-level integration coverage for both deny and remove (`auth/repository.py`, `tests/test_webapp.py`).
- [x] ~~The deployment host deploy script can copy local HY3 uploads into production.~~
  - Rsync excluded SQLite databases but not the app-owned upload tree. Deploys now exclude `results/hy3_uploads/` as runtime data, with a regression check alongside the Waitress server configuration tests (`scripts/rsync_deploy-host.sh`, `tests/test_server_config.py`).
- [x] ~~Production audit actions still record `127.0.0.1` behind Caddy.~~
  - Live packet capture confirmed Caddy forwarded the public address, but Waitress 3 cleared the proxy headers before Flask because its trusted-proxy settings were unset. Production now trusts exactly one loopback Caddy hop, keeps untrusted proxy headers cleared, rejects proxy trust on a public bind, and validates the rightmost forwarded address instead of accepting a spoofable first value (`app/factory.py`, `auditlog/service.py`, `shared/web_security.py`, `tests/test_server_config.py`, `tests/test_web_security.py`).
- [x] ~~Coach verification emails look unrelated to the website and there is no self-service password reset.~~
  - Added a shared responsive transactional-email design with inline website colors, HTML/plain-text verification and reset messages, and a club-bound one-hour single-use password-reset flow. Reset requests do not reveal whether an account exists, newer requests invalidate older tokens, and reset paths are redacted in logs (`notifications/email.py`, `auth/repository.py`, `auth/web.py`, `app/factory.py`, `shared/web_security.py`, `templates/forgot_password.html`, `templates/reset_password.html`, `migrations/results/013_add_coach_password_resets.sql`, `tests/test_webapp.py`).
- [x] ~~Unverified signups appear as access requests and can be approved before confirming their email.~~
  - Both admin account lists now exclude inactive unverified rows, pending counts include only verified requests, and the approve endpoint independently rejects an unverified account (`auth/web.py`, `tests/test_webapp.py`).
- [x] ~~Spreadsheet filter dropdowns do not match the site and collapse poorly between desktop and mobile.~~
  - Added complete native-select styling, visible hover/focus/disabled/placeholder states, a consistent arrow, and four/two/one-column responsive layouts (`templates/spreadsheet.html`, `static/sheet.css`).
- [x] ~~Owners cannot remove an obsolete club.~~
  - Added owner-only, CSRF-protected club deletion with exact-name confirmation and primary-club protection. Coach accounts and their verification/reset tokens are removed; tenant meet/HY3 tables and uploads are retained for recovery (`clubs/repository.py`, `adminpanel/web.py`, `auth/web.py`, `templates/admin_club_form.html`, `tests/test_webapp.py`).
- [x] ~~Help and operations documentation use outdated behavior and developer terms instead of coach-facing language.~~
  - Replaced the in-app documentation wall with a short role-aware Quick Tour, replaced user-facing “slug” language with “club web address,” and refreshed the coach, security, schema, hosting, email, handoff, framework, and multi-club documentation (`templates/help.html`, `static/walkthrough.js`, `docs/*.md`).
- [x] ~~School/IHSA HY3 files without USA Swimming IDs cannot be imported safely into existing swimmer profiles.~~
  - The old importer either skipped missing-ID swimmers or relied on implicit name behavior. Import is now staged: external names are suggestions only, coaches explicitly match/create/ignore, decisions are remembered per club, roster imports create provisional profiles, and later USA IDs can attach to them (`imports/`, `hy3/web.py`, `intake/hy3tosqlite.py`, `swimmers/roster_import.py`, `migrations/results/014_add_import_identity_and_planned_meets.sql`).
- [x] ~~Coaches cannot plan meets, group attendance, and the later results import in one workflow.~~
  - Added tenant-scoped planned meets, searchable direct swimmer selection, attendance decisions, a separate coach permission, and links from imported HY3 results back to the plan (`meets/`, `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `auth/`, `hy3/web.py`).
- [x] ~~Results and Spreadsheet feel like unrelated destinations even though coaches use them as two views of team results.~~
  - Added one Team Results navigation destination with stable Swimmers and Group Sheet routes, visible view tabs, remembered subview, and swimmer/group context links while preserving legacy and parent URLs (`templates/base.html`, `templates/index.html`, `templates/spreadsheet.html`, `static/team_results.js`, `swimmers/web.py`, `spreadsheet/web.py`).
- [x] ~~A deploy can start without newly added Python domain packages in the editable install.~~
  - Editable package discovery is generated at install time, so a normal dependency sync may retain an older package map after adding `imports/` or `meets/`. Deploy now explicitly reinstalls `swimresults` before restarting and checking health (`scripts/rsync_deploy-host.sh`, `tests/test_server_config.py`, `docs/README.md`, `docs/hosting.md`).
- [x] ~~Global Admin and coach navigation expose links that can lead to 404 pages.~~
  - Global owner pages inherited club-only navigation even though they have no `/club/<slug>` prefix. Club tools now appear only in club context, rendered coach links have route-resolution coverage, and Relay Builder plus Help live in a cleaner More menu on desktop (`templates/base.html`, `static/app.css`, `tests/test_webapp.py`).
- [x] ~~Global Admin navigation becomes an isolated single link after removing invalid club routes.~~
  - Added direct Admin and Diagnostics destinations plus an Open Club menu generated from the tenant registry, so owners can enter either club without constructing a URL (`auth/web.py`, `templates/base.html`, `tests/test_webapp.py`).
- [x] ~~Team Results wastes vertical space on repeated page titles and view controls.~~
  - Swimmer content now begins directly beneath the primary navigation with the view switch inside the roster column. Group Sheet removed its title/description hero and keeps only the Swimmers/Group Sheet switch and sharing action (`templates/index.html`, `templates/spreadsheet.html`, `static/app.css`, `static/sheet.css`).
- [x] ~~Meet planning and HY3 review reload the whole page after every generated step.~~
  - Added progressive server-rendered region replacement for meet creation/editing/attendance and HY3 preview/import. Forms retain normal routes, CSRF, redirects, validation, and non-JavaScript fallback while enhanced browsers update in place and preserve meet-page history (`static/dynamic_pages.js`, `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `templates/hy3_upload.html`).
- [x] ~~Switching between Swimmers and Group Sheet reloads the page and loses the coach's working context.~~
  - Team Results now fetches the other view once, keeps both Alpine roots mounted, switches them in place with a short reduced-motion-aware transition, and preserves live filters, selected swimmer, generated sheet, inspector, and scroll state. The shared two-position control now has identical dimensions in both views and an animated sliding indicator (`static/team_results.js`, `static/app.css`, `templates/index.html`, `templates/spreadsheet.html`).
- [x] ~~Spreadsheet and Relay Builder reopen with empty options instead of the coach's last selection.~~
  - Both components now save validated, club-scoped selections in local storage and restore them on the next visit; URL parameters still take priority for a shared or explicitly linked Group Sheet (`static/sheet.js`, `static/relays.js`).
- [x] ~~Most coach and Admin navigation still reloads the entire document.~~
  - The earlier progressive enhancement covered only Meet and Import regions, leaving Admin, Manage, Links, authentication, and normal navigation as full reloads. A shared app-shell navigator now handles same-origin links and server-backed forms, refreshes CSRF/club context, reinitializes Alpine safely, preserves same-page scroll, supports browser history, and downloads export responses without replacing the screen. Team Results keeps its stronger mounted-view cache, while logout and external links retain normal navigation (`templates/base.html`, `static/dynamic_pages.js`, `static/team_results.js`, `static/app.css`, `docs/framework.md`, `docs/coach-guide.md`, `docs/handoff.md`).
- [x] ~~External HY3 review is difficult to scan, refresh can show Method Not Allowed, and previous-file actions give no progress feedback.~~
  - Confirming an import rendered directly from a POST-only URL, every source swimmer retained file order, exact matches defaulted to “Leave out,” saved aliases could override later coach changes, external school team codes remained visible, and the sticky action bar could cover content. Import confirmation now uses a redirect-safe summary URL, GET refreshes leave the confirm endpoint safely, non-redirected POST validation keeps the current URL, confirmed/USA-ID/single-exact matches are preselected and sorted first, age is shown when available, saved decisions can be revised, external team controls are hidden, the action footer is stable, and reopening history shows an immediate loading state (`hy3/web.py`, `imports/service.py`, `imports/repository.py`, `templates/hy3_upload.html`, `static/imports.js`, `static/dynamic_pages.js`, `static/app.css`, `tests/test_webapp.py`).
- [x] ~~Coaches cannot upload a ZIP of HY3 files safely.~~
  - Import accepted only individual HY3 files, while naïve ZIP extraction would allow resource exhaustion and path attacks. ZIP uploads now validate entry counts, extracted sizes, per-member size, compression ratios/methods, encryption, symlinks, nested archives, and total HY3 count before streaming only `.hy3` members into generated private filenames. Archive paths are never used as destinations, partial batches roll back, and the existing request/storage/rate limits still apply (`hy3/service.py`, `hy3/web.py`, `templates/hy3_upload.html`, `templates/help.html`, `tests/test_hy3_service.py`, `tests/test_webapp.py`, `docs/security.md`, `docs/coach-guide.md`).
- [x] ~~Dashboard and meet setup bury the coach's next action, and roster checkboxes render as full-width controls.~~
  - Removed decorative dashboard statistics, instructional carousel chrome, and the separate swimmer-group workflow; suggestions now rotate automatically, meet rosters use direct name/gender/age-group search with batch selection, and checkbox sizing is isolated from global form-input rules. The long Help document is now a short coach/parent Quick Tour, and the decorative serif face was removed (`dashboard/`, `meets/`, `templates/dashboard.html`, `templates/planned_meet_detail.html`, `templates/help.html`, `static/dashboard.js`, `static/meets.js`, `static/walkthrough.js`, `static/app.css`, `tests/test_webapp.py`).
- [x] ~~Links consume primary navigation space while the management page cannot create new family access.~~
  - Moved Family Access under More, added a complete create/copy/preview/revoke workspace with audience filters and a seven-day default, and made successful creation redirect to a refresh-safe result. Tenant-prefixed connections exposed an existing `last_insert_rowid()` bug that returned zero; creation now reopens the inserted row by its unique token hash before redirecting (`auth/repository.py`, `auth/web.py`, `templates/base.html`, `templates/share_links.html`, `static/share.js`, `static/app.css`, `tests/test_webapp.py`).

## Bugs 8/2

- [x] ~~The dashboard's “Continue where you left off” card does not follow work opened outside dashboard cards.~~
  - Resume state was only written by dashboard click handlers, so navigation, direct URLs, browser history, and deeper meet/result pages were never remembered. The shared navigator now records the last coach working page per club, validates stored URLs before rendering them, and preserves direct-page and no-refresh navigation (`templates/base.html`, `static/lib.js`, `static/dynamic_pages.js`, `static/dashboard.js`).
- [x] ~~HY3 club imports ask coaches to select the club's team codes again.~~
  - The review form duplicated tenant configuration and allowed the browser to submit a different team-code set. The selector is removed and club imports always use the server-side club configuration (`hy3/web.py`, `templates/hy3_upload.html`, `tests/test_webapp.py`).
- [x] ~~Relay Builder is short-course-only, can show stale lineups, and projects the lead-off leg with a flying start.~~
  - Added a remembered SCY/LCM course selection, course-scoped database queries, stale-request protection, stable swimmer IDs for duplicate names, correct flat-start handling on leg one, no misleading total for partial lineups, and unambiguous medley editing based on recorded stroke times (`relays/`, `static/relays.js`, `templates/relays.html`, `tests/test_relays_service.py`, `tests/test_api_contracts.py`).
- [x] ~~Long-course spreadsheet requests can silently fall back to short-course standards.~~
  - Course names such as `LCM` were not normalized at the API boundary and invalid values defaulted to `Y`. The server and saved-link loader now normalize course codes/names, and regression coverage checks distinct exact SCY and LCM standards (`spreadsheet/service.py`, `static/sheet.js`, `tests/test_webapp.py`).
- [x] ~~Empty and unavailable states use overly personal wording or leave a large blank results area.~~
  - Replaced account-directed and achievement-directed copy with neutral status language, softened incomplete-relay messages, and added a useful no-results state beneath the still-visible standards reference (`templates/dashboard.html`, `templates/spreadsheet.html`, `static/results.js`, `static/sheet.js`, `relays/service.py`).
- [x] ~~Requesting a password reset crashes instead of sending the reset email.~~
  - The token insert returned an undefined cursor variable. The repository now reopens the inserted token by its unique hash before committing and returning its ID (`auth/repository.py`, `tests/test_webapp.py`).

## Bugs 8/4

- [x] ~~Meet, roster, and spreadsheet controls break layout or become unreachable on smaller screens.~~
  - Inline create/edit panels, raw unstyled filters, clipped card dropdowns, and a separate scheduled-meet toolbar had incompatible scroll/layout ownership. Create and edit actions now use viewport-bounded dialogs, row actions use action dialogs, Create meet and Export use bounded menus, attendance rows scroll inside their own container, and the integrated Group Times toolbar has responsive browser coverage (`templates/planned_meets.html`, `templates/planned_meet_detail.html`, `templates/roster.html`, `templates/spreadsheet.html`, `static/app.css`, `static/sheet.css`, `static/lib.js`, `tests/test_browser_workflows.py`).
- [x] ~~Age filtering permits only one coaching age band at a time.~~
  - Roster, attendance, Individual Times, Group Times, and meet-entry filters stored one string. They now use OR-based checkbox chips; swimmer and spreadsheet APIs accept repeated `age_group` values; existing singular account/share scopes still override requested filters; and exports use the same selected age set (`shared/time_utils.py`, `swimmers/`, `spreadsheet/`, `exports/service.py`, `static/results.js`, `static/sheet.js`, `static/meets.js`, `static/roster.js`, `tests/test_webapp.py`).
- [x] ~~External HY3 imports ask coaches to review swimmers from other teams.~~
  - External files reused the club-file review table even when exact IDs, aliases, and compatible exact identities could be resolved deterministically. External imports now match existing club swimmers automatically, skip unmatched competitors without creating profiles, hide the other-team review table, and report recognized versus ignored counts (`imports/service.py`, `templates/hy3_upload.html`, `tests/test_webapp.py`).
- [x] ~~Future-meet entry editing bypasses the normal Group Times workspace and exports require separate format buttons.~~
  - A separate Alpine component and template branch replaced the Team Results shell. Entry state now lives in `spreadsheetApp`, opens from a visible top toolbar action, configures events in a modal, toggles and saves `X` cells in the existing workspace, and exports XLSX/CSV from one menu (`templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `exports/service.py`, `tests/test_browser_workflows.py`).
- [x] ~~Roster swimmer names do not open a swimmer profile.~~
  - Rows linked directly to results and had no in-roster identity view. Clicking a row now opens a deep-linkable profile dialog with identity status, USA Swimming ID, groups, and a clear Individual Times action; add/edit/import forms also use dialogs (`templates/roster.html`, `static/roster.js`, `static/app.css`, `tests/test_browser_workflows.py`).

## Bugs 8/5

- [x] ~~Meet planning requires a separate attendance roster even though participation is already represented by entries and imported results.~~
  - Removed attendance and swimmer-group tables, routes, services, filters, and dashboard calculations. Meet pages now emphasize their stored details and provide direct manual/HY3 entry paths; participation is derived from saved entries or linked results (`meets/`, `dashboard/`, `infra/club_namespace.py`, `migrations/results/016_remove_groups_and_attendance.sql`, `templates/planned_meet_detail.html`).
- [x] ~~Future-meet entries require a second grid, a separate event-program step, and disabled swimmers.~~
  - Planned meets now appear alongside every other season meet in Group Times. All catalog events are available by default, any matching roster swimmer can receive an X, click/Space/Enter toggles cells in place, and one Save and exit action finishes editing (`spreadsheet/`, `static/sheet.js`, `templates/spreadsheet.html`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`).
- [x] ~~Group Times mixes winter and summer senior standards and its export no longer resembles the working meet workbook.~~
  - SCY now exposes only Winter Regionals/Championships and LCM only Summer Regionals/Championships. The current-view XLSX export restores the standards block, black event header, double swimmer separators, qualifying emphasis, gray inactive meet rows, frozen panes, and X entry marks (`standards/`, `exports/service.py`, `tests/test_webapp.py`).
- [x] ~~Meet, roster, and management actions are hidden, undersized, or duplicated.~~
  - Meet cards place a three-dot edit action beside the meet name; important controls and close buttons have larger targets; roster profiles can delete a swimmer with confirmation; the obsolete Manage full-club export and internal Back buttons are gone; menus and dialogs close on outside click or Escape; native hover titles are hydrated from accessible labels (`templates/`, `static/app.css`, `static/lib.js`, `swimmers/`, `app/factory.py`).

## Bugs 8/7

- [x] ~~Group Times calls a current-season aggregate “Season Best” and can compare different courses or older seasons.~~
  - Replaced it with a course-scoped SQL Previous Best query that uses only the immediately preceding season, selects the minimum per swimmer/event in SQL, and never falls back farther. The payload, inspector, XLSX/CSV exports, tests, and guide now use `previous_best` exclusively (`spreadsheet/`, `exports/`, `templates/spreadsheet.html`, `static/sheet.js`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Meet-entry editing renders result-history interactions underneath the entry controls and can overwrite hidden swimmers.~~
  - Entry mode now fetches a dedicated permission-checked matrix with exactly the authoritative meet program, updates only the toggled cell, blocks blank-course drafts, hides result/standards/inspector controls, and merge-saves only swimmers visible under the effective gender/age scope (`meets/`, `spreadsheet/web.py`, `templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `tests/`).
- [x] ~~SCM/LCM course codes and senior cuts are inconsistent across Group Times.~~
  - Canonical Group Times state is now `Y`=SCY, `S`=SCM, and `L`=LCM; imported `M`/`S` results remain SCM aliases, legacy UI `M` state is translated to LCM, and SCM senior standards expose season-qualified winter and summer cuts (`shared/`, `spreadsheet/`, `standards/`, `analysis/service.py`, `static/lib.js`, `static/sheet.js`, `tests/`).
- [x] ~~The results inspector overlays the Group Times toolbar and fixed-pane collapse state can hide identifying columns.~~
  - Removed desktop navigation/fixed-pane collapse state and rebuilt the inspector as a desktop layout column that pushes the full workspace; mobile remains a bottom sheet with dismissal gestures restricted to its handle or top scroll position (`static/nav.js`, `templates/spreadsheet.html`, `static/sheet.js`, `static/sheet.css`, `tests/test_browser_workflows.py`).
- [x] ~~Spreadsheet qualification colors, round history, and export details drift from the approved LCM workbook.~~
  - Centralized the six exact tier fills for CSS/XLSX, retained full round history in the inspector while keeping headline/export cells to the meet's fastest time, restored black event headers/double Previous Best boundaries/gray inactive rows, deduplicated rendered cut rows, and wrote `Not attending` in inactive CSV cells (`shared/constants.py`, `standards/`, `intake/fmc.py`, `exports/`, `static/sheet.css`, `static/sheet.js`, `tests/`).
- [x] ~~Meet entries inherit Group Times filters and exports combine age/gender groups into the wrong worksheet order.~~
  - Entry editing now loads the full permitted roster, applies independent remembered gender/age filters in the browser, and saves all authorized entries without losing hidden rows. XLSX results exports now use one exact age-and-gender worksheet ordered Boys then Girls within each age, with only that worksheet's standards and cuts (`static/sheet.js`, `static/sheet.css`, `templates/spreadsheet.html`, `exports/`, `spreadsheet/web.py`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Group Times can show stale responses and leak session-scoped spreadsheet options through shared caches.~~
  - Required-filter changes now abort and invalidate pending result requests, options and standards load concurrently, course filtering and Previous Best selection run in SQL, planned meets have a season/course index in bare and tenant namespaces, export filenames use effective authorized filters, spreadsheet options use private caching, and grids above 500 rows render through a dependency-free visible-row window (`spreadsheet/`, `infra/club_namespace.py`, `migrations/results/017_add_planned_meet_season_course_index.sql`, `static/sheet.js`, `tests/`).
  - Local synthetic benchmark: 30 swimmers × 12 meets built in a 97.5 ms median; 100 × 20 built in 652.4 ms and reached a rendered desktop grid in another 84.7 ms.

## Bugs 8/8

- [x] ~~Age selectors used the latest imported age instead of championship eligibility.~~
  - Added the shared Illinois championship calendar with published 2024–2026 dates and future predictions, recalculated membership from identity DOB on each applicable championship's first day, preserved imported-age fallback for missing DOB or unknown historical seasons, and threaded championship group membership through Results, Group Times, Relay Builder, Analysis, exports, share previews, and scope enforcement without exposing DOB (`shared/championship_calendar.py`, `swimmers/`, `spreadsheet/`, `relays/`, `analysis/`, `exports/`, `app/factory.py`, `docs/coach-guide.md`, `tests/`).
- [x] ~~Multi-group standards changed when age filters were selected in a different order, and standards rows could have duplicate labels.~~
  - Standard comparisons now use the oldest applicable championship age when staggered meets place a swimmer in multiple selected groups, multi-band reference rows include their age band, and the on-screen swimmer label shows the applicable group (`shared/championship_calendar.py`, `swimmers/service.py`, `analysis/service.py`, `spreadsheet/`, `standards/service.py`, `static/sheet.js`, `docs/coach-guide.md`, `tests/`).
- [x] ~~Championship basis dates and imported-age notices cluttered swimmer labels and export data.~~
  - Results, Roster, and Group Times now show only the swimmer's applicable group, and export payloads no longer carry championship basis date/source fields (`static/results.js`, `static/roster.js`, `static/sheet.js`, `exports/`, `docs/coach-guide.md`, `tests/`).

## Bugs 8/9

- [x] ~~UN-0 swimmers are either matched without coach confirmation or filtered out before their HY3 results can be written.~~
  - HY3 review now normalizes team codes, excludes unrelated teams before club-file review, keeps unresolved `UN-0` swimmers actionable in club and external files, requires a first-seen match/create/ignore decision even with an exact suggestion, reapplies remembered choices, scopes per-team member numbers by team code, prevents duplicate-ID profile creation, and builds result mappings from the HY3 database so accepted unaffiliated results persist with separate-database deployments (`imports/service.py`, `hy3/web.py`, `intake/hy3tosqlite.py`, `templates/hy3_upload.html`, `tests/test_webapp.py`, `tests/test_hy3tosqlite.py`, `docs/coach-guide.md`).
- [x] ~~HY3 result courses retain legacy letters and new planned meets lose the course contained in their results.~~
  - E2 courses now persist canonically as `Y`=SCY, `S`=SCM, and `L`=LCM, including legacy `M` normalization. Parsed meet info carries a course only when all valid results agree, and HY3-created planned meets use it while empty or mixed files remain undecided; new manually saved SCM meets also use `S` (`intake/hy3tosqlite.py`, `hy3/web.py`, `meets/service.py`, `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `tests/test_hy3tosqlite.py`, `tests/test_webapp.py`, `docs/coach-guide.md`).
- [x] ~~The repository retains obsolete importers, compatibility entrypoints, bare tenant tables/routes, runtime schema repair, separate HY3 database wiring, and duplicated frontend strata.~~
  - Removed the compatibility modules and unused operator commands, moved active import code into its owning domains, standardized on one writable SQLite database, made migration 018 an explicit offline operation, rejected bare tenant URLs, simplified route composition, consolidated unused CSS/markup, replaced compatibility test fixtures with tenant-aware SQLite helpers, and hardened staged deployment host deployment with backup/rollback and row-count verification (`app/`, `hy3/`, `swimmers/`, `standards/`, `infra/`, `migrations/results/018_remove_legacy_runtime_tables.sql`, `static/`, `tests/`, `scripts/`, `docs/`).
- [x] ~~Group Times and spreadsheet exports sort swimmers by first name instead of last name.~~
  - Added one suffix-aware person-name ordering rule and applied it to the Group Times payload, current-view CSV/XLSX, full workbook exports, and meet-entry CSV/XLSX so every spreadsheet surface sorts by last name and then given name (`shared/name_utils.py`, `spreadsheet/builder.py`, `exports/service.py`, `tests/test_spreadsheet_service.py`).
- [x] ~~The dashboard does not distinguish the next coaching season from the meet/result season, and removing a swimmer risks losing history.~~
  - Added August-based current-season data to Home, kept HY3/planned-meet attribution on the September boundary, added seasonal rosters with first-use legacy fallback, and replaced permanent deletion with owner-controlled archival/restoration that preserves identity, entries, aliases, results, and meet history. Season setup enforces the five-field roster identity contract and hides archived swimmers from every normal surface (`shared/season.py`, `shared/roster_scope.py`, `seasonal_roster/`, `dashboard/`, `swimmers/`, `meets/`, `spreadsheet/`, `relays/`, `analysis/`, `exports/`, `auth/`, `infra/`, `migrations/results/019_team_rosters.sql`, `templates/`, `static/`, `docs/coach-guide.md`, `tests/`).
- [x] ~~The installed web-server command crashes after adding the seasonal roster domain.~~
  - The explicit setuptools package allow-list omitted `seasonal_roster`, while pytest's source-tree path masked the packaging error. Added the domain to the distribution and a regression test that verifies every top-level Python package is included (`pyproject.toml`, `tests/test_server_config.py`).
- [x] ~~Home and season setup are visually fragmented, and roster editing is embedded directly in the page.~~
  - The new workflow reused the layout-only `panel` class, leaving settings and dashboard sections without their own visible containers, while roster controls were split across separate forms and in-page review lists. Renamed the landing view to Home, boxed the setup/settings areas, enlarged selects, added explicit option indicators, moved roster review into native dialogs, and kept Alpine behavior in the external season component for CSP-safe interaction (`templates/base.html`, `templates/dashboard.html`, `templates/current_season_setup.html`, `templates/season_roster_additions.html`, `static/season.js`, `static/app.css`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `docs/coach-guide.md`).
- [x] ~~Season roster previews are cramped and cannot correct a full roster after setup.~~
  - Expanded the preview dialog, added in-roster search, gender, and identity filters, and added an authoritative Edit season correction upload. Correction files can restore exact archived identities while normal manual additions retain the owner-restoration safeguard (`seasonal_roster/service.py`, `seasonal_roster/web.py`, `templates/current_season_setup.html`, `templates/season_roster_review.html`, `static/season.js`, `static/app.css`, `tests/test_seasonal_roster.py`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `docs/coach-guide.md`).
- [x] ~~The roster page presents swimmers as loose cards without table navigation or safe bulk removal.~~
  - Rebuilt Roster as a two-column workspace with season/course context, gender and multi-age filters, a scrollable paginated swimmer table, configurable page size, retained row actions, and confirmation-gated atomic bulk archival with tenant-scoped validation and audit logging (`swimmers/`, `seasonal_roster/`, `auth/web.py`, `templates/roster.html`, `static/roster.js`, `static/app.css`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `docs/coach-guide.md`).
- [x] ~~The Meets page uses a card grid that makes season filtering, result follow-up, and adding past versus future meets difficult to scan.~~
  - Rebuilt Meets as a responsive two-column schedule with season/course/search filters, past/future tabs, readable date ranges, result-state labels, direct missing-result uploads, and separate past-result and future-planning creation paths while retaining the existing dialogs and row actions (`meets/web.py`, `templates/planned_meets.html`, `static/meets.js`, `static/app.css`, `tests/test_webapp.py`, `tests/test_browser_workflows.py`, `docs/coach-guide.md`).
- [x] ~~Roster pagination interrupts scanning, filter headings add visual noise, and the meet-entry action can overflow small screens while competing with result upload.~~
  - Changed Roster to one continuous in-container scroll with filter-wide selection, removed the redundant customizer heading, made result upload the clear meet-detail action, reduced manual entry marking to a compact secondary link, and introduced restrained reusable SVG icons for key roster and meet actions/statuses (`templates/_icons.html`, `templates/roster.html`, `templates/planned_meets.html`, `templates/planned_meet_detail.html`, `static/roster.js`, `static/app.css`, `tests/`, `docs/`).
- [x] ~~deployment host rsync deployment rejects workspace changes and rolls back migration 019 because schema and row-count validation are hard-coded for migration 018.~~
  - Removed the clean-worktree gate, made release staging unique, added SSH/rsync retry and preflight safeguards plus a remote deploy lock, derived the expected schema from staged migrations, and made row-count validation migration-aware so new tables and expected roster backfill growth do not look like lost data (`scripts/rsync_deploy-host.sh`, `tests/test_server_config.py`, `docs/README.md`, `docs/hosting.md`, `docs/handoff.md`).
- [x] ~~Roster membership is limited to one mutable SCY/SCM/LCM setting, previous-season rosters cannot be viewed, meet imports change the current roster, and aged-out swimmers appear as unknown age.~~
  - The roster key was only the numeric year, and identity resolution eagerly attached every HY3 swimmer to today's roster. Migration 020 preserves configured membership, splits each year into Short/Long Course rosters, backfills historical membership from results and entries, and relabels them as `YYYY-YYYY Short/Long Course`. Meet imports now add eligible swimmers only after the meet date/course is known, the Roster page provides read-only historical selection, and swimmers over 18 are excluded (`migrations/results/020_course_season_rosters.sql`, `infra/`, `shared/season.py`, `seasonal_roster/`, `hy3/importer.py`, `imports/service.py`, `swimmers/`, `dashboard/`, `templates/`, `static/`, `tests/`, `docs/coach-guide.md`, `docs/db_schema.md`).
- [x] ~~Group Times displays meets that nobody in the visible swimmer selection attended, and exports do not consistently apply the rule per worksheet.~~
  - Centralized meet filtering around the displayed athletes' participation keys, applied it to the browser payload and current-view CSV, and reapplied it after each XLSX worksheet narrows to one exact age and gender (`spreadsheet/`, `exports/service.py`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Meet and Roster waste vertical space, lose filter choices, cannot sort table columns, and expose duplicate or inconsistent controls.~~
  - Compacted both workspaces, removed helper copy and count footers, aligned the unboxed season selectors, remembered club-scoped filters, added reversible accessible column sorting, normalized the roster gender choices, kept incomplete identities first, and removed the duplicate Roster import action in favor of Edit current season (`templates/planned_meets.html`, `templates/roster.html`, `static/meets.js`, `static/roster.js`, `static/app.css`, `meets/web.py`, `swimmers/service.py`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Meets still shows year-only seasons, its create choices lack guidance, and Diagnostics has no live process health.~~
  - Changed the Meets selector to the same `YYYY-YYYY Short/Long Course` model as Roster, restored concise descriptions inside both meet-creation paths, and added on-demand live diagnostics for response time, CPU, and memory while the page is visible (`meets/web.py`, `templates/planned_meets.html`, `static/meets.js`, `infra/runtime_metrics.py`, `adminpanel/web.py`, `auth/web.py`, `templates/admin_diagnostics.html`, `static/diagnostics.js`, `static/app.css`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Home treats optional meet entries as an important next action, Diagnostics response time only changes on Refresh, and Family Access has an overly specific label suggestion.~~
  - Removed unmarked entries from Home's reminder priority, changed Diagnostics to time real uncached browser-to-server pings every two seconds with latest and rolling-average values, lazily created the server process sampler only when the page opens, and changed the Family Access label placeholder to `Parents` (`dashboard/`, `infra/runtime_metrics.py`, `adminpanel/web.py`, `static/diagnostics.js`, `templates/admin_diagnostics.html`, `templates/share_links.html`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Diagnostics CPU appears frozen and does not explain what its percentage measures.~~
  - Idle process usage was repeatedly rounded to `0.0%`, hiding that each two-second sample was new. The App CPU card now defines its one-core basis, preserves sub-`0.1%` activity, and displays raw CPU milliseconds, interval length, and the sample time on every update (`infra/runtime_metrics.py`, `static/diagnostics.js`, `templates/admin_diagnostics.html`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Meets duplicates course filtering and omits empty Long Course seasons from the season selector.~~
  - Removed the separate SCY/SCM/LCM course filter and now materializes both Short Course and Long Course options for every school year represented in Meets, including course seasons with no meets yet (`meets/web.py`, `templates/planned_meets.html`, `static/meets.js`, `tests/`, `docs/coach-guide.md`).
- [x] ~~Repeated in-app navigation retains old analysis panels and steadily increases browser memory.~~
  - The results analysis panel registered a global event listener without removing it, and several async pages kept API work alive after their DOM was replaced. Alpine now initializes the panel once, removes its listener, and aborts page-owned requests and workspace callbacks during teardown (`static/analysis.js`, `static/results.js`, `static/relays.js`, `static/sheet.js`, `static/team_results.js`, `static/dynamic_pages.js`, `templates/index.html`, `tests/test_webapp.py`).
