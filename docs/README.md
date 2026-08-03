# swimresults

Multi-tenant web app for browsing and analyzing swim meet results. Built around the **HY3 file format** (Hy-Tek meet management exports) — coaches upload an HY3 from each meet and the app instantly populates results, spreadsheet, and relay views.

Features:
- Guided HY3 import: previews the meet, detects likely club/external files, connects results to a planned meet, and lets coaches review missing-ID swimmer matches before writing results.
- Swimmer identity matching across HY3 and roster sources, with USA Swimming ID matching, remembered aliases, provisional profiles, and conservative name suggestions for school meets.
- Preseason meet planning with group assignments, swimmer attendance decisions, deadlines, notes, and imported-result reconciliation.
- Per-swimmer results page with national-standard color coding and Illinois Regional / Age Group cut indicators.
- Group spreadsheet with sticky columns, immersive scroll mode, and a per-cell inspector showing the gap to the next standard.
- Relay Manager that solves the optimal medley/free relay assignment from each season's best times.
- Multi-club tenancy (`/club/<slug>/...`) so multiple clubs share one binary with isolated tables.
- Three-tier auth: **coach** (per-club scopes), **admin** (manages one club), **owner** (global console). Email verification grants new accounts read-only access; a club admin approves broader permissions. Themed verification and one-hour password-reset emails are sent through Resend.
- Family Access links — read-only, scoped to swimmer results or group sheets; coaches can create, copy, preview, and revoke them from **More → Family Access**.
- Club-admin/owner-protected data export to XLSX or a multi-file CSV ZIP, with gender/age sheets and previous same-course season bests.
- Persistent owner-managed club configuration, guarded club deletion with retained meet data, plus an owner-only diagnostics page with structured action/crash logs.
- Standalone Illinois and national time-standard exporters.

## Commands

First sync the environment so project script entry points are installed:

```bash
uv sync
```

Command rule of thumb:
- Preferred: `uv run <project-script>`
- Fallback: `uv run python -m <module>`

Export standards:

```bash
uv run export-standards
```

This writes a single standards database to `standards/standards.sqlite`.

Sync FMC results:

```bash
uv run sync-fmc-times
```

Sync GoMotion My Results with login:

```bash
uv run sync-gomotion-results --user YOUR_USERNAME --password YOUR_PASSWORD
```

If you omit either argument, the script prompts for it interactively.

Import HY3 swimmer roster rows into SQLite:

```bash
uv run import-hy3-swimmers path/to/meet.hy3
```

By default this writes to `results/hy3_swimmers.sqlite`.

Optional CSV export for the imported rows:

```bash
uv run import-hy3-swimmers path/to/meet.hy3 --csv results/hy3_swimmers.csv
```

The web app can also re-import a file already in its upload directory with an authenticated, CSRF-protected POST to `/club/<slug>/api/hy3/import`, using JSON such as `{"paths":["uploaded-meet.hy3"]}` and the `X-CSRF-Token` header. Paths outside the configured upload directory and client-selected CSV output paths are rejected.

Uploaded files live under a stable per-club namespace inside the app-owned upload root. HY3 tables use that same tenant namespace whether HY3 data shares the results database or uses a separate SQLite file. A configured separate HY3 database is initialized and migrated during startup, before the read-only health probe runs.

HY3 upload defaults are 20 files per upload/import request, 2,000 retained files per club, and 512 MB retained storage per club. New uploads are refused when a club reaches either retained-storage limit; the app does not silently delete old source files. Override these with `SWIMRESULTS_MAX_HY3_FILES`, `SWIMRESULTS_HY3_STORAGE_FILES`, and `SWIMRESULTS_HY3_STORAGE_MB`. Upload POSTs are limited to 30/hour per client IP and JSON re-imports to 60/hour. Upload directories are kept mode `0700` and files mode `0600`.

HY3 import routes in the web app:
- `http://127.0.0.1:5000/club/<slug>/upload/` for the guided import center and import history
- `http://127.0.0.1:5000/club/<slug>/test/upload/` as a compatibility URL for the same workflow

The HY3 storage model is member-centered:
- canonical swimmer identity uses `usaswimming_id` when the source row contains a valid 14-character USA Swimming ID
- HY3 parser support now covers both observed D1 USA-ID layouts:
  - legacy offset slice `[71:85]`
  - newer offset slice `[69:83]` used by files with the new 14-character hex-style USA IDs
- when a row has no USA Swimming ID, the app creates a stable source key and asks a coach to confirm a suggested club profile, create a provisional profile, or leave the swimmer out
- external/school meets never accept a name suggestion automatically; confirmed matches and “not our swimmer” decisions are remembered for later imports
- club roster imports can create provisional profiles without an ID and attach a USA Swimming ID when a later roster supplies one

Playwright requires a browser install the first time:

```bash
uv run playwright install chromium
```

Run the local web app:

```bash
uv run serve-fmc-web --host 127.0.0.1 --port 5000
```

Run via systemd user service (recommended for deploy-host/server):

```bash
./scripts/install_systemd_service.sh --host 127.0.0.1 --port 5000
```

On deploy-host, if you are not running from the repo root, pass the deploy path explicitly:

```bash
./scripts/install_systemd_service.sh --project-dir /home/boatflyer/swimresults --host 127.0.0.1 --port 5000
```

When the service is bound behind a trusted private reverse proxy such as Caddy, add `--trust-proxy-headers` so rate limits and audit entries use the original client IP:

```bash
./scripts/install_systemd_service.sh --host 127.0.0.1 --port 5000 --trust-proxy-headers
```

The flag configures Waitress to preserve headers from exactly one loopback proxy. Do not enable it for a directly exposed service or bind Waitress publicly while it is enabled.

The installer writes the service with `UMask=0077` and repairs private permissions on the login/environment files, top-level result databases, and the default HY3 upload tree before restart. The generated unit file is also mode `0600`.

Then manage it with:

```bash
systemctl --user status swimresults-web.service
systemctl --user restart swimresults-web.service
journalctl --user -u swimresults-web.service -f
```

If this is a headless server and the user service does not survive logout/reboot, enable lingering:

```bash
sudo loginctl enable-linger $USER
```

Credential note:
- The env-based `example@example.com / 1234` override has been **removed**. All coach login is DB-backed; the bootstrap admin/owner is sourced from `mylogin.txt` (or `SWIMRESULTS_ADMIN_EMAIL` + `SWIMRESULTS_ADMIN_PASSWORD_HASH`).
- Set `SWIMRESULTS_LOCAL_DEV=1` for local-loopback runs; the app then accepts an empty `SWIMRESULTS_SECRET_KEY`, sets `SESSION_COOKIE_SECURE=False`, and skips HSTS.
- Non-local runs **must** provide a strong `SWIMRESULTS_SECRET_KEY` (or, equivalently, line 4 of `mylogin.txt`). The app aborts at boot otherwise.
- Request bodies default to 25 MB. Flask and production Waitress use the same `SWIMRESULTS_MAX_UPLOAD_MB` cap, and Waitress additionally limits request headers to 64 KB. Override the app-owned upload directory with `SWIMRESULTS_HY3_UPLOAD_DIR`.
- HY3 import accepts direct `.hy3` files or ZIP archives. ZIPs are capped at 100 entries, 20 extracted HY3 files, 16 MB per HY3 member, and 64 MB expanded HY3 data; encryption, symlinks, nested ZIPs, uncommon compression, and unsafe compression ratios are rejected.
- Roster CSV/XLSX imports accept at most 10,000 data rows. XLSX files are also limited to 1,000 archive entries and 32 MB expanded data, reject encryption, and reject unsafe compression ratios.
- Request and audit logs store matched route templates (for example, `/share/access/<token>`) instead of concrete bearer tokens or path identifiers.
- Signup and password-reset request POSTs default to 5/hour per client IP; reset-link requests default to 20/hour. Authentication rejects malformed or oversized credentials before database/hash work: email addresses are limited to 254 characters and passwords to 128; new passwords must be at least 8 characters.
- Transactional email uses `RESEND_API_KEY` and `SWIMRESULTS_FROM_EMAIL` (default `noreply@example.invalid`). Password-reset responses are deliberately identical for unknown and ineligible accounts.

`mylogin.txt` format (next to the app, or `SWIMRESULTS_ADMIN_LOGIN_FILE`):

```
me@example.com:scrypt:32768:8:1$....$....   # line 1: bootstrap owner email + werkzeug password hash
# optional second bootstrap owner
                                            # blank line OK
<flask-secret-key-on-line-4>                # line 4: Flask SECRET_KEY (production fallback)
```

Generate the password hash:
```bash
uv run python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YOUR_PASSWORD'))"
```

By default the web app reads results from `results/swimresults.sqlite`, reads and writes HY3 data in the same file (`SWIMRESULTS_SINGLE_DB=1`), reads standards from `standards/standards.sqlite`, and binds to port `80` unless overridden. Club data and share links use tenant-prefixed tables. `coach_accounts`, clubs, and audit logs are global control tables; account queries must always filter by `club_slug` when operating in a club context.

Recommended local dev URL is `http://127.0.0.1:5000` using `--host 127.0.0.1 --port 5000`.

Equivalent module form (also valid):

```bash
uv run python -m webapp
```

If needed, you can override the HY3 database path separately:

```bash
uv run serve-fmc-web --hy3-db results/hy3_swimmers.sqlite
```

You can also override the standards database path:

```bash
uv run serve-fmc-web --standards-db standards/standards.sqlite
```

Project layout note:
- runtime entrypoint is a thin compatibility shim at `webapp.py`
- app composition/runtime wiring lives in `app/factory.py`
- compatibility exports used by tests/scripts live in `app/compat.py`
- frontend assets/templates live in `static/` and `templates/`
- data intake modules live under `intake/`: `intake/fmc.py`, `intake/gomotion.py`, `intake/hy3tosqlite.py`, `intake/standards.py`

Available views (replace `<slug>` with your tenant — `fmc` is the default):
- Club selector: `http://127.0.0.1:5000/`
- Coach login: `http://127.0.0.1:5000/club/<slug>/login`
- Coach signup: `http://127.0.0.1:5000/club/<slug>/signup` (email verification grants read-only access; admin approval grants full permissions)
- Password reset request: `http://127.0.0.1:5000/club/<slug>/forgot-password`
- Coach dashboard: `http://127.0.0.1:5000/club/<slug>/`
- Team Results — Swimmers: `http://127.0.0.1:5000/club/<slug>/team-results/swimmers`
- Team Results — Group Sheet: `http://127.0.0.1:5000/club/<slug>/team-results/group-sheet`
- Season Meets: `http://127.0.0.1:5000/club/<slug>/meets`
- Relay Manager: `http://127.0.0.1:5000/club/<slug>/relays`
- Import Meet Results: `http://127.0.0.1:5000/club/<slug>/upload/`
- Family Access: `http://127.0.0.1:5000/club/<slug>/share-links` (coach sharing permission required)
- Manage Club: `http://127.0.0.1:5000/club/<slug>/manage` (club admin / owner only)
- Quick Tour: `http://127.0.0.1:5000/club/<slug>/help`
- Admin login: `http://127.0.0.1:5000/admin/login`
- Admin Console: `http://127.0.0.1:5000/admin/` (global owner only)
- Diagnostics: `http://127.0.0.1:5000/admin/diagnostics` (global owner only)
- Health: `http://127.0.0.1:5000/health` (minimal read-only results/HY3 database probe)

See [`db_schema.md`](db_schema.md) for the full database schema and tenant table conventions.

## Deploy

Deploy to the remote `deploy-host` host without copying local databases, HY3 uploads, virtualenvs, or cache directories:

```bash
./scripts/rsync_deploy-host.sh --deploy
```

The deploy option synchronizes locked dependencies and reinstalls the local application package so newly added domain packages are discoverable, then clears any systemd start-limit failure, restarts `swimresults-web.service`, and requires `/health` to pass. Use the script without `--deploy` when you only want to copy files.

Optional overrides:

```bash
REMOTE_USER=YOUR_USER REMOTE_DIR=~/apps/swimresults ./scripts/rsync_deploy-host.sh --deploy
```

If you want the remote tree pruned to match the local repo, use:

```bash
./scripts/rsync_deploy-host.sh --delete --deploy
```

## VS Code Remote Debugging

For a remote SSH VS Code environment, this repo now includes:
- `.vscode/launch.json` with a `Swimresults Webapp` debug config
- `.vscode/tasks.json` with a `Run Swimresults Webapp` task

The debug config launches:

```bash
python -m webapp --host 127.0.0.1 --port 5000 --debug
```

The task runs:

```bash
uv run serve-fmc-web --host 127.0.0.1 --port 5000
```
