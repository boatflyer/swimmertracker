# swimresults

Local tools for:
- exporting Illinois and national swim standards
- syncing FMC swimmer results from public Swimcloud data
- browsing the synced results in a local web app
- generating spreadsheet-style group sheets in a second local web app view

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
- `http://127.0.0.1:7614/test/` for browsing imported HY3 members and raw roster rows
- `http://127.0.0.1:7614/test/upload/` for uploading `.hy3` files into the app database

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
uv run serve-fmc-web
```

Credential note:
- local loopback runs (`--host 127.0.0.1` / `localhost`) keep the existing dev baseline (`example@example.com` with password `1234`) when `COACH_LOGIN_PASSWORD_HASH` is not set.
- non-local non-debug runs require an explicit `COACH_LOGIN_PASSWORD_HASH` environment variable.

By default the web app reads FMC results from `results/fmc_swimcloud.sqlite`, reads and writes HY3 data in `results/hy3_swimmers.sqlite`, reads standards from `standards/standards.sqlite`, and serves on `http://127.0.0.1:7614`.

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
- app runtime lives at repo root: `webapp.py`, `static/`, `templates/`
- data intake modules live under `intake/`: `intake/fmc.py`, `intake/gomotion.py`, `intake/hy3tosqlite.py`, `intake/standards.py`

Available views:
- Results app: `http://127.0.0.1:7614/`
- Spreadsheet app: `http://127.0.0.1:7614/spreadsheet`

## Deploy

Rsync the repo to the remote `deploy-host` host without copying local virtualenvs or cache directories:

```bash
./scripts/rsync_deploy-host.sh
```

Optional overrides:

```bash
REMOTE_USER=YOUR_USER REMOTE_DIR=~/apps/swimresults ./scripts/rsync_deploy-host.sh
```

If you want the remote tree pruned to match the local repo, use:

```bash
./scripts/rsync_deploy-host.sh --delete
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
