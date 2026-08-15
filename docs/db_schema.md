# Database Schema

The website uses one writable SQLite database plus one read-mostly standards database:

| File | Purpose |
| --- | --- |
| `results/swimresults.sqlite` | All club, roster, result, HY3, import, meet, access-link, account, club, and audit data |
| `standards/standards.sqlite` | National and Illinois time standards |

## Multi-tenant tables

Every table in the **Swimmer-data**, **Share-link**, and **HY3** sections below has two runtime forms:

1. A **per-tenant table** named `club_<namespace>__<base_name>` (for example `club_fmc__swimmers` or `club_rise__results`) that stores the club's actual data.
2. A connection-local `temp.<base_name>` view plus `INSTEAD OF` triggers, installed by `infra/club_namespace.py`, that maps repository SQL to the selected tenant table.

There are no persistent bare tenant tables after migration 019.

The `coach_accounts`, account-token tables, `clubs`, and `audit_logs` tables are **global** (not per-tenant). Club rows keep an editable public slug separate from the stable namespace used by tenant-prefixed data tables.

## Schema version

Migrations live in `migrations/results/NNN_*.sql` and are applied only by the offline `swimresults-migrate` command. Application connections require the current version and never change schema.

```sql
CREATE TABLE schema_version (
    version INTEGER NOT NULL,
    applied_at TEXT NOT NULL
);
```

Current head is detected from the highest numbered file in `migrations/results/` (currently **25**). Fresh databases start from the version-16 base shape and apply every migration through the detected head. Existing databases from supported baseline version 17 through the version immediately before the detected head apply every pending migration in order.

| Version | Change |
| --- | --- |
| 017 | Current-schema baseline for fresh databases; schema definitions are centralized in `infra/schema.py` and `infra/club_namespace.py` |
| 018 | Verifies obsolete bare tenant tables are empty, then drops them while preserving all tenant-prefixed and global data |
| 019 | Removes any empty bare roster tables; materializes seasonal roster tables and the owner-only Archive for every known tenant |
| 020 | Splits roster identity into school year plus Short/Long Course, preserves configured memberships, and backfills historical rosters from results and planned-meet entries |

## Global administration tables

### `clubs`

The public `slug` may change without renaming data tables. `namespace_slug` is stable and is used for `club_<namespace_slug>__*` storage.

```sql
CREATE TABLE clubs (
    club_id               INTEGER PRIMARY KEY AUTOINCREMENT,
    slug                  TEXT NOT NULL UNIQUE,
    namespace_slug        TEXT NOT NULL UNIQUE,
    display_name          TEXT NOT NULL,
    team_codes            TEXT NOT NULL DEFAULT '',
    coach_email_domains   TEXT NOT NULL DEFAULT '',
    is_default            INTEGER NOT NULL DEFAULT 0,
    created_at            TEXT NOT NULL,
    updated_at            TEXT NOT NULL,
    created_by            TEXT NOT NULL
);
```

### `audit_logs`

One structured row per major action or unhandled request exception. Sensitive request bodies, credentials, and share tokens are not stored.

```sql
CREATE TABLE audit_logs (
    audit_log_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at       TEXT NOT NULL,
    level             TEXT NOT NULL,
    category          TEXT NOT NULL,
    action            TEXT NOT NULL,
    description       TEXT NOT NULL,
    club_slug         TEXT,
    actor_type        TEXT NOT NULL,
    actor_id          TEXT,
    actor_email       TEXT,
    ip_address        TEXT,
    user_agent        TEXT,
    request_id        TEXT,
    method            TEXT,
    path              TEXT,
    status_code       INTEGER,
    metadata_json     TEXT NOT NULL DEFAULT '{}',
    exception_type    TEXT,
    traceback_text    TEXT
);
```

## Swimmer-data tables

### `swimmers`

Master roster row, one per swimmer per club. USA Swimming IDs remain the strongest identity key. Current-season roster entry and regular roster imports require a USA Swimming ID and date of birth; HY3 ingestion may create an incomplete provisional profile until a coach reviews it.

```sql
CREATE TABLE swimmers (
    swimmer_id      INTEGER PRIMARY KEY,
    name            TEXT NOT NULL,
    gender          TEXT NOT NULL,
    hometown        TEXT,
    swimmer_age     INTEGER,
    roster_page     INTEGER NOT NULL,
    roster_url      TEXT NOT NULL,
    swimmer_url     TEXT NOT NULL,
    last_seen_at    TEXT NOT NULL,
    last_synced_at  TEXT,
    last_error      TEXT,
    usaswimming_id  TEXT
);
CREATE INDEX        idx_swimmers_gender_age
    ON swimmers (gender, swimmer_age, swimmer_id);
CREATE UNIQUE INDEX idx_swimmers_usaswimming_id
    ON swimmers (usaswimming_id) WHERE usaswimming_id IS NOT NULL;
```

### `team_rosters` and `team_roster_members`

Seasonal membership is separate from the durable swimmer identity. Each tenant can have one Short Course and one Long Course roster per school year, plus one system roster named `Archive`. SCY and SCM meets use the Short Course roster; LCM meets use the Long Course roster. Archive membership hides a swimmer from normal current-season coach, parent, meet-entry, spreadsheet, relay, analysis, export, and search surfaces without deleting the swimmer or related history. Historical roster pages retain their saved membership.

```sql
CREATE TABLE team_rosters (
    team_roster_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL, -- e.g. '2025-2026 Short Course'
    roster_kind    TEXT NOT NULL, -- 'seasonal' | 'archive'
    season_id      INTEGER,
    course_type    TEXT,          -- 'short' | 'long'
    owner_only     INTEGER NOT NULL DEFAULT 0,
    created_at     TEXT NOT NULL,
    created_by     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    updated_by     TEXT NOT NULL
);

CREATE TABLE team_roster_members (
    team_roster_id INTEGER NOT NULL,
    swimmer_id     INTEGER NOT NULL,
    eligibility_age INTEGER,
    added_at       TEXT NOT NULL,
    added_by       TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    updated_by     TEXT NOT NULL,
    PRIMARY KEY (team_roster_id, swimmer_id)
);
```

The dashboard season rolls over on August 1. HY3 and planned-meet `season_id` attribution continues to roll over on September 1. An unconfigured current season has no members until a coach uploads/copies a roster or a matching meet import supplies swimmers. Migration 021 records the swimmer's eligibility age with the membership and supplements historical result/entry evidence with retained single-course HY3 D1 records, including resolved swimmers who had no result row. Migrations 022–024 installed and reconciled FMC's official 2025-2026 Long Course workbook and its proven current copy. Migration 025 restores all eight workbook swimmers older than 18 to both provenance-approved rosters, for 284 total members, while leaving every unrelated historical roster unchanged.

### `swimmer_meets`

A row per (swimmer, meet) participation — used so the spreadsheet/relay views can list every meet a swimmer attended even before per-event rows exist.

```sql
CREATE TABLE swimmer_meets (
    swimmer_id  INTEGER NOT NULL,
    meet_id     INTEGER NOT NULL,
    meet_name   TEXT NOT NULL,
    meet_date   TEXT,
    meet_url    TEXT NOT NULL,
    source_url  TEXT NOT NULL,
    PRIMARY KEY (swimmer_id, meet_id)
);
```

### `results`

One row per recorded swim. The composite primary key tolerates re-imports of the same result source (same row → REPLACE).

```sql
CREATE TABLE results (
    swimmer_id        INTEGER NOT NULL,
    meet_id           INTEGER NOT NULL,
    season_id         INTEGER,
    swimmer_age       INTEGER,                       -- D1 age at meet time (post-bug-fix)
    event_age         TEXT,                          -- imported event eligibility, e.g. "11-12" or "0-109"
    event_id          TEXT NOT NULL,                 -- "{stroke}|{distance}|{course}|{num_legs}"
    event_name        TEXT NOT NULL,                 -- e.g. "100 FR"
    event_course      TEXT,                          -- "Y" / "L" / "M" / "S"
    event_distance    INTEGER,
    event_stroke      TEXT,                          -- 1=FR 2=BK 3=BR 4=FL 5=IM
    num_legs          INTEGER,
    round_name        TEXT,                          -- "Prelims" / "Finals" / "Swim-off"
    time_text         TEXT NOT NULL,                 -- "1:05.93"
    time_seconds      REAL,
    place_text        TEXT,
    improvement_text  TEXT,
    flags             TEXT,                          -- "PB", "DQ", etc.
    result_url        TEXT,
    source_url        TEXT NOT NULL,
    PRIMARY KEY (swimmer_id, meet_id, event_id, round_name, time_text, result_url)
);
CREATE INDEX idx_results_season_swimmer
    ON results (season_id, swimmer_id, event_course);
```

## Authentication tables

### `coach_accounts`

Global table. `role` decides what UI an approved sign-in unlocks. An inactive account may sign in only after email verification, and then receives a read-only session until approval.

```sql
CREATE TABLE coach_accounts (
    coach_account_id  INTEGER PRIMARY KEY AUTOINCREMENT,
    email             TEXT NOT NULL,
    club_slug         TEXT NOT NULL,
    password_hash     TEXT NOT NULL,
    created_at        TEXT NOT NULL,
    approved_at       TEXT,
    is_active         INTEGER NOT NULL DEFAULT 0,    -- 0 until an admin approves
    role              TEXT NOT NULL DEFAULT 'coach', -- 'coach' | 'admin' | 'owner'
    scope_can_view    INTEGER NOT NULL DEFAULT 1,
    scope_can_share   INTEGER NOT NULL DEFAULT 1,
    scope_can_upload  INTEGER NOT NULL DEFAULT 1,
    scope_can_manage_meets INTEGER NOT NULL DEFAULT 1,
    scope_gender      TEXT NOT NULL DEFAULT '',
    scope_age_group   TEXT NOT NULL DEFAULT '',
    email_verified_at TEXT,
    UNIQUE(email, club_slug)
);
CREATE INDEX idx_coach_accounts_club_email ON coach_accounts (club_slug, email);
CREATE INDEX idx_coach_accounts_role       ON coach_accounts (role);
```

Roles:

- **coach** — tenant-scoped UI access (results, spreadsheet, relays, upload, links). Cannot manage other accounts.
- **admin** — same as coach plus **club-level** admin (`/club/<slug>/manage`): approve / deny pending coach signups, set per-coach scope flags.
- **owner** — same as admin plus **global** admin (`/admin/`): manage every club's coaches, promote/demote admins, grant/revoke owner.

The bootstrap owner is sourced from `mylogin.txt` (or the `SWIMRESULTS_ADMIN_EMAIL`/`SWIMRESULTS_ADMIN_PASSWORD_HASH` env pair). On first admin login through that path, a `coach_accounts` row with `role='owner'` is materialized so the same identity exists in the DB and can be referenced from the admin UI.

## Import identity and meet-planning tables

These tables are tenant-scoped. `swimmer_identity_profiles` holds restricted structured identity fields, including birth date, separately from the public roster row. `swimmer_identity_aliases` remembers a reviewed match or “not our swimmer” decision for a stable source key. `import_runs` records duplicate hashes, outcome counts, failures, and the planned meet selected during import.

`planned_meets` stores preseason meet details without pretending the meet already has results. `planned_meet_events` stores an optional custom event program and display order; when it is empty, the full course catalog is available. `planned_meet_entries` stores a swimmer's entered events independently from later result rows. `planned_meet_result_links` connects one planned meet to the meet IDs and source files created by a later results import. `imported_meet_event_eligibility` stores the distinct low/high ages and gender allowed by the imported event program, including programs backfilled from retained HY3 and Meet Manager files.

### `coach_email_verifications`

Single-use signup verification tokens. The plaintext token appears only in the email; the database stores its SHA-256 hash. A pending signup appears in an admin's access-request queue only after `email_verified_at` is set.

### `coach_password_resets`

Single-use password-reset tokens. Creating a new reset removes any older unused reset for that account. A successful reset consumes every outstanding reset for the account.

```sql
CREATE TABLE coach_password_resets (
    reset_id            INTEGER PRIMARY KEY AUTOINCREMENT,
    coach_account_id    INTEGER NOT NULL,
    token_hash          TEXT UNIQUE NOT NULL,
    created_at          TEXT NOT NULL,
    expires_at          TEXT NOT NULL,
    consumed_at         TEXT,
    FOREIGN KEY (coach_account_id) REFERENCES coach_accounts(coach_account_id)
);
CREATE INDEX idx_coach_password_resets_account
    ON coach_password_resets (coach_account_id);
```

### `share_links`

Parent share-link tokens. `token_hash` is SHA-256 of the plaintext token (the lookup key on `/share/access/<token>`); `token_plaintext` is **populated at creation** so Family Access can re-display the URL on later visits. Trade-off: anyone with read access to the SQLite file can read live tokens — acceptable here since the file lives on the same host as the secret key. To rotate, revoke and recreate.

```sql
CREATE TABLE share_links (
    share_link_id      INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash         TEXT UNIQUE NOT NULL,
    token_plaintext    TEXT,                                 -- populated for new rows; legacy NULL rows show "URL not stored"
    label              TEXT NOT NULL,
    created_by         TEXT NOT NULL,
    created_at         TEXT NOT NULL,
    expires_at         TEXT NOT NULL,
    last_used_at       TEXT,
    share_scope        TEXT NOT NULL DEFAULT 'results_page', -- results_page | spreadsheet_all | spreadsheet_group
    allowed_season_id  INTEGER,
    allowed_gender     TEXT,
    allowed_age_group  TEXT,
    revoked_at         TEXT
);
CREATE INDEX idx_share_links_expires ON share_links (expires_at);
```

## HY3 ingest tables

### `hy3_imports`

Bookkeeping row per imported HY3 file.

```sql
CREATE TABLE hy3_imports (
    source_file  TEXT PRIMARY KEY,
    imported_at  TEXT NOT NULL,
    row_count    INTEGER NOT NULL
);
```

### `hy3_members`

Aggregated USA Swimming member profiles built across all HY3 imports. Keyed by `member_key` (a stable hash). `fmc_swimmer_id` links to the matching `swimmers.swimmer_id` row when the USA Swimming ID could be matched.

```sql
CREATE TABLE hy3_members (
    member_key        TEXT PRIMARY KEY,
    usaswimming_id    TEXT,
    fmc_swimmer_id    INTEGER,
    fmc_name          TEXT,
    gender            TEXT NOT NULL,
    last_name         TEXT NOT NULL,
    first_name        TEXT NOT NULL,
    preferred_name    TEXT NOT NULL,
    middle_initial    TEXT NOT NULL,
    dob               TEXT,
    latest_age        INTEGER,
    latest_team_code  TEXT NOT NULL,
    last_imported_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX idx_hy3_members_usaswimming_id
    ON hy3_members (usaswimming_id) WHERE usaswimming_id IS NOT NULL;
CREATE INDEX        idx_hy3_members_name
    ON hy3_members (last_name, first_name);
```

### `hy3_swimmer_records`

Raw per-D1-line records from each HY3 import. Replaced wholesale on every re-import of the same file (`DELETE WHERE source_file = ?`).

```sql
CREATE TABLE hy3_swimmer_records (
    source_file        TEXT NOT NULL,
    line_number        INTEGER NOT NULL,
    member_key         TEXT NOT NULL,
    usaswimming_id     TEXT,
    fmc_swimmer_id     INTEGER,
    hy3_member_number  TEXT NOT NULL,        -- 5-digit per-team ID on the D1 line
    gender             TEXT NOT NULL,
    last_name          TEXT NOT NULL,
    first_name         TEXT NOT NULL,
    preferred_name     TEXT NOT NULL,
    middle_initial     TEXT NOT NULL,
    age                INTEGER,
    dob                TEXT,
    team_code          TEXT NOT NULL,
    raw_record         TEXT NOT NULL,        -- original 130-char line
    imported_at        TEXT NOT NULL,
    PRIMARY KEY (source_file, line_number)
);
CREATE INDEX idx_hy3_swimmer_records_member_key     ON hy3_swimmer_records (member_key);
CREATE INDEX idx_hy3_swimmer_records_usaswimming_id ON hy3_swimmer_records (usaswimming_id);
CREATE INDEX idx_hy3_swimmer_records_name           ON hy3_swimmer_records (last_name, first_name);
```

## Per-tenant table mapping

To find a tenant's actual rows, prefix the table name with `club_<slug>__`:

| Base table | FMC table | RISE table |
| --- | --- | --- |
| `swimmers` | `club_fmc__swimmers` | `club_rise__swimmers` |
| `swimmer_meets` | `club_fmc__swimmer_meets` | `club_rise__swimmer_meets` |
| `results` | `club_fmc__results` | `club_rise__results` |
| `share_links` | `club_fmc__share_links` | `club_rise__share_links` |
| `hy3_imports` | `club_fmc__hy3_imports` | `club_rise__hy3_imports` |
| `hy3_members` | `club_fmc__hy3_members` | `club_rise__hy3_members` |
| `hy3_swimmer_records` | `club_fmc__hy3_swimmer_records` | `club_rise__hy3_swimmer_records` |
| `swimmer_identity_profiles` | `club_fmc__swimmer_identity_profiles` | `club_rise__swimmer_identity_profiles` |
| `swimmer_identity_aliases` | `club_fmc__swimmer_identity_aliases` | `club_rise__swimmer_identity_aliases` |
| `import_runs` | `club_fmc__import_runs` | `club_rise__import_runs` |
| `planned_meets` | `club_fmc__planned_meets` | `club_rise__planned_meets` |
| `planned_meet_events` | `club_fmc__planned_meet_events` | `club_rise__planned_meet_events` |
| `planned_meet_entries` | `club_fmc__planned_meet_entries` | `club_rise__planned_meet_entries` |
| `planned_meet_result_links` | `club_fmc__planned_meet_result_links` | `club_rise__planned_meet_result_links` |
| `imported_meet_event_eligibility` | `club_fmc__imported_meet_event_eligibility` | `club_rise__imported_meet_event_eligibility` |
| `team_rosters` | `club_fmc__team_rosters` | `club_rise__team_rosters` |
| `team_roster_members` | `club_fmc__team_roster_members` | `club_rise__team_roster_members` |

The tenant's per-tenant indexes follow the same prefix (e.g. `idx_fmc_results_season_swimmer_course`).

`coach_accounts`, `coach_email_verifications`, `coach_password_resets`, `clubs`, `audit_logs`, and `schema_version` are globally shared.
