# AI Assistant Guide — swimresults

This file is the project-specific brief for any AI coding assistant (Claude Code, OpenAI/Codex agents, Gemini, etc.). `CLAUDE.md`, `AGENTS.md`, and `Gemini.md` at the repo root are kept identical — edit them together.

For deeper context, read `docs/README.md`, `docs/handoff.md`, `docs/db_schema.md`, `docs/security.md`, and `docs/framework.md` (Alpine.js patterns).

---

## What this project is

A Flask multi-tenant swim-results app for swim clubs. Coaches upload Hy-Tek `.hy3` meet files; the app ingests them into SQLite and renders Results, Spreadsheet, Relay, and Analysis views. Parents get scoped read-only access via share links.

- Multi-club tenancy: routes are prefixed `/club/<slug>/...`. FMC and RISE share one binary with isolated tables (`club_fmc__*`, `club_rise__*`).
- Three coach roles: `coach`, `admin`, `owner`. Bootstrap owner is in `mylogin.txt`.
- Frontend: Alpine.js 3.14.8 from CDN (no build step). Vanilla CSS in `static/app.css` + `static/sheet.css`. One `Alpine.data()` component per interactive page.
- Backend: domain modules with `models.py` / `repository.py` / `service.py` / `web.py` per area (`auth/`, `swimmers/`, `spreadsheet/`, `relays/`, `standards/`, `hy3/`, `analysis/`, `groups/`).
- Wiring: `app/factory.py:create_app()` registers all routes. `app/server.py` is the canonical server entrypoint.

---

## Run / test commands

```bash
uv sync --extra dev                            # install deps + entry points
uv run swimresults-migrate                     # initialize/upgrade the database offline
uv run serve-swimresults-web --host 127.0.0.1 --port 5000   # run the website locally
uv run pytest tests/ -q                         # full test suite (~119 tests)
uv run pytest tests/ -q -k "not real_hy3"       # fast loop (skips end-to-end HY3)
uv run python -m app.config --generate-hash    # generate a password hash
```

`pyproject.toml` does not configure `--timeout` — don't pass it to pytest.

---

## Conventions an AI must respect

### Architecture
- **Per-domain layers**: keep new SQL in `<domain>/repository.py`, business logic in `service.py`, route registration in `web.py`. `app/factory.py` wires the registrar functions together — register new endpoints there if you add a `web.py`.
- **Shared utilities** live in `shared/` (constants, time/age-group math). Don't copy these into a domain module — import them.
- **Connection-per-request**: each handler gets its own connection via `get_results_db()`. Don't cache connections globally.
- **Migrations**: schema changes go in `migrations/results/NNN_description.sql` and are applied offline with `swimresults-migrate`. Startup validates the current schema without changing it. Tenant-prefixed tables (`club_<slug>__*`) are defined by `infra/club_namespace.py` — extend its column lists when you add columns to a tenant table.

### Frontend
- Alpine components register via `document.addEventListener("alpine:init", () => Alpine.data("name", () => ({...})))`. Match this pattern.
- **CSP gotcha**: inline `<script>` and inline `onclick=` are blocked. Put data on `<meta>` tags or `data-*` attributes; wire handlers via Alpine `@click` or shared delegation in `static/lib.js`.
- **SVG namespace**: Alpine `<template x-for>` inside SVG silently fails to render real SVG nodes (template clones are HTML-namespaced). Build SVG strings in JS and inject via `x-html` on a parent `<g>`. See `static/analysis.js` for the pattern.
- **`viewBox` is case-sensitive**: when you write `:viewBox="..."`, HTML lowercases it to `viewbox` and browsers ignore it. Hard-code the attribute when dimensions are static.
- Pages own their scrolling. `.app-main` is `overflow: hidden`. A new page-level container needs `flex: 1; min-height: 0; overflow-y: auto;` (see `.help-page`, `.content-page` in `static/app.css`).
- Don't add a build step or pull in a bundler.

### Backend
- **Tenant scoping**: never write to bare `share_links` / `coach_accounts` etc. — the `infra/club_namespace.py` shim rewrites them to `club_<slug>__*`. New tenant tables need to be added to that shim's allow-list.
- **CSRF**: every state-changing route checks `is_valid_csrf()`. The token lives in `<meta name="swimresults-csrf-token">` and `static/lib.js` exposes it at `window.SwimContext.csrfToken`.
- **Standards** (`standards/`): user-owned. Don't restructure the classification logic without an explicit ask. The relay solver's top-4 candidates-per-stroke cap (max 256 permutations) must stay.
- **Auth**: `auth/web.py:before_request` is the single chokepoint. Add new public endpoints to `public_endpoints` there; add new parent-accessible endpoints to the parent endpoint sets.

### Style
- **Comments**: default to none. Only add a one-line comment when the *why* is non-obvious — a bug workaround, a hidden invariant, a security trade-off. Don't restate what the code does.
- **No backwards-compat shims**: if something is unused, delete it. Don't leave `// removed`, renamed-to-underscore vars, or re-exports.
- **Tests**: prefer the integration tests in `tests/test_webapp.py` and `tests/test_real_hy3_pipeline.py`. They use the real Flask app + SQLite. Don't mock the DB.
- **Bug log**: `docs/bugs.md` is the running fix log. When you complete a bug, mark it `[x]` with `~~strikethrough~~` and add a sub-bullet describing the root cause + fix + touched files.

---

## What NOT to do

- Don't use destructive git operations (`reset --hard`, `push --force`, `branch -D`) without explicit user direction.
- Don't run `git status -uall`. The repo has a large `results/hy3_uploads/` tree.
- Don't commit unless asked. Don't push unless asked. Don't create PRs unless asked.
- Don't mock the database in tests. The integration tests catch real migration / schema issues.
- Don't add Vite, webpack, esbuild, or any bundler. The frontend is intentionally build-step-free.
- Don't introduce a new dependency without first checking `pyproject.toml` for an existing one that fits.
- Don't widen the relay solver search space beyond top-4 per stroke.
- Don't change the standards classification logic without an explicit ask.
- Don't commit secrets. `mylogin.txt` is gitignored; keep it that way.

---

## When something looks wrong

- **CSP error in console**: you almost certainly added inline JS or `onclick=`. Move it to `static/*.js` or use `data-*` attributes.
- **Alpine reactivity not firing**: check that your block is inside the `x-data` scope and that the component is registered before Alpine boots (load the JS in `{% block extra_head %}`).
- **HY3 import looks wrong**: `hy3/importer.py:_parse_hy3_stream_full` tracks `last_swimmer` so D1 swimmer info propagates to following E2 result rows. Don't read swimmer fields off the E2 line itself — those bytes are place/seed.
- **Inspector / spreadsheet shows nothing**: the autoselect filters were removed (5/3 fix). All four dropdowns start empty; the page only renders after the user picks.
- **Share link URL "URL not stored"**: legacy row from before 2026-05-04 when `token_plaintext` started being persisted. Revoke and recreate.

---

## Reference docs

- `docs/README.md` — runtime & deploy
- `docs/handoff.md` — architecture map
- `docs/db_schema.md` — full SQLite schema, tenant table mirroring
- `docs/security.md` — auth model, CSP, share-token trade-off
- `docs/framework.md` — Alpine.js migration patterns
- `docs/bugs.md` — running fix log; append here when you finish a bug
- `docs/coach-guide.md` — user-facing guide; mirror UX changes here
- `docs/multi-club.md` — tenancy model
- `docs/email.md` — verification email + Resend integration
- `docs/hosting.md` — Caddy / systemd setup on the production host
