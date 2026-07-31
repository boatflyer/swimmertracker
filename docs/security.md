# Security Audit Notes

Last updated: 2026-07-31

## Scope

This document summarizes a defensive security review of example.invalid and the codebase in this repository, plus the remediation status of each item.

## Good (still applies)

- Auth routes enforce CSRF token checks on login/signup and sensitive POST actions.
- Session/role checks are centralized in `before_request`, with parent scope restrictions applied to endpoints.
- Parent access is constrained by scoped permissions (results-only vs spreadsheet scopes).
- Coach-only endpoints are explicitly denied for parent sessions; admin-only endpoints reject coach/parent sessions.
- Club data exports require an admin or owner session, a tenant-scoped URL, and a valid CSRF token.
- Club creation and club identity changes are owner-only; diagnostics and audit logs require an admin or owner session.
- Audit metadata excludes password/token/CSRF/authorization/cookie fields and never stores request bodies.
- Open redirect handling for `next` uses path-only validation (must start with `/` and not `//`).
- Share links are looked up by SHA-256 token hash and include expiry/revocation checks.
- Login and share access have rate-limit hooks (`10/minute` and `20/minute` defaults).
- TLS certificate is valid and TLS 1.2/1.3 are available (legacy TLS 1.0/1.1 disabled).

## Fixed in 2026-04-26

| Issue | Status | Where |
| --- | --- | --- |
| `SWIMRESULTS_SECRET_KEY` had insecure hardcoded fallback | **Fixed** | `infra/bootstrap.py` aborts at boot if the key is missing/default and `SWIMRESULTS_LOCAL_DEV` is not set. Production fallback reads line 4 of `mylogin.txt`. |
| `SESSION_COOKIE_SECURE = False` always | **Fixed** | Now defaults `True`. Local dev opt-out via `SWIMRESULTS_LOCAL_DEV=1` or `SWIMRESULTS_INSECURE_COOKIES=1`. |
| Fallback `example@example.com / 1234` env login | **Removed** | The whole `verify_coach_credentials` env path is gone. All coach login is DB-backed. |
| Self-service signup created active accounts | **Fixed** | `coach_accounts.is_active` defaults to `0`. New signups land inactive and need an admin to approve via `/club/<slug>/manage` or `/admin/`. |
| Plaintext share tokens persisted in DB | **Trade-off, intentional (2026-05-04)** | The `token_plaintext` column is now populated at creation so coaches can re-fetch the URL from `/club/<slug>/share-links` instead of revoke-and-recreate. `token_hash` is still the lookup key, expiry/revocation still apply. Anyone with read access to the SQLite file can read live share tokens — acceptable for this app's threat model since the file is on the same trust boundary as the secret key. |
| Missing HSTS / CSP / Permissions-Policy | **Fixed (defense in depth)** | Headers set both at the app level (`app/factory.py:_register_security_headers`) and at the edge (`/etc/caddy/Caddyfile` on deploy-host). |
| Alpine.js requires `'unsafe-eval'` | **Fixed** | `script-src` includes `'unsafe-eval'`. Without it the entire reactive UI silently fails. The cost: any script-injection bug can also `new Function()`. Mitigated by `default-src 'self'`, `frame-ancestors 'none'`, `object-src 'none'`. Switching to Alpine's CSP build (`cdn-csp.min.js`) would let us drop `'unsafe-eval'` if/when we're willing to constrain expression syntax. |

## Auth model

Three roles live in `coach_accounts.role`:

- **coach** — tenant-scoped UI access. Cannot manage other accounts.
- **admin** — coach access plus `/club/<slug>/manage` (approve/deny coach signups, set per-coach scope flags).
- **owner** — admin access plus `/admin/` (every club at once, including admin promotion/demotion).

Bootstrap owner credentials live in `mylogin.txt` (or `SWIMRESULTS_ADMIN_EMAIL` + `SWIMRESULTS_ADMIN_PASSWORD_HASH`). The first time that identity signs in, a `coach_accounts` row with `role='owner'` is materialized so the same identity is referenceable from the UI.

## Verification checklist (current state)

- [x] Response headers include `Strict-Transport-Security`, `Content-Security-Policy`, `Permissions-Policy`, `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`.
- [x] `Set-Cookie` includes `HttpOnly`, `Secure`, `SameSite=Lax`.
- [x] Startup aborts if `SWIMRESULTS_SECRET_KEY` is missing/default and `SWIMRESULTS_LOCAL_DEV` is not set.
- [x] No env-based coach login; only DB-backed authentication.
- [x] New coach signups cannot authenticate until approved.
- [x] Share tokens are stored alongside their hash so coaches can retrieve the URL again — intentional UX choice; see trade-off note above.
- [x] `/admin/*` endpoints require `auth_role='admin'`; `/club/<slug>/manage` requires admin or owner role on that club.
- [x] `/club/<slug>/manage/export` is POST-only, admin/owner-only, tenant-scoped, CSRF-protected, marked `private, no-store`, and neutralizes spreadsheet-formula prefixes in exported text.
- [x] Major mutations and unhandled request exceptions write structured audit rows with timestamp, request ID, actor, club, IP, action, and safe metadata.
- [x] Audit logs are retained for 90 days by default (`SWIMRESULTS_AUDIT_RETENTION_DAYS`) and diagnostics are not parent/coach accessible.

## Open items / known trade-offs

- [ ] **`'unsafe-eval'` in CSP.** Required by current Alpine.js build. Tracked above; not a blocker for shipping.
- [ ] **No password reset flow.** Coaches who forget their password need an admin to reset/recreate the row.
- [ ] **Forwarded IP trust is deployment-sensitive.** The audit log uses the socket peer by default. Set `SWIMRESULTS_TRUST_PROXY_HEADERS=1` only when the app is bound behind a trusted reverse proxy that overwrites `X-Forwarded-For`.
- [ ] **HY3 import is local-only.** No remote URL ingest, no scheduled sync — coaches must upload each meet's HY3 file manually.

## How to verify in production

```bash
curl -sI https://www.example.invalid/ | grep -iE "strict-transport|content-security|permissions-policy|x-frame|x-content|referrer-policy|set-cookie"
```

Should show all six security headers and `Set-Cookie: ... Secure; HttpOnly; SameSite=Lax`.
