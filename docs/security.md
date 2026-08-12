# Security Audit Notes

Last updated: 2026-08-01

## Scope

This document summarizes a defensive security review of example.invalid and the codebase in this repository, plus the remediation status of each item.

## Good (still applies)

- One shared CSRF validator protects form, header, and JSON state-changing requests.
- Session/role checks are centralized in `before_request`, with parent scope restrictions applied to endpoints.
- Parent access is constrained by scoped permissions (results-only vs spreadsheet scopes).
- Coach-only endpoints are explicitly denied for parent sessions; club-management endpoints require a club admin or owner, and global `/admin/*` endpoints require an owner.
- Club data exports require an admin or owner session, a tenant-scoped URL, and a valid CSRF token.
- Meet planning has its own coach scope; meet changes, swimmer-group creation/membership, group assignment, and attendance changes remain CSRF-protected and tenant-scoped.
- Club creation, club identity changes, guarded deletion, diagnostics, and audit-log access are owner-only. The primary club cannot be deleted.
- Audit metadata excludes password/token/CSRF/authorization/cookie fields and never stores request bodies. Matched request and audit paths store Flask route templates rather than concrete bearer-token or identifier values.
- Open redirect handling for `next` uses path-only validation (must start with `/` and not `//`).
- Share links are looked up by SHA-256 token hash and include expiry/revocation checks.
- Sensitive public/import routes are rate limited by resolved client IP: login `10/minute`, signup `5/hour`, email verification `30/hour`, password-reset requests `5/hour`, reset-token views/submissions `20/hour`, share access `20/minute`, HY3 upload `30/hour`, and HY3 API import `60/hour`.
- TLS certificate is valid and TLS 1.2/1.3 are available (legacy TLS 1.0/1.1 disabled).

## Fixed in 2026-04-26

| Issue | Status | Where |
| --- | --- | --- |
| `SWIMRESULTS_SECRET_KEY` had insecure hardcoded fallback | **Fixed** | `infra/bootstrap.py` aborts at boot if the key is missing/default and `SWIMRESULTS_LOCAL_DEV` is not set. Production fallback reads line 4 of `mylogin.txt`. |
| `SESSION_COOKIE_SECURE = False` always | **Fixed** | Now defaults `True`. Local dev opt-out via `SWIMRESULTS_LOCAL_DEV=1` or `SWIMRESULTS_INSECURE_COOKIES=1`. |
| Fallback `example@example.com / 1234` env login | **Removed** | The whole `verify_coach_credentials` env path is gone. All coach login is DB-backed. |
| Self-service signup created active accounts | **Fixed** | `coach_accounts.is_active` defaults to `0`. After email verification, new signups receive read-only access until an admin approves full permissions. |
| Plaintext share tokens persisted in DB | **Trade-off, intentional (2026-05-04)** | The `token_plaintext` column is now populated at creation so coaches can re-fetch the URL from `/club/<slug>/share-links` instead of revoke-and-recreate. `token_hash` is still the lookup key, expiry/revocation still apply. Anyone with read access to the SQLite file can read live share tokens — acceptable for this app's threat model since the file is on the same trust boundary as the secret key. |
| Missing HSTS / CSP / Permissions-Policy | **Fixed (defense in depth)** | Headers set both at the app level (`app/factory.py:_register_security_headers`) and at the edge (`/etc/caddy/Caddyfile` on deploy-host). |
| Alpine.js requires `'unsafe-eval'` | **Fixed** | `script-src` includes `'unsafe-eval'`. Without it the entire reactive UI silently fails. The cost: any script-injection bug can also `new Function()`. Mitigated by `default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`. Switching to Alpine's CSP build (`cdn-csp.min.js`) would let us drop `'unsafe-eval'` if/when we're willing to constrain expression syntax. |

## Auth model

Three roles live in `coach_accounts.role`:

- **coach** — tenant-scoped UI access. Cannot manage other accounts.
- **admin** — coach access plus `/club/<slug>/manage` (approve/deny coach signups, set per-coach scope flags).
- **owner** — club-admin capabilities across clubs plus the global `/admin/` console, club configuration, and Diagnostics.

Bootstrap owner credentials live in `mylogin.txt` (or `SWIMRESULTS_ADMIN_EMAIL` + `SWIMRESULTS_ADMIN_PASSWORD_HASH`). The first time that identity signs in, a `coach_accounts` row with `role='owner'` is materialized so the same identity is referenceable from the UI.

`coach_accounts` is a global control table, not a tenant-prefixed alias. Club account operations filter it by `club_slug`. Swimmer/results/HY3/share-link data remain isolated in tenant-prefixed tables, and a public club slug can change without changing the stable data namespace.

## Verification checklist (current state)

- [x] Response headers include `Strict-Transport-Security`, `Content-Security-Policy`, `Permissions-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- [x] `Set-Cookie` includes `HttpOnly`, `Secure`, `SameSite=Lax`.
- [x] Startup aborts if `SWIMRESULTS_SECRET_KEY` is missing/default and `SWIMRESULTS_LOCAL_DEV` is not set.
- [x] No env-based coach login; only DB-backed authentication.
- [x] Login/signup/admin-login reject malformed or oversized credentials before database or password-hash work (254-character email maximum, 128-character password maximum; signup requires at least 8 characters).
- [x] Email-verified signups can authenticate with read-only scope; club-admin approval grants sharing, upload, and other assigned permissions.
- [x] Unverified signups are excluded from admin approval queues, and the approval endpoint rejects an unverified account even when called directly.
- [x] Password resets use a random hashed, club-bound, one-time token that expires after one hour. Requests use a generic response for unknown/unverified accounts, and reset-token paths are redacted in logs.
- [x] Share tokens are stored alongside their hash so coaches can retrieve the URL again — intentional UX choice; see trade-off note above.
- [x] `/admin/*` endpoints require a refreshed global owner session; `/club/<slug>/manage` requires an admin or owner role for that club.
- [x] Club deletion is owner-only, POST-only, CSRF-protected, requires an exact club-name confirmation, refuses the primary club, and removes account verification/reset tokens before deleting coach accounts. Tenant meet/HY3 data is intentionally retained for recovery.
- [x] `/club/<slug>/manage/export` is POST-only, admin/owner-only, tenant-scoped, CSRF-protected, marked `private, no-store`, and neutralizes spreadsheet-formula prefixes in exported text.
- [x] Major mutations and unhandled request exceptions write structured audit rows with timestamp, request ID, actor, club, IP, action, and safe metadata.
- [x] Matched request/audit paths use Flask route templates, so bearer tokens and concrete path identifiers are not persisted in logs.
- [x] Audit logs are retained for 90 days by default (`SWIMRESULTS_AUDIT_RETENTION_DAYS`) and diagnostics are owner-only.
- [x] Tenant APIs require an explicit `/club/<slug>/...` URL; frontend requests use the club prefix rendered into the current tab, preventing cross-tab tenant drift.
- [x] A coach visiting GET routes under another club is treated as unauthenticated/forbidden for that tenant without losing the valid session for the original club.
- [x] Persistent tenant data exists only in `club_<namespace>__*` tables; migration 018 refuses to drop any populated bare tenant table.
- [x] HY3 API imports require CSRF and can only resolve `.hy3` filenames inside the current club's stable upload namespace; client-selected output paths are rejected. HY3 tables share the single application database and remain tenant-prefixed.
- [x] Meet Manager uploads accept direct Jet MDB files or backup ZIPs containing exactly one MDB. Archive traversal, links, encryption, nesting, mixed formats, expansion bombs, and oversized members are rejected before private storage; a read-only pure-Python parser extracts only bounded Meet, Team, Athlete, Event, and Entry data, and contact fields are never normalized or persisted.
- [x] HY3 upload/import batches default to at most 20 files (API filenames must be unique); upload POSTs are limited to 30/hour and API re-imports to 60/hour per resolved client IP.
- [x] Each club's retained HY3 source files default to 2,000 files and 512 MB total. Tenant/root upload directories are mode `0700`, files are mode `0600`, symlinks are ignored/rejected, and partial file-save batches are rolled back.
- [x] HY3 ZIP uploads are inspected before expansion and never extracted by archive path. They are limited to 100 entries, 20 HY3 members, 16 MB per member, and 64 MB expanded HY3 data; encrypted entries, symlinks, nested ZIPs, unsupported compression, and suspicious compression ratios are rejected.
- [x] External/school HY3 files preselect only retained matches, matching USA Swimming IDs, or one exact roster-name match. Fuzzy suggestions remain unselected; match/ignore decisions are retained inside the club namespace, and birth dates remain in the restricted identity table rather than result payloads.
- [x] Import history stores source hashes for duplicate warnings and outcome counts without storing uploaded file contents in audit metadata.
- [x] Coach and owner sessions are refreshed from the account table on protected requests, so deletion, demotion, and scope changes take effect immediately.
- [x] Email verification is bound to the club in the URL, performs an unexpired/unconsumed read-only lookup before starting its write transaction, and is limited to 30 GETs/hour per resolved client IP.
- [x] `/health` opens the application database with SQLite `mode=ro` plus `PRAGMA query_only=ON` and exposes no sizes, schema versions, or roster counts.
- [x] Request bodies default to 25 MB and oversized requests receive a controlled 413 response. Waitress enforces the same Flask body cap before application dispatch and limits request headers to 64 KB. Roster parsing also caps CSV/XLSX data at 10,000 rows; XLSX archives at 1,000 entries and 32 MB expanded data; and rejects encryption or unsafe compression ratios.
- [x] The systemd service uses `UMask=0077`; installation repairs sensitive config/login files, result databases, and the default upload tree to private owner-only permissions before restart.

## Open items / known trade-offs

- [ ] **`'unsafe-eval'` in CSP.** Required by current Alpine.js build. Tracked above; not a blocker for shipping.
- [ ] **Forwarded IP trust is deployment-sensitive.** Audit logging and rate limiting use the socket peer by default. Set `SWIMRESULTS_TRUST_PROXY_HEADERS=1`, or install with `--trust-proxy-headers`, only when Waitress is loopback-bound behind one trusted reverse proxy. Waitress clears forwarded headers from every other peer.
- [ ] **HY3 import is local-only.** No remote URL ingest or scheduled sync. The JSON import endpoint can only re-import a filename already inside the app-owned upload directory.

## How to verify in production

```bash
curl -sI https://www.example.invalid/ | grep -iE "strict-transport|content-security|permissions-policy|x-frame|x-content|referrer-policy|set-cookie"
```

Should show all six security headers and `Set-Cookie: ... Secure; HttpOnly; SameSite=Lax`.
