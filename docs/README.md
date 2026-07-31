# swimresults

Multi-tenant web app for browsing and analyzing swim meet results. Built around the **HY3 file format** (Hy-Tek meet management exports) — coaches upload an HY3 from each meet and the app instantly populates results, spreadsheet, and relay views.

Features:
- HY3 ingest: parses D1 (swimmers), E1/E2 (events + times), and B1/C1 (meet/team) records into a SQLite database. Auto-creates swimmer profiles keyed by USA Swimming ID.
- Per-swimmer results page with national-standard color coding and Illinois Regional / Age Group cut indicators.
- Group spreadsheet with sticky columns, immersive scroll mode, and a per-cell inspector showing the gap to the next standard.
- Relay Manager that solves the optimal medley/free relay assignment from each season's best times.
- Multi-club tenancy (`/club/<slug>/...`) so multiple clubs share one binary with isolated tables.
- Three-tier auth: **coach** (per-club), **admin** (per-club admin + scope flags), **owner** (global). Self-service signup with admin approval gate.
- Parent share links — read-only, scoped to a results page or spreadsheet group; the URL stays retrievable from the Manage Links page until the link is revoked.
- Admin-protected club data export to XLSX or a multi-file CSV ZIP, with gender/age sheets and previous same-course season bests.
- Persistent owner-managed club configuration plus an admin diagnostics page with structured action/crash logs.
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

The web app can also trigger the same importer with a local POST request to `/api/hy3/import`
using JSON like `{"paths":["resources/example.hy3"]}`. Imported HY3 tables are stored in a separate HY3 SQLite database.

HY3 sandbox routes in the web app:
- `http://127.0.0.1:5000/test/` for browsing imported HY3 members and raw roster rows
- `http://127.0.0.1:5000/test/upload/` for uploading `.hy3` files into the app database

The HY3 storage model is member-centered:
- canonical swimmer identity uses `usaswimming_id` when the source row contains a valid 14-character USA Swimming ID
- HY3 parser support now covers both observed D1 USA-ID layouts:
  - legacy offset slice `[71:85]`
  - newer offset slice `[69:83]` used by files with the new 14-character hex-style USA IDs
- when a source row does not contain a valid USA Swimming ID, the app uses a deterministic fallback member key so sandbox uploads still import cleanly
- HY3 imports are filtered to the current FMC roster when the destination database includes the local `swimmers` roster table
- some HY3 meet-result exports (including the current IHSA sample files in `resources/`) still do not carry USA Swimming IDs in their `D1` swimmer rows, so those imports rely on FMC roster-name matching instead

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

`mylogin.txt` format (next to the app, or `SWIMRESULTS_ADMIN_LOGIN_FILE`):

```
me@example.com:scrypt:32768:8:1$....$....   # line 1: bootstrap owner email + werkzeug password hash
# optional second admin
                                            # blank line OK
<flask-secret-key-on-line-4>                # line 4: Flask SECRET_KEY (production fallback)
```

Generate the password hash:
```bash
uv run python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('YOUR_PASSWORD'))"
```

By default the web app reads results from `results/swimresults.sqlite`, reads and writes HY3 data in the same file (`SWIMRESULTS_SINGLE_DB=1`), reads standards from `standards/standards.sqlite`, and binds to port `80` unless overridden.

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
- Coach signup: `http://127.0.0.1:5000/club/<slug>/signup` (lands inactive — needs admin approval)
- Results: `http://127.0.0.1:5000/club/<slug>/`
- Spreadsheet: `http://127.0.0.1:5000/club/<slug>/spreadsheet`
- Relay Manager: `http://127.0.0.1:5000/club/<slug>/relays`
- HY3 Upload: `http://127.0.0.1:5000/club/<slug>/upload/`
- HY3 Member Profiles: `http://127.0.0.1:5000/club/<slug>/test/`
- Manage Links: `http://127.0.0.1:5000/club/<slug>/share-links` (coach only)
- Manage Club: `http://127.0.0.1:5000/club/<slug>/manage` (club admin / owner only)
- Help: `http://127.0.0.1:5000/club/<slug>/help`
- Admin login: `http://127.0.0.1:5000/admin/login`
- Admin Console: `http://127.0.0.1:5000/admin/` (admin / owner)
- Health: `http://127.0.0.1:5000/health`

See [`db_schema.md`](db_schema.md) for the full database schema and tenant table conventions.

## Deploy

Deploy to the remote `deploy-host` host without copying local databases, virtualenvs, or cache directories:

```bash
./scripts/rsync_deploy-host.sh --deploy
```

The deploy option runs `uv sync --frozen` remotely, clears any systemd start-limit failure, restarts `swimresults-web.service`, and requires `/health` to pass. Use the script without `--deploy` when you only want to copy files.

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
