# Multi-Club Sign-Up System — Design

Last updated: 2026-04-18

> Historical design snapshot: this file captures the original multi-club proposal and migration strategy. Some "Current state" notes below are point-in-time (as of 2026-04-18) and not a source of truth for current production behavior.

---

## Goal

Let arbitrary swim coaches sign up with their email, verify it, and start managing their own club's data — without the project owner manually creating accounts. Each club's data stays isolated from every other club's.

Current state: single tenant (FMC only), coach credentials baked into env vars (`COACH_LOGIN_EMAIL`, `COACH_LOGIN_PASSWORD_HASH`). There is no signup, no coach registry, no club concept.

---

## What was built now (groundwork)

To make the later work smaller, the following is **already in place** as of 2026-04-18:

- `app/tenants.py` — `Tenant` dataclass + `TenantRegistry` + host→slug resolution.
- `infra/request_db.py` — `get_results_db()` / `get_hy3_db()` that cache connections on Flask `g` and close them at request teardown, scoped to the current tenant.
- `register_db_teardown(app)` registered in the factory.
- `app.config["TENANT_REGISTRY"]` holds the registry; `CONNECT_RESULTS_DB` / `CONNECT_HY3_DB` are the connector functions.
- Every route/registrar now uses the g-cached helpers instead of opening its own connection.

Every DB access path is already tenant-aware. Today there is exactly one tenant (`default`), pointing at the existing `results/fmc_swimcloud.sqlite` / `results/hy3_swimmers.sqlite`. Switching to multi-club means adding tenants to the registry, wiring a real resolver, and building the signup flow — the query code doesn't change.

---

## Architecture decisions

### 1) Data isolation: one SQLite file per club

**Decision**: Each club gets its own set of SQLite files:

```
data/
├── fmc/
│   ├── results.sqlite
│   ├── hy3.sqlite
│   └── standards.sqlite
├── rise/
│   └── …
└── registry.sqlite      # master: coaches, clubs, signup tokens, sessions
```

**Why this over a single multi-tenant DB with `club_id` columns**:

- Matches the existing `docs/hosting.md` pattern and the current deployment mental model.
- Strong isolation — a bug in one club's query can't leak rows from another.
- SQLite's single-writer model scales per-file, not per-instance, so independent writes across clubs don't contend.
- Backup / restore / export / delete is per-club — simpler privacy story and simpler ops.
- No tenant_id column pollution and no risk of "forgot the `WHERE club_id = ?` clause" bugs.
- The `standards.sqlite` is read-only reference data. A shared read-only copy in the repo works; each club can opt to override.

**Trade-off**: More SQLite files to manage and back up. At >1000 clubs this would be a problem. At <100 clubs (the realistic ceiling), this is fine. If we outgrow it, we can shard or migrate.

### 2) Routing: subdomain per club

**Decision**: Resolve the tenant from the request host.

- Production: `fmc.example.invalid` → slug `fmc`, `rise.example.invalid` → slug `rise`.
- The app frontend for signup lives on the apex `example.invalid` or `www.example.invalid` → slug `_signup` (or whatever we name the signup tenant).
- Already wired: `app/tenants.py:slug_from_host()` extracts the first DNS label; unrecognized hosts fall back to the default tenant.
- Local dev: `localhost` / `127.0.0.1` resolves to `default`. Optionally honor an `X-Swimresults-Tenant` header for testing alternate tenants, gated to debug mode only.

**Why not path prefix (`/clubs/fmc/...`)**: Forces every URL to carry the club, which bloats links coaches share with parents and confuses relative asset URLs. Subdomains are clean, and Caddy already handles TLS per host.

### 3) Registry DB: master database for coaches & clubs

**Decision**: Introduce `data/registry.sqlite` with the following tables. None of the per-club DBs reference the registry; the registry is the only place where cross-club identity lives.

```sql
CREATE TABLE coaches (
    coach_id        INTEGER PRIMARY KEY AUTOINCREMENT,
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    full_name       TEXT,
    email_verified_at TEXT,
    created_at      TEXT NOT NULL,
    last_login_at   TEXT
);

CREATE TABLE clubs (
    club_id         INTEGER PRIMARY KEY AUTOINCREMENT,
    slug            TEXT NOT NULL UNIQUE,       -- used as subdomain
    display_name    TEXT NOT NULL,
    owner_coach_id  INTEGER NOT NULL REFERENCES coaches(coach_id),
    data_dir        TEXT NOT NULL,              -- e.g. "data/fmc"
    created_at      TEXT NOT NULL,
    archived_at     TEXT
);

CREATE TABLE coach_clubs (
    coach_id        INTEGER NOT NULL REFERENCES coaches(coach_id),
    club_id         INTEGER NOT NULL REFERENCES clubs(club_id),
    role            TEXT NOT NULL,              -- "owner" | "coach"
    created_at      TEXT NOT NULL,
    PRIMARY KEY (coach_id, club_id)
);

CREATE TABLE signup_tokens (
    token_hash      TEXT PRIMARY KEY,
    email           TEXT NOT NULL,
    purpose         TEXT NOT NULL,              -- "verify_email" | "reset_password" | "invite"
    expires_at      TEXT NOT NULL,
    consumed_at     TEXT,
    created_at      TEXT NOT NULL
);
```

The registry is loaded once at app boot to populate the `TenantRegistry`. Admin actions (creating/archiving a club) invalidate the registry and reload. For a sub-1000-club installation, this is cheaper than querying per-request.

### 4) Email verification: Resend

**Recommendation**: [Resend](https://resend.com/). Reasons:

- Modern REST API, Python client is one import.
- Pay-as-you-go, no monthly minimum.
- Handles SPF/DKIM signup via a verified sending domain.
- Generous free tier during early growth (3k emails/mo).

Alternatives considered: Postmark (strong reputation, higher cost), AWS SES (cheapest at scale, more setup for reputation), SendGrid (avoid — noisy deliverability, deprecated SDK).

**What the app needs**: a single `send_email(to, subject, body)` abstraction behind an interface so swapping providers later is a one-file change. Config via `RESEND_API_KEY` env var + `FROM_EMAIL`.

### 5) Auth flow

Coaches authenticate against the registry. After login, they pick (or auto-land on) a club they own. That club's slug drives the subdomain the browser lands on — everything after that is per-tenant as it is today.

```
┌──────────────────┐     ┌──────────────────┐     ┌──────────────────┐
│ www.example.com  │     │ fmc.example.com  │     │ rise.example.com │
│  (apex / signup) │     │  (FMC tenant)    │     │  (RISE tenant)   │
├──────────────────┤     ├──────────────────┤     ├──────────────────┤
│ /signup          │     │ /login           │     │ /login           │
│ /signup/verify   │     │ /spreadsheet     │     │ /spreadsheet     │
│ /login           │     │ /api/swimmers    │     │ /api/swimmers    │
│ (redirect to     │     │ (reads/writes    │     │ (reads/writes    │
│ owned club after │     │  data/fmc/*.db)  │     │  data/rise/*.db) │
│  login)          │     │                  │     │                  │
└──────────────────┘     └──────────────────┘     └──────────────────┘
           │                         │                         │
           └─────────────────────────┼─────────────────────────┘
                                     ▼
                          ┌──────────────────┐
                          │ data/registry.db │
                          │ coaches          │
                          │ clubs            │
                          │ coach_clubs      │
                          │ signup_tokens    │
                          └──────────────────┘
```

Parent share links stay per-club (stored in each club's `results.sqlite:share_links`). Parents never touch the registry — they land directly on the club subdomain.

### 6) Session cookies

Coach sessions set on the apex domain (`Domain=.example.invalid`) so the same coach session is visible on every tenant subdomain they legitimately have access to. Parent sessions stay on the specific tenant subdomain (host-only cookie). This is a one-line change in `app/factory.py` / `configure_runtime_app`.

---

## Phased implementation plan

### Phase A — Registry + login (1–2 days)

**Deliverables**:

- `data/registry.sqlite` schema + migrations (`migrations/registry/*.sql`).
- `registry/` domain module (models, repository, service) mirroring `auth/` layout.
- Boot-time: read all `clubs` rows into `TenantRegistry`.
- `POST /login` on apex verifies against `coaches`, sets session, redirects to the coach's primary club subdomain.
- Retain existing env-var fallback for the single-tenant dev path — gate it behind `SWIMRESULTS_DEV_COACH=1`.

**Non-goals**: signup, email, multi-club coaches.

### Phase B — Signup with email verification (2–3 days)

**Deliverables**:

- Resend integration in a new `email/` module. Single `send_email()` entry point.
- `/signup` form — takes email, password, club name, desired subdomain slug.
- `/signup/verify?token=…` consumes the token, creates `coaches`, `clubs`, `coach_clubs`, bootstraps `data/<slug>/` with fresh SQLite files via the existing migrations.
- Rate-limit signup (per-IP + per-email).
- Slug validation (allow `[a-z0-9][a-z0-9-]{1,31}`, blocked list: `www`, `api`, `admin`, `app`, `_signup`, `static`, `health`).

**Non-goals**: password reset, coach invites, club transfer.

### Phase C — DNS & infra (1 day)

- Wildcard DNS: `*.example.invalid` → server IP.
- Wildcard Caddy: `*.example.invalid { reverse_proxy 127.0.0.1:5000 }`, relying on Caddy's on-demand TLS (allowlist of slugs from the registry via `ask` endpoint).
- Single app instance serves all tenants; the systemd unit we already hardened is what's running.

### Phase D — Password reset + coach invites (2 days)

- `/reset-password` → email token → new password.
- `/club/invite` → coach email → token → join existing club as secondary coach.
- Uses the same `signup_tokens` table with different `purpose`.

### Phase E — Admin UI for club owner (stretch, 1–2 days)

- List clubs I own/coach, switch between them, archive, rename, transfer ownership.

---

## What needs user input before building

1. **Domain strategy**: Is `example.invalid` the production apex, or something else? Wildcard DNS at which registrar?
2. **Email provider**: OK with Resend, or preference for another?
3. **From address**: e.g. `noreply@example.invalid`? Needs DNS records.
4. **Signup gating**: open to anyone with an email, or require an invite code for launch?
5. **Abuse mitigation ceiling**: how many signups per day is OK before we should add CAPTCHA?
6. **Billing**: free for all clubs indefinitely, or plan for pricing tiers later? (Affects whether we need a `subscription_tier` column now.)

---

## Things deliberately left out of v1

- **Cross-club coach**: one person coaching two clubs. Schema supports it (`coach_clubs` is M:N), but the UI only shows the primary club in v1.
- **Club deletion**: archive only. Hard delete is a manual ops task (rm the `data/<slug>/` directory + registry row).
- **SSO / social login**: email+password only.
- **Audit log**: not tracked. Add later if compliance demands.
- **Per-tenant standards customization**: shared read-only `standards.sqlite` for all clubs in v1. If a club needs different standards, we revisit.
- **Custom domains** (e.g. `times.someclub.org` CNAME'd to us): defer; requires per-tenant TLS and more care than wildcard.

---

## Risks & open technical questions

- **SQLite WAL across many files**: each club opens its own DB on first request. With 100+ clubs and low traffic, most connections sit idle — but we're still paying file-descriptor cost. Mitigation: keep the g-cached per-request pattern (we already do this; connections don't persist across requests).
- **Tenant hot-load**: when a coach creates a new club mid-run, the registry needs to refresh without a restart. Plan: `registry.refresh()` method called after signup commits.
- **Boot cost with many clubs**: the current `connect_results_db_fn` runs migrations + `ensure_standards_db` every time. That's fine per-request but *very* slow if we eager-initialize all clubs at boot. Plan: lazy-init — a club's DB is only created/migrated the first time a request touches it.
- **Cookie scoping**: `Domain=.example.invalid` leaks the session to *every* subdomain, including any future public ones. If we add a public marketing subdomain, make sure the cookie path scope is right.

---

## Migration path for the existing FMC data

The current `results/fmc_swimcloud.sqlite` is a Phase-A migration target:

1. Add the `fmc` club row to the registry.
2. Symlink or move `results/fmc_swimcloud.sqlite` to `data/fmc/results.sqlite` (atomic move; no data transformation).
3. Same for `results/hy3_swimmers.sqlite` → `data/fmc/hy3.sqlite`.
4. Default tenant in `create_app()` becomes `fmc` instead of `default`. Local dev still works because the registry has exactly one club.
5. The existing coach in env vars becomes the owner of the `fmc` club — we migrate those creds into the `coaches` table on first boot (detected via env-var presence), then the env vars can be unset.

No user-facing change; no data transformation; reversible by restoring the old files.
