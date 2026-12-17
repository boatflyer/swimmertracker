# Production hosting

Deploy `resources/standards_history.json` with the application; the normal rsync includes it. This immutable published-edition archive is separate from the live `--refresh-standards` database input, so refreshing current references cannot regrade historic swims. This change performs no result/schema migration and changes no stored swim rows. Build new editions offline with `uv run python scripts/build_standards_history.py`; existing editions cannot be overwritten. See [archive coverage and verification](historical-standards.md).

Run Waitress on loopback behind a TLS-terminating reverse proxy or Cloudflare Tunnel. Keep the site-specific service environment, proxy configuration, and credentials outside Git.

## Layout

```text
~/projects/swimresults/
├── .venv/
├── mylogin.txt
├── results/
│   ├── swimresults.sqlite
│   └── hy3_uploads/<namespace>/
├── resources/standards.sqlite
├── src/swimresults/
└── committed application source

~/.config/systemd/user/swimresults-web.service
~/.config/swimresults.env
~/backups/swimresults/<UTC timestamp>/
```

The generated service runs:

```text
<project>/.venv/bin/serve-swimresults-web --host 127.0.0.1 --port 5000
```

It uses `Type=notify`, a 30-second systemd watchdog, automatic restart, `UMask=0077`, `MemoryMax=768M`, and an optional private environment file. The generated unit also enables the owner-only in-app restart control. That control reauthenticates the owner and signals only the current web process; `Restart=always` starts the same unit again without granting the app a shell or permission to control other units.

## Prerequisites

- Linux user with `systemd --user`, `uv`, `git`, `rsync`, `ssh`, `curl`, `flock`, and Python 3.
- Cloudflare Tunnel and a loopback route to Waitress, through Caddy or in [direct mode](#direct-cloudflare-tunnel-cutover).
- A strong Flask secret in `~/.config/swimresults.env` or line 4 of `mylogin.txt`.
- Bootstrap owner credentials in `mylogin.txt` or environment.
- Optional Resend credentials in the same private environment file.
- User lingering on headless systems so the service survives logout:

```bash
sudo loginctl enable-linger "$USER"
```

Example private environment:

```bash
SWIMRESULTS_SECRET_KEY=<long-random-value>
RESEND_API_KEY=<resend-key>
SWIMRESULTS_FROM_EMAIL=noreply@example.invalid
SWIMRESULTS_AUDIT_RETENTION_DAYS=90
```

Do not set `SWIMRESULTS_LOCAL_DEV=1` or `SWIMRESULTS_INSECURE_COOKIES=1` in production.

## Initial installation

```bash
cd ~/projects/swimresults
uv sync --frozen --no-dev
uv run swimresults-migrate --db results/swimresults.sqlite

scripts/install_systemd_service.sh \
  --project-dir "$PWD" \
  --host 127.0.0.1 \
  --port 5000 \
  --trust-proxy-headers
```

The installer:

- validates the project, `uv`, and user systemd bus;
- requires the installed `serve-swimresults-web` entry point;
- repairs private permissions on `.env`, `mylogin.txt`, `~/.config/swimresults.env`, result SQLite files, and the default upload tree;
- writes a mode-`0600` unit under `~/.config/systemd/user/`;
- reloads, enables, restarts, and displays status unless the matching `--no-*` flags are supplied.

Available installer options:

```text
--service-name NAME
--project-dir PATH
--host HOST
--port PORT
--trust-proxy-headers
--no-enable
--no-start
--no-status
```

Trusted proxy headers are safe only with a loopback Waitress bind and one trusted reverse proxy. `src/swimresults/runtime/server.py` rejects the trusted-proxy configuration on a public bind.

## Caddy

Manage any rollback proxy configuration outside the checkout.

## Cloudflare Tunnel

`cloudflared` can run on the deployment host. The system service `cloudflared.service` runs `cloudflared --config /etc/cloudflared/config.yml tunnel run`; the configuration and tunnel credentials under `/etc/cloudflared/` are root-readable, and the deploy user's `~/.cloudflared/cert.pem` is the `cloudflared tunnel login` certificate. Never print or copy either.

```bash
ssh "$REMOTE_HOST" 'systemctl is-active cloudflared && cloudflared --version'
```

These credentials run the tunnel and manage its DNS routes. They do not authorize zone settings: cache rules, WAF rules and purges need the Cloudflare dashboard or a separate API token scoped to that zone (for cache rules, **Zone → Cache Rules → Edit**), supplied through the environment and never committed.

### Direct Cloudflare Tunnel cutover

1. Set `SWIMRESULTS_CLOUDFLARE_HOST=www.example.invalid` in the private app environment and deploy with Caddy still in the request path. The deploy restart activates direct mode on loopback Waitress. While still behind Caddy, check both public hostnames, local `/health`, and sign-in. The app now checks the host, uses the validated `CF-Connecting-IP` for rate limits and audit, and treats requests as HTTPS. Waitress clears incoming standard proxy headers in this mode. [Cloudflare request headers](https://developers.cloudflare.com/fundamentals/reference/http-headers/)
2. Preserve the previous tunnel configuration in a root-only rollback file on the deployment host. Change the service URLs for both existing host rules to `http://127.0.0.1:5000`. Preserve the tunnel identity, credentials path, and final `http_status:404` rule. Keep the original Host header through the tunnel so Waitress can redirect the apex. Run the checks below against the proposed config before restarting `cloudflared.service`. [Cloudflare ingress validation](https://developers.cloudflare.com/tunnel/features/locally-managed-tunnels/configuration-file/#validate-ingress-rules)

   ```bash
   sudo cloudflared --config /etc/cloudflared/config.yml tunnel ingress validate
   sudo cloudflared --config /etc/cloudflared/config.yml tunnel ingress rule https://www.example.invalid/health
   sudo cloudflared --config /etc/cloudflared/config.yml tunnel ingress rule 'https://example.invalid/health?probe=1'
   ```

3. With Caddy still running, restart the tunnel and verify public HTTPS health, the apex redirect with its path and query intact, normal sign-in and secure cookies, the visitor IP in a controlled audit check, and the app security headers and private cache policy. Compare both ingress matches to port 5000. Check `/demo/` if a demo is configured.
4. Stop Caddy after the checks pass and repeat the public checks. Disable or remove it only after confirming the site works with it stopped. If the switch fails, start Caddy, restore ingress to port 8080, and restart the tunnel. If direct mode caused the failure, remove its environment setting and restart Waitress. Verify public health and sign-in again.

## Routine deployment

Set the SSH destination and public health URL in your private shell configuration. The values below are placeholders.

```bash
export REMOTE_HOST=deploy-host.example.invalid
export PUBLIC_HEALTH_URL=https://www.example.invalid/health
```

The live database, uploads, private archives and credentials stay outside Git. Use `.env.example` as a list of configuration keys. When enabling Resend, set `SWIMRESULTS_FROM_EMAIL` to a verified sender in the service environment.

For the November 2026 dependency security release, see the [dependency audit](audits/dependency-security-2026-11-07.md) for reviewed versions and the separate installed-runtime verification. Repository alert remediation does not verify the running server.

From the development machine:

```bash
scripts/deploy.sh --deploy
```

Without `--deploy`, the script only stages a preview release and exits.

To publish a reviewed standards seed along with the release:

```bash
scripts/deploy.sh --deploy --refresh-standards
```

This refreshes `time_standards` from the staged `resources/standards.sqlite` while the service is stopped, after the database backup and schema upgrade. The audit compares every installed reference value and the total count against the seed. Only the reference table may change its count; all other row-count protections remain enabled. Club collections and result history are preserved, and rollback restores the previous reference together with the database and code.

The October 2026 reference refresh installs Illinois Swimming's 2026–2027 youth Regional (556 cuts), youth Championship (544), Winter Senior (204), and Summer Senior (204) PDFs from its [official standards page](https://www.gomotionapp.com/team/ilslsc/page/events/time-standards). The additional cuts cover 13–14 and senior 50 Back/Breast/Fly. The 3,648 USA motivational cuts remain unchanged. This intentionally increases `time_standards` from 5,012 to 5,156 rows and uses `--refresh-standards` without the broader count override when upgrading from ledger 34, which has no club standards preferences to merge.

For a reviewed migration that intentionally changes existing-table row counts, use the explicit override. Schema 1.11.0 moves manual bests into result facts and source rows, so its deployment uses this flag:

```bash
scripts/deploy.sh --deploy --allow-intended-data-changes
```

It skips only the before/after row-count comparisons; migration-version validation, foreign-key checks, backups and rollback, and post-start smoke checks still run.

The deployment source is the current workspace snapshot, not only committed files; a clean Git worktree is not required. Review local changes before running it.

### Local/staging phase

1. Validate `git`, `rsync`, and `ssh`, numeric timeouts/retries/free-space settings, and safe remote paths.
2. Create a unique remote staging directory and verify required remote commands/disk space.
3. Rsync source with retries, SSH keepalives, partial-transfer recovery, delayed deletion, and production exclusions.
4. In staging, run `uv sync --frozen --no-dev --reinstall-package swimresults` and verify both console entry points import.

Staging excludes Git metadata, `.venv`, secrets, caches, tests, `.claude/` worktrees, and the entire local `results/` directory. Promotion preserves the server’s `results/` directory. `resources/standards.sqlite` is deployed because it is application source data.

### Offline promotion phase

1. Acquire a per-service remote `flock` to prevent overlapping deployments.
2. Stop `swimresults-web.service`.
3. Snapshot live source, systemd unit, and SQLite database into `~/backups/swimresults/<timestamp>/`.
4. Record row counts for every existing tenant table plus protected global account/club/audit tables.
5. Run every pending migration against the stopped live database.
6. Require the resulting schema version to equal the highest staged migration file.
7. Recheck protected tables. By default, ordinary tables must retain exact counts; roster tables may grow from migration-derived backfills but may not lose rows except through the explicitly coded, migration-specific reconciliation. Schema 1.10.0 may retire the empty obsolete `meet_events` relation; a populated removal still aborts. For reviewed migrations that intentionally change counts, the explicit override records before/after counts and skips count comparisons while retaining the other deployment checks.
8. Move recognized obsolete legacy databases into the protected backup when present.
9. Promote staged source with delete semantics while preserving the live `.venv`, secrets, results DB, and uploads.
10. Sync the locked production environment again, regenerate/reload the systemd unit, and start the service.
11. Require local/public health, club selection, FMC/RISE login routes, an authenticated owner Admin render, service status, and recent logs.

An error after the snapshot triggers the shell trap: stop the failed service, restore code/unit/database/legacy files, sync the previous environment, reload systemd, and start the prior release.

## Deployment configuration

| Variable | Default | Purpose |
| --- | --- | --- |
| `REMOTE_HOST` | Required | SSH host alias |
| `REMOTE_USER` | empty | Optional SSH user |
| `REMOTE_DIR` | `~/projects/swimresults` | Live project directory |
| `SERVICE_NAME` | `swimresults-web` | user service base name |
| `LOCAL_HEALTH_URL` | `http://127.0.0.1:5000/health` | remote loopback probe |
| `PUBLIC_HEALTH_URL` | Required | public probe |
| `SSH_CONNECT_TIMEOUT` | `10` | seconds |
| `RSYNC_TIMEOUT` | `90` | seconds |
| `RSYNC_RETRIES` | `3` | staging attempts |
| `REMOTE_MIN_FREE_KB` | `262144` | required staging free space |

The single optional positional argument overrides `REMOTE_DIR`.

## Validation and operations

```bash
systemctl --user --no-pager --full status swimresults-web.service
journalctl --user -u swimresults-web.service -n 100 --no-pager
journalctl --user -u swimresults-web.service -f

curl -fsS http://127.0.0.1:5000/health
curl -fsS https://www.example.invalid/health
curl -fsS http://127.0.0.1:5000/login >/dev/null
```

`/health` performs a read-only/query-only SQLite schema probe and returns only `{"status":"ok"}`. A process may still need deeper authenticated smoke checks; the deploy helper performs one owner Admin render.

The service journal receives INFO request records with scanner categories, warnings for audited probes and rate-limit breaches, and audit-write errors. Cloudflare Analytics can sample requests handled at the edge. Origin budgets operate on requests forwarded to Flask, so an edge ceiling must be set in Cloudflare to include cache hits and apex redirects. See the [origin policy](security.md#rate-limits).

Global owners can browse application changes and spreadsheet generation under **Admin → Activity**. Diagnostics at `/admin/diagnostics` shows runtime metrics, database summaries, recent flagged IPs, and retained audit and crash history. Existing routes and the metrics JSON contract remain available.

## Manual rollback

Every successful or failed deployment after snapshot creation reports its backup directory. Keep that path until public verification is complete.

Manual recovery outline:

1. Stop the web service (which owns import processing); stop any old separate import unit when rolling back across that older release.
2. Preserve the failed release for investigation.
3. Restore the backup's `code/` into the live project while preserving runtime data/secrets.
4. Restore the backed-up `swimresults.sqlite` with SQLite backup/atomic replacement semantics; remove stale WAL/SHM only as part of that controlled restore.
5. Restore the saved web/worker units and any archived legacy databases; remove the new worker unit when rolling back to pre-worker code.
6. Run `uv sync --frozen --no-dev --reinstall-package swimresults` from the restored source.
7. `systemctl --user daemon-reload` and start the services belonging to the restored release.
8. Re-run local/public health, login routes, authenticated Admin smoke, service status, and logs.

Do not run migrations from a newer failed release against the restored old code. Code, lockfile, unit, and database must be restored as one compatible set.

## Schema upgrades and integrated import processing

The current application requires schema **1.19.0** (compatibility ledger **43**). Upgrade a private database backup first, then use the offline migration procedure with both writers stopped. Schema 1.11.1 rejects cross-athlete or cross-meet result-source links and validates the complete migration ledger on startup. Schema 1.11.0 backfills the former manual-PB relationships into explicitly manual, club-owned unlinked result facts, verifies every value and ownership link, and drops the obsolete table. Schema 1.10.0 removed unused offered-event storage and made family-link expiry nullable; 1.8.0 introduced the integrated-processing support tables. The `+NNN` filename metadata preserves the integer ledger already stored by deployed databases. Local schema `1.7.0+029` was rehearsed on a temporary backup for the shared-fact cutover; the live database and production were not migrated during that API pass.

The installer writes only `swimresults-web.service`. Its server supervises one short-lived child process per import stage, using the same `--db` path, credentials and resource limits. The child exits after each parse/apply stage, returning its allocated memory to the OS. There is still only one systemd unit; its default control-group shutdown covers the child. The installer disables/removes the former imports unit if present. The deployment rollback retains the old unit only when restoring old code. No production installer has been run as part of this change.

For local development, start only the backend:

```bash
uv run serve-swimresults-web --db results/swimresults.sqlite --port 6321
```

Rehearse on a private SQLite backup before promotion. The `1.7.0+029` cutover intentionally removes physical tenant tables; `migration_inventory` reconciles their rows into shared storage and `legacy_archive` retains obsolete payloads. A missing legacy table without a matching inventory is a deployment failure. The helper snapshots all non-internal data tables and stops both writers before backup/migration. It restores matching code, database and service units on failure.

The supported launcher is `serve-swimresults-web`; constructing a Flask app for tests does not start background work. A database lock prevents competing processors. Normal server shutdown waits for the current stage; forced termination leaves a recoverable lease. Transient processing-loop errors are logged and retried. `/health` probes the database/web process; the submission API reports processor heartbeat freshness. The debug reloader starts processing only in its serving child. Long parsing remains indeterminate.

Standards are copied into the result database during cutover. `--standards <reference.sqlite>` deliberately refreshes them offline; restart the web process afterward to clear caches. Normal requests perform no persistent DDL. New-club provisioning creates the Archive row in shared tables.

Reload browser pages after promotion. Open pages check the current build before asynchronous mutations and prompt a reload if their assets are stale. File submission uses multipart `/club/<slug>/api/v1/meet-results/submissions` and returns JSON HTTP 202. Old JSON and upload POST routes are removed; the browser must use the same release. See [API V1](api-v1.md). Existing upload pages retain their `/upload/…` URLs and private `results/hy3_uploads/<namespace>/` directory/environment settings.

Idle runtime: the backend waits on a per-database event after draining work, persists heartbeat at 20-second intervals, and performs a read-only safety poll every 60 seconds. API commands signal the event after commit. External processes rely on the safety poll. No idle child processes are started.

Schema `1.12.0+035` adds empty club-owned standards collection/table storage; it does not change existing-table row counts or shared reference cuts. Apply it offline with the usual migration command before restarting the new application. The strict deployment row-count audit remains applicable without `--allow-intended-data-changes`.

Schema `1.13.0+036` merges existing club preferences for Illinois youth Regional/Age Group references into one collection. It keeps the collection enabled if either component remains enabled (including an untouched default), and removed only when both components were removed. This intentionally reduces `club_standard_sets` counts where both preferences existed; use the reviewed `--allow-intended-data-changes` deployment option for that upgrade. Reference cuts, athlete/result facts, and meet counts remain unchanged. The migration adds copy provenance and backfills opaque meet page IDs, with a trigger for all future meet producers. Apply offline before restarting the new application.

## Backup scope and one-time cleanup

Forward migrations upgrade supported older databases to the current schema. Inverse migrations cannot recover discarded data or replace a compatible source release. The deployment helper therefore retains matching source, database and service units for rollback, while preserving uploads and secrets outside source promotion. Database-only backups would require reproducible retained source releases and separate upload retention; this change does not alter that backup contract.


Schema 1.14.0 (`+037`) adds club branding and invitation storage. Apply offline before restarting the new source release (`uv sync`, then `uv run swimresults-migrate`). It preserves existing-table counts, so the strict default deployment audit remains appropriate; no intended-data-change exemption is needed for this migration. Pillow validates and normalizes logo uploads. This settings change does not itself deploy or synchronize the checkout.

Schema 1.15.0 (`+038`) introduces preset theme keys and personal account settings. Apply offline before starting this source release. Existing-table counts stay unchanged: branding values convert to named themes, account rows gain defaulted profile/security fields, and a new hashed email-change token table is added. Keep the strict deployment audit. Deploy the matching source with the normal strict audit.

Schema 1.15.1 (`+039`) must apply offline with the next source deployment. It adds the linked-meet lookup index and updates only FMC planned meet 11 when its old title/date and exact linked Red White Blue participation evidence still match. It changes the title and revision timestamp, preserving all row counts and leaving imported provenance, facts, entries and other clubs untouched. Use the normal strict audit, with no intended-data-change override or standards refresh. A private October 13 production snapshot was rehearsed from ledger 38 to 39: exactly one meet changed, 44 other table fingerprints stayed identical, integrity/foreign keys passed, and a second migration applied zero changes. Group Times and a generated 24-tab workbook showed the corrected title throughout. The matching source release must contain migration 39 and its linked-meet components in Git before deployment; the default deploy applies the pending migration offline, then restarts that source release. The local database is migrated to ledger 39 with integrity/FK checks and all 45 existing table counts preserved.


Schema 1.16.0 (`+040`) must be applied offline with both writers stopped before starting the matching release. It adds one global standards-state row, nine invalidation triggers and the swimmer-source lookup index without changing any pre-existing table count or standards value. Use the normal strict deploy audit; no intended-data-change override or reference refresh is needed. Rehearse on a private backup first. New-club provisioning does not reset this state. Compiled standards are bounded and local to each worker, but every request checks the durable epoch so committed edits are observed across workers immediately. Stop and restart every worker for database restore/replacement, including in-place restoration: backups contain the UUID and epoch, and restoring them can repeat a previously cached identity. Restore the matching database/source release together when rolling back across ledger 40. See architecture for transaction and cache boundaries.

### Birthday worker and age migration

Schema `1.17.0+041` follows the pending ledger-40 migration. Rehearse it on a private backup with `uv run python scripts/benchmark_age_projections.py --database /private/backup.sqlite --preflight --output /private/age-preflight.json`. This verifies exact untouched-table fingerprints, athlete identity fields, foreign keys, and every backfilled assignment. The October 17 workspace backup added 1,193 assignment rows and two completion markers; existing-table row counts and historical facts were unchanged. These counts describe this backup, not production.

Use the existing stopped-writer deployment procedure. The migration intentionally changes current numeric-age values and adds the two age tables; the default strict row-count audit remains enabled because existing-table counts do not change. If another reviewed migration in the deployment intentionally changes existing-table counts, use the documented `--allow-intended-data-changes` procedure for that migration. Do not bypass schema, foreign-key, backup/rollback or smoke checks.

The server owns the birthday worker independently of import stages. Startup catch-up completes before `READY=1`; the worker targets 05:00 UTC daily (fixed UTC−05:00 midnight in both winter and summer), retries failures with 2–60 second bounded backoff, and records failures in diagnostics. Stop closes both managed workers. Normal requests never apply birthday updates or schema changes. No production migration or restart was performed for issue #61.

## Standards season-version migration

Apply `1.18.0+042` offline with application writers stopped, then restart all workers on the matching source. It adds season-bound columns, the revision ledger, range index and integrity triggers. Preflight rejects existing competing applied copies of the same series; resolve the ambiguous application settings before retrying. Existing-table row counts and old column values remain unchanged; new revision rows preserve full baseline snapshots. Use the normal strict deployment audit, without `--allow-intended-data-changes` or a standards refresh. Rehearse atomic rollback, unchanged facts/reference values, exact baseline cuts, foreign keys and integrity on a private backup before deployment. Deleting a club standard now retains its revision records; ordinary result reads do not load those snapshots. Roll back the complete database backup and source together across ledger 42.

See the [season-version migration and timing audit](audits/standards-season-versions-2026-11-07.md) for the private-backup rehearsal and server cache limits.

### Shared standards applicability (ledger 43)

Apply `1.19.0+043` offline with writers stopped. It adds global reference season columns, backfills their declared ranges, and preserves every existing row and old column value. Use the normal strict row-count audit; no intended-data-change override is needed. Deploy the matching standards seed/archive and source together. Rehearse failure rollback, unchanged cut/result values, integrity and idempotency. Restore the full backup with its matching source to roll back.

## Public demo artifact

The demo is optional and requires no database migration. Build with the same source release as the app, in an offline build environment with `uv sync --extra dev`, using `uv run python scripts/demo/build.py --output results/demo-export`. This takes a few minutes and uses temporary SQLite databases and generated HY3 files; only public assets survive. BeautifulSoup is an existing development dependency, not a new production dependency. The web service never runs the exporter.

Publish only the generated `demo/` directory to a dedicated, service-readable artifact directory outside private uploads and application storage. For example, place it under `/srv/swimresults-demo/releases/<release>/demo`, set `SWIMRESULTS_DEMO_DIR=/srv/swimresults-demo/current/demo` in the private service environment, and point `current` at a fully copied release before restarting the service. Do not commit the roughly 80 MB raw export, scratch databases or generated meet files. The app starts normally without this configuration; a missing `index.html` hides the demo action/tour and returns a plain 404 at `/demo/`.

Each export puts its complete asset graph under `assets/<bundle-hash>/`: styles, scripts, the data manifest, JSON, fonts, icons and sample HY3 files. The hash covers canonical file contents, names, the index and the rewriter; HTML references, CSS URLs, icon URLs and adapter-built data/download URLs all point to that same bundle. Rebuild older exports before publishing this format. Every served asset is `public, max-age=31536000, immutable`; unversioned asset URLs return 404. The exporter precompresses text, including JSON, JavaScript, CSS, SVG and HY3, with deterministic gzip siblings. Flask negotiates gzip with `Vary: Accept-Encoding`, separate ETags, conditional GET and identity range responses. Only `/demo/` revalidates (`no-cache, max-age=0`). The JSON corpus is roughly 3 MB gzipped; views fetch only their selected data.

Publish the new index and its complete bundle atomically. Retain previously published `assets/<bundle-hash>/` directories in replacement artifacts (merge the old `assets/` tree before switching `current`) so open tabs and cached indexes can finish loading their original bundle. Never overwrite a published bundle. Route `/demo/` through the app so its security headers and path checks apply. Do not enable directory browsing or expose the export’s parent directory.

Cloudflare may use a cache rule (URI path starts with `/demo/assets/`, eligible for cache, edge TTL from the origin `Cache-Control`) for `/demo/assets/*`: valid assets are public and fingerprinted, and Cloudflare does not cache `.json` without a rule. Create it with the access described under [Cloudflare Tunnel](#cloudflare-tunnel). Keep `/demo/` revalidated, or purge that page on every publish. Never edge-cache `/`, `/login`, `/club/*` or `/api/*`; bypass caching there and preserve the application's private response policies.

To refresh the homepage screenshots, run the app locally with an export configured, then `uv run python scripts/demo/capture.py --origin http://127.0.0.1:5000`. Captures update `static/home/shots/`; review them with the source release. No standalone preview server or static homepage remains.
