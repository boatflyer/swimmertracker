# Public demo tooling

Build from the repository root with the existing development dependencies:

```bash
uv sync --extra dev
uv run python scripts/demo/build.py --output results/demo-export
```

Point the normal Flask app's `SWIMRESULTS_DEMO_DIR` at `$PWD/results/demo-export/demo`. The output must start empty. The exporter deterministically fabricates 64 swimmers and date-relative meets, imports HY3 through the real upload/review/confirm flow in temporary SQLite databases, and exports four combinations of two sample imports. Current-season coverage depends on the build date. All assets live under one content-hashed bundle directory; HTML, CSS and runtime data/download references use that directory. Text assets have prebuilt gzip variants and all bundle assets are immutable. Views load only selected JSON; the export contains no database. The sample dialog replays those imports and cannot read visitor files. Account, edit, entry, share and download-report actions are omitted.

These are offline commands in `scripts/`, because they compose multiple domains and Flask without becoming runtime feature dependencies. Schema, club provisioning and account creation reuse the application's production functions; there are no imports from `tests/` or duplicated schema/account helpers. BeautifulSoup and Playwright remain development-only dependencies.

Publication cleanup traverses nested HTML templates as well as the document, so cloned views retain demo navigation without private club links, edit controls, sharing scripts or CSRF fields. Soup Sieve 4 treats template contents as separate selector scopes.

The app owns the public homepage and `/demo/` server. To refresh the tour screenshots against that server:

```bash
uv run python scripts/demo/capture.py --origin http://127.0.0.1:5000
```

Images land in `static/home/shots/`. The capture uses Chromium and the app's real CSP. Do not commit generated exports, databases or HY3 files. See [setup](../../docs/README.md#optional-public-demo), [production publication](../../docs/hosting.md#public-demo-artifact), and the Flask integration/browser tests in `tests/test_public_home_demo.py` and `tests/test_browser_workflows.py`.
