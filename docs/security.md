# Security model

The [V1 API contract](api-v1.md) requires JSON commands, CSRF, refreshed authorization and idempotency keys; uploads use multipart. Meet edits and review confirmation also require revisions. All V1 errors carry the same JSON envelope and request ID. Removed endpoints have no compatibility adapters.

This document records the current code-level security model and deliberate trade-offs. It is not a substitute for host/TLS patching or production secret management.

## Crawler policy

The root `robots.txt`, served publicly at `/robots.txt`, allows named search/indexing crawlers (including separate AI search crawlers), Internet Archive's `archive.org_bot`, and ArchiveTeam's `ArchiveBot`. It explicitly disallows known AI-training crawlers and bulk training datasets, including `Google-Extended`, `Applebot-Extended`, and Common Crawl's `CCBot`; all unrecognized agents are disallowed by default. New search or archive crawlers require an explicit allowlist entry. Google-Extended also controls some Gemini grounding uses, so that opt-out extends beyond training without blocking Google Search.

These are voluntary crawler instructions, not request blocking, authentication, or a guarantee against downstream training on indexed or archived copies. Protected club data still requires authorization; crawler permissions do not grant access.

## Trust boundaries

- Cloudflare terminates public TLS. Its tunnel reaches loopback-bound Waitress on the deployment host.
- The application, its secret key, writable SQLite database, and retained upload directory share one host trust boundary.
- Club coaches are authenticated editors with optional feature/data restrictions.
- Families possess bearer links and receive a narrowly scoped read-only session.
- Global owners are trusted operators who can configure clubs and inspect diagnostics/audit data.
- Imported HY3/MDB/ZIP and roster CSV/XLSX files are untrusted input.

## Authentication and authorization

### Roles

`coach_accounts.role` is one of:

- `coach` — tenant-bound access controlled by `scope_can_view`, `scope_can_share`, `scope_can_upload`, `scope_can_manage_meets`, and optional gender/age group.
- `admin` — club coach access plus `/club/<slug>/manage` account approval/removal/role/scope operations.
- `owner` — club-admin capability plus the global `/admin/` console, club CRUD, Diagnostics, and owner-only Archive restore/history actions.

An email-verified but inactive account can authenticate with forced read-only coach scope. Approval activates its assigned permissions. Protected requests refresh database-backed coach/owner rows; deletion, demotion, deactivation, and scope changes therefore take effect without waiting for the seven-day session expiry.

Bootstrap owner credentials come from `mylogin.txt` or `SWIMRESULTS_ADMIN_EMAIL` + `SWIMRESULTS_ADMIN_PASSWORD_HASH`. File-backed owner membership is also rechecked on protected requests. Passwords are Werkzeug scrypt hashes. Auth inputs are bounded to 254-character email and 128-character password; signup/reset require at least eight characters.

### Central endpoint policy

`src/swimresults/access/web.py:enforce_authentication` is the single authorization chokepoint. It distinguishes:

- public endpoints (homepage/auth/token activation/health/static/demo/robots/logout);
- global owner endpoints;
- club manager endpoints;
- owner-only Archive endpoints;
- coach-only share/import/dashboard endpoints;
- feature-scoped coach endpoints;
- family Results versus Group Times endpoint sets.

Tenant endpoints require an explicit `/club/<slug>/...` URL. Bare tenant APIs fail closed. Coach sessions are bound to `tenant_slug`; family sessions are bound to both tenant and live share-link row.

When adding or renaming an endpoint, update the appropriate sets and extend `tests/test_routes_auth_matrix.py`.

Single and bulk roster removal use the same server-derived gender/championship-age rule. The service acquires `BEGIN IMMEDIATE` before reading membership and profile scope, validates every requested member, and rolls back the entire operation for a missing or forbidden member. It deletes current membership only; identities, results, other rosters and grants remain intact. CSRF and refreshed feature capability remain HTTP obligations.

Registered query filters use normalized `AccessContext` restrictions once at the query boundary. Detail still checks object gender/age, family Group Times still enforces its allowed season, and entry commands retain their own scope checks. Browser search only filters already-authorized data and never grants access.

Meet-entry reads apply live coach gender and meet-date age restrictions before loading coach entries or linked results. Exact imported-meet/source pairs and authorized local swimmer IDs enter the club-scoped views, retaining transfer-grant checks and neutral transfer provenance. Birth dates remain internal. Single-meet saves replace only the scoped roster. Inline changes validate each swimmer and event against its live scoped meet sheet. Any linked, unavailable or cancelled meet rejects the whole batch. CSRF, family write denial and private/no-store entry responses remain enforced.

Relay queries retain live coach gender/age overrides and family denial at the query boundary. The repository selects the exact current roster and championship-age context before history, then reads only those local swimmer IDs through scoped result/participation views. Identity alone grants no history; transfers require explicit grants, and their origin paths stay private. Winner decoration queries scoped meet/source keys only. Private/no-store responses expose neither internal birth dates nor source keys; no result cache is introduced.

Group Times All is an empty gender filter, not an authorization override. The query boundary and export handler still replace it with the effective coach/family gender when restricted; per-swimmer gender is presentation metadata within the authorized roster.

Workbook/grouped CSV exports intersect explicit requested groups with live coach scope before history loading and rendering. Absent group tokens retain all permitted tabs; supplied malformed/disallowed selections with no authorized tabs return 400 rather than broadening to all groups. Format, course-season availability and filter validation precede loading. CSRF remains required, and family sessions remain barred from export POSTs by the central endpoint policy. Exact-age output restrictions retain the existing same-standards-band participation context for blank meet rows.

Manual PB writes are coach/admin-only JSON commands. The service revalidates exact selected-roster membership, course-season availability, coach gender/age scope, event shape, and positive time inside the tenant-scoped connection. Family sessions are read-only and cannot replay the command; successful writes require both CSRF and a principal-scoped idempotency key. The resulting `origin='manual'` fact has no meet/source linkage and exactly one owning `result_sources` row keyed to the current club/swimmer. Manual facts cannot enter transfer grants, import evidence, source deletion, or another club's scoped `results` projection.

## Sessions and cookies

Flask's signed cookie session is configured with:

```text
HttpOnly = true
SameSite = Lax
Secure = true in normal operation
Coach/owner permanent lifetime = 7 days
Parent lifetime = live share-link expiry/revocation
```

Production startup aborts when it cannot obtain a non-default `SWIMRESULTS_SECRET_KEY` from the environment or line 4 of `mylogin.txt`. `SWIMRESULTS_LOCAL_DEV=1` allows the known local secret and insecure cookies; `SWIMRESULTS_INSECURE_COOKIES=1` is another development-only opt-out.

Parent cookies remain signature-verified but do not inherit the coach seven-day signature-age limit. Their browser expiry follows the live link expiry; links without expiry use a rolling 400-day cookie, renewed on non-static requests. Every protected request still checks the tenant-owned link for expiry, revocation and current scope, and invalid links clear the parent session. Browser cookie removal or retention limits can still require reopening a link. Coach/admin family previews retain their normal account lifetime. No session table or schema change is needed.

Changing the secret invalidates all signed sessions. Keep the secret out of source control and logs.

## CSRF and request validation

The session CSRF token is rendered in `<meta name="swimresults-csrf-token">`. `static/lib.js` exposes it as `window.SwimContext.csrfToken`. `src/swimresults/shared/web_security.is_valid_csrf_request()` accepts the token from:

- form field `csrf_token`;
- `X-CSRF-Token` header;
- JSON object field `csrf_token`.

State-changing domain routes call this validator or a local wrapper before mutation. Malformed non-object JSON is rejected instead of being treated as a dictionary.

The rendered page carries a source-derived build ID. Browser JavaScript checks `/health` immediately before mutations and sends `X-Swimresults-Build`; same-origin asynchronous mutations from older pages receive `409 client_outdated` before domain code runs. A reload notice also appears when a response identifies a newer build. Normal forms and independent API clients continue to use the existing CSRF and authorization rules.

Open-redirect targets use `is_safe_next_path()`: the value must start with `/` and must not start with `//`.

## Family Access bearer links

Share activation is `/club/<slug>/share/access/<token>`. The database lookup uses SHA-256 `token_hash`; activation rejects missing, expired, or revoked rows. A nullable expiry is the canonical non-expiring state. Anonymous visitors receive a permanent restricted family session; authenticated coach/admin previews retain their identity but use effective family permissions. `family_preview` stores the club and link ID, never the bearer token. The access chokepoint refreshes the original account and live link, applies scope to pages/queries, hides write controls, and denies writes. CSRF-protected POST `/share/preview/return` removes preview state and restores the original coach/admin view, including after link revocation.

Supported scopes:

- `results_page` — Individual Times, swimmer detail/analysis, standards, help; optional gender/age filter.
- `spreadsheet_all` — read-only Group Times app.
- `spreadsheet_group` — one season, gender, and age group.

Family sessions cannot issue non-GET requests or open coach-only endpoints. Each protected request reloads the share-link row, so revocation/expiry takes effect immediately.

Intentional trade-off: new share rows store `token_plaintext` as well as the hash so an authorized coach can retrieve the live URL later. Anyone with read access to the application database can therefore use unrevoked share links. The database already lives on the same host trust boundary as the session secret; operators must treat its backups as sensitive. Revoke/recreate to rotate a link.

## Verification and password-reset tokens

Signup verification and password reset use random URL-safe tokens whose SHA-256 hashes are stored in global token tables.

- Verification: club-bound, one-time, 24-hour expiry, 30 GETs/hour per client IP. Verification enables read-only login and makes the account eligible for admin approval.
- Reset: club-bound, one-time, one-hour expiry. A new request invalidates older unused resets; success consumes all outstanding resets for the account. Requests return a generic response for unknown/ineligible email addresses.

Matched request paths are logged as Flask route templates. Fallback redaction replaces token values under `share/access`, `verify-email`, `reset-password`, `confirm-email-change`, and `invite`.

## Rate limits

Ordinary requests share a one-minute budget across routes, including unmatched paths:

| Requests | Per minute | Key |
| --- | ---: | --- |
| Signed out or without a verified session for the request | 90 | Client IP |
| Verified family access, including an active family preview | 240 | Share link and client IP |
| Verified coach, club admin, or owner | 360 | Account |
| GET/HEAD for public files, including static assets, club logos, robots.txt, and demo assets | 1200 | Client IP |

GET/HEAD for the login, owner login, signup, and password recovery pages bypass the ordinary budgets. Their submissions remain governed by the existing action-specific limits so a full anonymous budget cannot block an otherwise permitted sign-in. Loopback GET/HEAD health checks are exempt. Public health checks use the ordinary budget. The visible owner Diagnostics page polls at most once every two seconds and stops polling when hidden.

Scanner paths use a separate per-IP budget of 30 requests in a rolling five-minute window. The matcher covers environment files, version-control and container metadata, credentials, keys, backups, and common probes for platforms the app does not run. A breach blocks further matched paths for five minutes. New breaches after cooldown escalate to 30 minutes, then two hours. The strike count resets after 24 hours without a new breach. A request rejected during cooldown does not extend it. Ordinary pages and assets remain available on their own budgets. New limit responses are HTTP 429 with a `Retry-After` header and are not cacheable.

Flask-Limiter retains the independent client-IP limits for these actions:

| Action | Default |
| --- | --- |
| Coach or owner login POST | 10/minute |
| Signup POST | 5/hour |
| Email verification GET | 30/hour |
| Password reset request POST | 5/hour |
| Reset-token GET/POST | 20/hour |
| Share activation GET | 20/minute |
| Meet-file upload POST | 30/hour |
| JSON HY3 re-import POST | 60/hour |

The current single Waitress process keeps its limits and scanner cooldowns in memory. A restart clears them. Requests Cloudflare serves directly from cache bypass the origin budgets. Any Cloudflare rate ceiling is configured at the edge, where it can count those requests as well.

By default the rate limiter/audit log uses the socket peer. `SWIMRESULTS_TRUST_PROXY_HEADERS=1` trusts the rightmost `X-Forwarded-For` value only in the intended one-proxy topology. Waitress refuses trusted-proxy mode on a non-loopback bind and clears untrusted forwarded headers.

Direct Cloudflare Tunnel mode uses loopback Waitress and disables standard forwarded-header trust. It checks the configured host and one valid `CF-Connecting-IP` address before routing public traffic. Only loopback GET/HEAD requests to `/health` can omit the Cloudflare header. See the [cutover procedure](hosting.md#direct-cloudflare-tunnel-cutover).

## Security headers and CSP

`src/swimresults/runtime/factory.py` sets defense-in-depth headers even if Caddy also sets them:

- `X-Content-Type-Options: nosniff`
- `X-Frame-Options: DENY`
- `Referrer-Policy: no-referrer`
- `Permissions-Policy` disabling unused device/browser capabilities
- `Strict-Transport-Security: max-age=31536000; includeSubDomains` when secure cookies are enabled
- `Content-Security-Policy`

Current CSP:

```text
default-src 'self'
script-src 'self' 'unsafe-eval'
style-src 'self' 'unsafe-inline'
font-src 'self' data:
img-src 'self' data:
connect-src 'self'
frame-ancestors 'none'
base-uri 'self'
form-action 'self'
object-src 'none'
```

Inline JavaScript and `onclick=`-style handlers are blocked. The pinned local Alpine script build requires `'unsafe-eval'` for expressions; this increases the impact of a script-injection bug. Moving to Alpine's CSP build would permit removing it but requires an explicit expression-compatibility migration. Inline styles are currently permitted; application UI should still prefer classes, while transactional email intentionally uses inline CSS.

Browser acceptance must capture `securitypolicyviolation` and JavaScript page errors under these actual response headers, including dynamic navigation into saved review. Assert usable controls and visible layout as well as the absence of violations; a clean console alone does not establish working UX.

## Upload and parser boundaries

### Request and storage limits

- Selected payload: 100 MB by default and at most 100 MB; Flask and Waitress allow only a 2 MB multipart-envelope margin above it.
- Batch: 100 meet files by default and at most 100, including extracted files inside ZIP archives.
- Upload intake: each meet-file request is paced at no more than 5 MB/s by the WSGI input wrapper, including clients that bypass browser validation.
- Retained per club: 2,000 files and 512 MB by default.
- Upload directories: mode `0700`; retained files: mode `0600`; service `UMask=0077`.
- Saved names are flattened, timestamped, randomized, and stored under the active stable namespace.
- Symlinks are ignored/rejected and partial failed batches are rolled back.

### ZIP validation

- At most 100 archive entries.
- No encryption, symlinks, traversal/absolute paths, nested ZIPs, mixed HY3/MDB content, or unsupported compression.
- At most 100 extracted meet files.
- HY3 member limit 16 MB; MDB member limit 64 MB; combined expanded meet data limit 100 MB.
- Unsafe compression ratios are rejected.
- Meet Manager backup ZIPs must contain exactly one MDB; supported metadata recognizes MM6–MM8.

The archive is streamed member-by-member to newly created private files; archive paths are never used as output paths.

### MDB parser

The pure-Python parser opens at most a 64 MB Access database and caps parsed table rows at 100,000. It requires bounded Meet, Team, Athlete, Event, and Entry fields and does not persist contacts. Only individual entries/results are normalized; relay and split data are outside the supported import.

### HY3 parser/API

The multipart `/club/<slug>/api/v1/meet-results/submissions` route accepts HY3/MDB/ZIP files into the current namespace upload directory. It retains existing upload/ZIP limits and requires CSRF and an idempotency key. Client-selected server paths are not accepted. D1 raw records and birth dates remain restricted storage, not public API fields.

External or multi-team imports auto-select only retained aliases, exact USA Swimming ID matches, or one exact roster-name match. Fuzzy candidates remain for human review. Confirmed match/ignore decisions are tenant-scoped.

### Roster files

Roster CSV/XLSX parsing caps data at 10,000 rows. XLSX validation caps 1,000 archive entries and 32 MB expanded data and rejects encryption/unsafe compression. Strict season imports require First Name, Last Name, DOB, Gender, and USA Swimming ID.

## Audit, diagnostics, and errors

The app logs requests at INFO with a request ID, method, route template, response status, and duration. Unmatched paths use a fixed placeholder. Scan matches log the category and use a placeholder for any matched route. Scanner probes and rate-limit breaches generate a backend warning and a best-effort security audit row with the resolved IP and, for probes, the category. Further requests rejected during a scanner cooldown or an exhausted ordinary window only generate the INFO request record. Diagnostics summarizes retained security audit events for the past 24 hours, including previously recorded environment file probes.

Activity is global-owner-only. It covers committed application changes, import milestones and outcomes, and successful spreadsheet generation. Replaying an idempotent command does not create a second action. Routine visits, polling, internal bookkeeping, migrations, and writes made directly to SQLite are outside Activity coverage. Diagnostics retains access to existing audit and crash history.

Audit insertion uses a separate short-lived SQLite connection with a bounded lock wait. The action can succeed if the audit write fails. The backend emits `audit_log_failed` with the action and exception type. Audit rows are pruned to the configured retention during insertion. Activity and Diagnostics load retained rows in pages of 50. Rows carry safe metadata and may include a bounded traceback. Request bodies, query strings, and credentials stay out of request records.

Unhandled API errors return a generic JSON error plus request ID. HTML errors render controlled 404/413/500 templates. `/health` opens only the application DB in SQLite read-only/query-only mode and returns `{"status":"ok"}`; it does not disclose schema or row counts.

## Known trade-offs and follow-up

- `'unsafe-eval'` remains in CSP for the current Alpine build.
- Share-link plaintext is recoverable from the database for coach UX.
- Rate limiting is in-memory/single-process rather than a shared external store.
- `/logout` accepts GET as well as POST for simple session termination; new data mutations should not copy this exception.
- Audit rows may contain administrator email/IP/user-agent and exception tracebacks; access and backups must remain owner/private.
- Upload/import is local-file workflow only; there is no remote URL ingestion or scheduled external sync.

## Production verification

```bash
curl -sI https://www.example.invalid/ \
  | grep -iE "strict-transport|content-security|permissions-policy|x-frame|x-content|referrer-policy|set-cookie"

curl -fsS https://www.example.invalid/health
```

The app should expose the listed headers, secure/HttpOnly/SameSite cookies after session creation, and only `{"status":"ok"}` from health.

## Query and import boundaries after cleanup

The legacy tenant data GET endpoints are replaced by the registry-driven query gateway. `access.web.enforce_authentication` still refreshes sessions and validates explicit tenant routing; `access/context.py` supplies shared session predicates. `src/swimresults/api/access.py` derives effective capabilities and restrictions; `src/swimresults/api/dispatcher.py` validates transport parameters; `src/swimresults/api/query_service.py` checks family compatibility, intersects filters and redacts restricted identity/token fields. Errors are bounded and responses private/no-store, except authenticated standards references (private/no-cache with ETag revalidation). See [query-api.md](query-api.md) for generated declarations.

Persisted import review snapshots, normalized artifacts, remembered decisions, and source-result evidence are sensitive club-private data, available through the upload permission boundary, not static files or generic status JSON. Completed snapshots work after source removal and are disabled/read-only. A CSRF-protected reopen action may reuse the retained artifact and choices for decision-only postprocessing; parser changes still require explicit reprocessing and a retained source. Failed application transactions retain no partial feature rows; a separate failure record contains safe copy, not exception internals.

The global restart endpoint is owner-only and requires CSRF, exact typed confirmation, and current-password reauthentication. The endpoint accepts no executable target or unit name. Production injects a one-shot callback only when installed as the managed service; it sends `SIGTERM` only to the current PID, after the response is scheduled, and relies on that unit's fixed `Restart=always` policy. Local/debug apps expose no restart capability.

`/club/<slug>/meets/orphan-results` is owner-only and read-only; unmatched provenance is a review candidate, never sufficient authorization for automatic deletion. Meet-delete confirmation includes affected result/entry counts. Mutation remains POST + CSRF, with source-aware deletion and bounded audit counts.


## Shared facts, durable jobs and transfers

Registered query reads and the explicitly audited meet list/detail API reads use a request-local read-only namespace. All scoped views remain installed, including roster tables; no missing-alias fallback can broaden scope. Mutation triggers are omitted and SQLite `query_only` is enabled after TEMP setup, so mistaken writes fail without a writable retry. The server-owned route policy runs before authentication opens the shared request connection; GET activation/admin routes retain the writable default. Every connection checks the live migration ledger and non-retired club, and every protected request still refreshes account revisions and family-link expiry/revocation. Only immutable release migration expectations are retained across connections.

Schema 29 scopes ordinary repository views by server-resolved numeric club ID. Canonical athlete identity alone does not grant result visibility: a club needs its own source or an explicit `result_grants` row. Transfer projections replace origin source paths with neutral references. Global fact access is confined to control/owner repositories; SQLite does not provide native row-level security.

Jobs, artifacts, decisions and archived legacy payloads are private database data. Status queries expose only job IDs, safe filenames, lifecycle dates and bounded user-facing failures. Confirmation persists the actual reviewer identity. Cancellation invalidates a lease token; a late parser cannot publish. Application and completion commit together. The worker processes already authorized durable commands and does not accept client-selected server paths or parser code.

Only system owners can preview/apply transfers; POST requires CSRF. History policy is explicit and grants only the result snapshot visible at transfer time, never future results. Club retirement retains referenced facts while removing routing/accounts. Global email lookup is rate-limited and CSRF-protected; selecting an email/club never authenticates the user.

Club standards pages and commands share the central Manage permission (club admin or owner). Coaches without Manage privileges and families cannot create, edit, apply, or delete collections. JSON commands require CSRF, a principal-scoped idempotency key, and the current integer revision for existing collections; stale writes return 409. Standard IDs resolve only through the numeric club-scoped views. Table scopes, achievement names, event keys, time syntax and positive time bounds are validated in the service, including on reads of stale custom tables. Appearance accepts only six-digit hexadecimal color or null (no override) and actual boolean bold/italic/underline flags; arbitrary CSS, font, URLs and unknown styling keys reject the entire command. The browser color helper checks the hex shape again before generating styles. User labels are escaped in HTML/SVG and protected against spreadsheet formulas by the existing export helpers.

Copy-source resolution and revision checks run within the same club-scoped transaction as the new collection and activation changes. Opaque standard/meet IDs are presentation identities, not bearer permissions; every lookup still enforces club ownership and account capabilities. Old numeric meet page bookmarks redirect only after club-scoped lookup.

## Invited accounts and branding

Club managers send/cancel invitations through club-specific POST routes protected by CSRF and the manager endpoint set. An invitation is bound to its club and email, valid for seven days, stored as a SHA-256 hash, and consumed only by successful password-confirmed account creation. Acceptance atomically creates a verified active coach with full scopes and no admin role; it never changes an existing account. Ordinary signup retains email-domain and approval checks. Sending failure invalidates the link; provider acceptance is recorded separately from delivery. Invite acceptance POST is limited to 5/hour per client IP. Audit paths redact tokens.

Branding writes require manager access and CSRF. Saved revisions reject stale changes. Logos are limited to PNG/JPEG/WebP, 1 MB and 2048 pixels per dimension; Pillow decodes and re-encodes a PNG up to 256 pixels without original metadata. Club logos are public identity assets at `/club/<slug>/branding/logo`, served with PNG MIME and content ETags. Accent values must come from the named shared palette; CSS is derived from the canonical typed branding model. No arbitrary CSS or SVG uploads are accepted.


## Personal account and club settings

Account settings are coach/owner endpoints outside result-view scopes; verified read-only coaches can update themselves. Family sessions/previews cannot open or mutate them. Self identity comes from the refreshed session and the current club, never a submitted account ID. Name changes require CSRF. Email/password changes require CSRF, current-password verification, and an atomic credential revision check; mutation requests are limited to five/hour.

New emails accept any domain. The requested address is immutable in a hashed, club/account-bound, one-time 24-hour link. GET previews confirmation; CSRF-protected POST consumes it. Replaced/cancelled/failed requests, changed credentials, revoked accounts, duplicate emails and expiry reject confirmation. Password and email changes increment account credential revision, invalidating other signed sessions and outstanding reset/change tokens. The successful password-changing session receives the new revision. Confirmation requires sign-in at the new address. Existing role/permissions remain unchanged. Legacy sessions start at revision zero and cannot bypass a subsequent credential change.

Server-managed bootstrap credentials remain an independent owner login. Stable bootstrap identity preserves its materialized account and never overwrites a personal password/email. Club codes/signup domains require manager permission, shared validation, CSRF, and stale-update checks; editing signup domains never revokes existing memberships or restricts personal email changes. Themes accept only canonical preset keys; no arbitrary CSS enters the shell.

Public static assets bypass authenticated-session refresh and cookie renewal, including family previews. Build-versioned `/static/` responses are public/immutable; unversioned or stale-version URLs retain revalidation. Page/API authentication, credential revision checks and private data cache policies are unchanged. Page-specific scripts are loaded from same-origin static URLs before Alpine initialization, using the existing CSP.

## API envelope trust and public-row limits

Envelope trust is a private Python response attribute, never a client header. Recursive public serialization excludes private subtrees before counting the query row budget. Conditional references still resolve live account/family access and public data before returning 304; only public data determines the ETag, and request metadata is never reused.

Standards season corrections and revisions are club-owned. Existing CSRF, role, idempotency and optimistic-revision checks apply to saves, range changes, splits, application toggles and deletes. SQLite also rejects overlapping enabled siblings and mutation/deletion of revision snapshots. History survives collection deletion and is never read by ordinary result endpoints. Shared published cuts and immutable swim facts are not rewritten by a club correction.

Standards collection ownership is exposed as global or club scope. The same season bounds apply to both. Club mutations reject global names, cuts and bounds even when submitted through an application command or with a forged scope; club-owned application/hide preferences remain mutable.

## Public demo

`/demo/` is a public static endpoint, including for authenticated and family-preview sessions. It bypasses authentication refresh, never opens the results database, and neither sets nor renews the session cookie. Its HTML has an empty CSRF token, no account controls or club links. The adapter rejects mutations and resolves virtual demo reads exclusively to exported JSON; it makes no club/API requests. Sample uploads replay prebuilt imports, never accept user files. The exporter omits scratch source-file URLs while preserving published standards provenance. Meets and Group Times storage keys use the `/demo` club prefix; the adapter assigns demo-only keyboard hint and replay keys without changing production component behavior. Real club storage and sessions remain intact.

Only the configured export's index and allowed public asset types are served. Dot segments, backslashes, hidden files, private file types, direct gzip siblings and resolved paths/symlinks outside the export are rejected. Missing exports and assets return a plain 404 without rendering tenant context. The app's unchanged CSP and security headers apply to all demo responses. Only public assets inside a fingerprinted demo bundle receive public immutable caching; private API responses retain their existing cache policy. See [publication and compression](hosting.md#public-demo-artifact).
