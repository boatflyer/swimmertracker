# swimresults

Local tools for:
- exporting Illinois and national swim standards
- syncing FMC swimmer results from public Swimcloud data
- browsing the synced results in a local web app
- generating spreadsheet-style group sheets in a second local web app view

## Commands

Export standards:

```bash
uv run export-standards
```

Sync FMC results:

```bash
uv run sync-fmc-times
```

Sync GoMotion My Results with login:

```bash
uv run sync-gomotion-results --user YOUR_USERNAME --password YOUR_PASSWORD
```

If you omit either argument, the script prompts for it interactively.

Playwright requires a browser install the first time:

```bash
uv run playwright install chromium
```

Run the local web app:

```bash
uv run python -m swimresults.webapp
```

By default the web app reads from `results/fmc_swimcloud.sqlite` and serves on `http://127.0.0.1:7614`.

Available views:
- Results app: `http://127.0.0.1:7614/`
- Spreadsheet app: `http://127.0.0.1:7614/spreadsheet`
