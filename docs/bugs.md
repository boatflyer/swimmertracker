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
  - Rewrote the in-app Help page around real tasks and current behavior, replaced user-facing “slug” language with “club web address,” and refreshed the coach, security, schema, hosting, email, handoff, framework, and multi-club documentation (`templates/help.html`, `docs/*.md`).
