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
- [x] Bare `/api/...` was briefly blocked, which broke existing frontend calls like relay options. Fixed it so bare API routes remain available but resolve through the authenticated session's tenant.
- [x] Share-link activation redirected parents to bare `/` or `/spreadsheet`, which could drop tenant context. Fixed redirects to preserve `/club/<slug>/...`.
- [x] Added regression coverage for RISE login, FMC/RISE route symmetry, FMC/RISE schema symmetry, tenant-scoped bare API behavior, and deprecated bare page routes.

## plans 4/24
- [ ] test signup and doesn't go to spam
- [x] admin roles and coach hierarchy (implemented role-based model with owner/admin/coach and club manage controls)
  - [ ] properties for each user
    - [ ] name
    - [x] email
    - [ ] email is verified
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
