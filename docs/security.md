# Security Audit Notes

Last updated: 2026-04-25

## Scope

This document summarizes a defensive security review from an external and code-level perspective for example.invalid and the local codebase in this repository.

## Good

- Auth routes enforce CSRF token checks on login/signup and sensitive POST actions.
- Session/role checks are centralized in `before_request`, with parent scope restrictions applied to endpoints.
- Parent access is constrained by scoped permissions (results-only vs spreadsheet scopes).
- Coach-only endpoints are explicitly denied for parent sessions.
- Open redirect handling for `next` uses path-only validation (must start with `/` and not `//`).
- Share links are looked up by SHA-256 token hash and include expiry/revocation checks.
- Login and share access have rate-limit hooks (`10/minute` and `20/minute` defaults).
- HTTP security headers observed externally include `X-Frame-Options: DENY`, `X-Content-Type-Options: nosniff`, and `Referrer-Policy: no-referrer`.
- TLS certificate is valid and TLS 1.2/1.3 are available (legacy TLS 1.0/1.1 appears disabled).

## Bad

- Critical: `SWIMRESULTS_SECRET_KEY` has an insecure hardcoded fallback (`swimresults-local-dev-secret`).
  - Risk: session forgery if this fallback is ever active outside local dev.
- High: `SESSION_COOKIE_SECURE` is set to `False` in runtime config.
  - Risk: weaker session protection if HTTP/proxy path is misconfigured.
- High: fallback coach credential path exists via default hash for password `1234`.
  - Risk: misconfiguration can leave a predictable credential path active.
- High: new coach signup creates active accounts immediately (`is_active` defaults to 1).
  - Risk: anyone with an allowed domain mailbox gets coach-level access without approval.
- Medium: share link plaintext tokens are stored in DB (`token_plaintext`).
  - Risk: DB-read insiders can reuse active parent links.
- Medium: missing HSTS response header.
  - Risk: weaker transport downgrade resistance on first contact.
- Medium: missing Content-Security-Policy header.
  - Risk: larger blast radius from any future XSS or third-party JS compromise.
- Medium: missing Permissions-Policy header.
  - Risk: unnecessary browser feature exposure.

## Easiest Paths To Insider-Level Access (Defender View)

Ranked by practical likelihood if misconfigured:

1. Forged session if default secret key is used.
2. Default/fallback coach credentials left enabled.
3. Self-service signup from allowed email domain (no approval gate).
4. Plaintext share token exposure through DB access.

## Priority Fix Plan

1. Require non-default `SWIMRESULTS_SECRET_KEY` for any non-local run; fail fast if missing or default.
2. Set `SESSION_COOKIE_SECURE=True` in production and enforce HTTPS with HSTS.
3. Remove fallback `1234` credential path in non-dev mode (prefer removing entirely).
4. Add coach account approval/invite flow; default new signups to inactive.
5. Stop persisting plaintext share tokens; store hash only after first display.
6. Add CSP (start in report-only mode), then enforce.
7. Add `Permissions-Policy` with a deny-by-default baseline.

## Verification Checklist

- Confirm response headers include: `Strict-Transport-Security`, `Content-Security-Policy`, `Permissions-Policy`.
- Confirm Set-Cookie includes: `HttpOnly`, `Secure`, `SameSite=Lax` or stricter.
- Confirm startup fails if `SWIMRESULTS_SECRET_KEY` is missing/default in non-local environments.
- Confirm startup fails if coach fallback credentials are not explicitly configured for production.
- Confirm new coach accounts cannot authenticate until approved.
- Confirm share tokens are not retrievable in plaintext after creation.
