# Database schema

Swimresults uses two SQLite databases:

| Database | Role |
| --- | --- |
| `results/swimresults.sqlite` | Writable control, tenant, roster, meet, result, auth, import, share, and audit data |
| `standards/standards.sqlite` | Read-mostly national and Illinois time standards |

The authoritative application schema is split between `infra/schema.py`, `infra/club_namespace.py`, and `migrations/results/`. This document is the human-readable map; update it when those sources change.

## Versioning and migration policy

`schema_version` records every applied migration. The application calculates its required head from the largest `NNN_*.sql` filename; the current repository head is **26**.

```sql
CREATE TABLE schema_version (
    version    INTEGER NOT NULL,
    applied_at TEXT NOT NULL
);
```

Only `uv run swimresults-migrate` may change schema. `connect_results_db()` rejects any database whose maximum version does not equal the detected head. Fresh version-0 databases and existing versions 17 through 25 are accepted migration inputs; older nonzero shapes are unsupported.

The SQL files are intentionally small for changes whose table materialization/backfill is implemented safely in Python:

| Version | Purpose |
| --- | --- |
| 017 | Current-schema baseline; canonical definitions moved into `infra/schema.py`/`infra/club_namespace.py` |
| 018 | Refuse populated legacy bare tenant tables, then remove empty bare tables |
| 019 | Materialize tenant seasonal roster tables and the system Archive |
| 020 | Split rosters by school year and Short/Long Course; backfill historical membership |
| 021 | Persist roster eligibility age and supplement membership from retained HY3 evidence |
| 022 | Preserve the official historical Long Course roster with a guarded data marker |
| 023 | Correct official eligibility by DOB/cutoff and exclude non-swimmer groups |
| 024 | Reconcile a provenance-proven copied roster without changing unrelated rosters |
| 025 | Restore official over-18 members only to proven affected rosters |
| 026 | Materialize/backfill imported meet event-age eligibility from retained HY3/MDB files |

`roster_data_migration_markers(marker_name, applied_at, status)` makes guarded data repairs idempotent. It is a global internal table, not a feature API.

## Tenant namespace model

Actual club data lives in persistent tables named:

```text
club_<namespace_slug>__<base_name>
```

For each request connection, `infra/club_namespace.py` creates `temp.<base_name>` views plus `INSTEAD OF INSERT/UPDATE/DELETE` triggers pointing to the selected club's persistent tables. Domain repositories therefore issue SQL against `swimmers`, `results`, `planned_meets`, and similar base names without interpolating a tenant identifier.

There are no persistent bare tenant tables in the supported schema. New tenant columns must be added to the matching `TableSpec.columns`; new tenant tables need a `TableSpec`, migration/materialization path, indexes, and cross-tenant tests.

The editable public `clubs.slug` and stable `clubs.namespace_slug` are deliberately separate. Renaming a public slug changes routes and account rows but does not rename or move stored club tables.

## Global control tables

### `clubs`

One row per configured club.

| Column | Meaning |
| --- | --- |
| `club_id` | Integer primary key |
| `slug` | Unique public route slug |
| `namespace_slug` | Unique stable data/upload namespace |
| `display_name` | User-visible club name |
| `team_codes` | Comma-separated accepted HY3/MDB team abbreviations |
| `coach_email_domains` | Comma-separated signup domains |
| `is_default` | Partial-unique primary-club flag |
| `created_at`, `updated_at`, `created_by` | Audit metadata |

### `coach_accounts`

Accounts are global rows scoped by `club_slug`; tenant account operations must always include that club filter.

| Column group | Meaning |
| --- | --- |
| `coach_account_id` | Integer primary key |
| `email`, `club_slug`, `password_hash` | Unique login identity within a club |
| `created_at`, `approved_at`, `email_verified_at` | Lifecycle timestamps |
| `is_active` | Approved/full-permission flag |
| `role` | `coach`, `admin`, or `owner` |
| `scope_can_view`, `scope_can_share`, `scope_can_upload`, `scope_can_manage_meets` | Coach feature permissions |
| `scope_gender`, `scope_age_group` | Optional data subset |

An email-verified but inactive account may sign in with forced read-only coach scope. Protected requests refresh the account row so deletion, demotion, and scope changes affect existing sessions immediately.

### `coach_email_verifications`

`verification_id`, `coach_account_id`, unique `token_hash`, `created_at`, `expires_at`, and `consumed_at`. Tokens are one-time, club-bound by lookup context, and expire after 24 hours.

### `coach_password_resets`

`reset_id`, `coach_account_id`, unique `token_hash`, `created_at`, `expires_at`, and `consumed_at`. Reset tokens are one-time and expire after one hour; a successful reset consumes all outstanding resets for that account.

### `audit_logs`

Structured owner-visible operational/audit history:

```text
audit_log_id, occurred_at, level, category, action, description,
club_slug, actor_type, actor_id, actor_email, ip_address, user_agent,
request_id, method, path, status_code, metadata_json,
exception_type, traceback_text
```

Audit metadata is filtered before insertion. Request bodies, credentials, bearer tokens, cookies, authorization headers, and CSRF values are not stored. Retention defaults to 90 days.

## Tenant tables

Every table in this section exists once per namespace and is accessed through a temporary base-name alias.

### Durable swimmer and result data

#### `swimmers`

One durable public-facing identity per swimmer:

```text
swimmer_id (PK), name, gender, hometown, swimmer_age,
roster_page, roster_url, swimmer_url,
last_seen_at, last_synced_at, last_error, usaswimming_id
```

`usaswimming_id` has a partial unique index when non-null. `last_error IS NULL` is the normal ready-profile condition. Historical results are not deleted when a swimmer leaves a current roster.

#### `swimmer_identity_profiles`

Restricted structured identity fields kept out of public result payloads:

```text
swimmer_id (PK), first_name, last_name, preferred_name, birth_date, updated_at
```

#### `swimmer_meets`

Participation summary keyed by `(swimmer_id, meet_id)`:

```text
swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
```

This supports meet lists even when a swimmer has no legal individual result row for an event.

#### `results`

One normalized individual swim/round:

```text
swimmer_id, meet_id, season_id, swimmer_age, event_age,
event_id, event_name, event_course, event_distance, event_stroke,
num_legs, round_name, time_text, time_seconds, place_text,
improvement_text, flags, result_url, source_url
```

Primary key:

```text
(swimmer_id, meet_id, event_id, round_name, time_text, result_url)
```

New imports use canonical courses `Y` (SCY), `S` (SCM), and `L` (LCM); readers still accept legacy `M` as SCM. `event_id` is built as stroke/distance/course/leg count. `event_age` preserves the source event's eligibility label; `swimmer_age` is the athlete's age at the imported meet.

### Seasonal rosters and Archive

#### `team_rosters`

```text
team_roster_id (PK), name,
roster_kind ('seasonal' | 'archive'),
season_id, course_type ('short' | 'long' | NULL), owner_only,
created_at, created_by, updated_at, updated_by
```

There is at most one seasonal row per `(season_id, course_type)` and one Archive row per tenant.

#### `team_roster_members`

```text
team_roster_id, swimmer_id, eligibility_age,
added_at, added_by, updated_at, updated_by
```

Primary key: `(team_roster_id, swimmer_id)`. `eligibility_age` freezes the relevant saved roster age so historical membership does not drift with today's date.

Archive membership hides a durable identity from active coach/parent/results/entry/relay/export surfaces while retaining profiles, results, aliases, and historical rosters.

### Identity resolution and import history

#### `swimmer_identity_aliases`

Reviewed source-to-swimmer decision:

```text
alias_id (PK), source_kind, source_key, decision,
swimmer_id, source_name, source_gender, source_birth_date,
source_team_code, created_at, created_by
```

`(source_kind, source_key)` is unique. `decision` is normally `match` or `ignore`.

#### `import_runs`

One import attempt/summary:

```text
import_run_id (PK), source_kind, source_file, source_hash,
meet_name, meet_start_date, mode, status, planned_meet_id,
swimmer_rows, matched_rows, created_profiles, excluded_rows,
results_written, error_message, created_at, created_by, completed_at
```

Hashes support duplicate warnings without storing file contents in audit metadata.

### Planned meets and entry programs

#### `planned_meets`

```text
planned_meet_id (PK), name, start_date, end_date, venue, course,
entry_deadline, notes, status, season_id,
created_at, created_by, updated_at
```

Planning data is independent from imported meet IDs/results.

#### `planned_meet_events`

```text
planned_meet_id, event_key, event_distance, event_stroke,
course, is_relay, sort_order
```

Primary key: `(planned_meet_id, event_key)`. No rows means the full course event catalog; rows define the selected program and order.

#### `planned_meet_entries`

```text
planned_meet_id, swimmer_id, event_key, entry_status,
seed_time, notes, updated_at, updated_by
```

Primary key: `(planned_meet_id, swimmer_id, event_key)`.

#### `planned_meet_result_links`

```text
planned_meet_id, imported_meet_id, source_file, linked_at, linked_by
```

Primary key: `(planned_meet_id, imported_meet_id, source_file)`. A planned meet may link to multiple imported sources/meet IDs.

#### `imported_meet_event_eligibility`

Distinct source event-program eligibility used by Group Times and exports:

```text
source_file, meet_id, gender, low_age, high_age
```

Primary key covers all five fields. Gender is `M`/`F`; ages are constrained to `0..109` with `high_age >= low_age`. When no imported program is available, spreadsheet code uses participation fallback for legacy/manual meets.

### Family Access

#### `share_links`

```text
share_link_id (PK), token_hash, token_plaintext,
label, created_by, created_at, expires_at, last_used_at,
share_scope, allowed_season_id, allowed_gender, allowed_age_group,
revoked_at
```

Scopes are `results_page`, `spreadsheet_all`, and `spreadsheet_group`. `token_hash` is the lookup key. New rows also retain plaintext so authorized coaches can copy an existing live URL; legacy rows may have `NULL` plaintext.

### Retained HY3 evidence

The `hy3_*` names remain for historical compatibility even though the overall upload flow also supports Meet Manager.

#### `hy3_imports`

`source_file` primary key plus `imported_at` and `row_count`.

#### `hy3_members`

Latest merged D1 identity per source member:

```text
member_key (PK), usaswimming_id,
fmc_swimmer_id, fmc_name,
gender, last_name, first_name, preferred_name, middle_initial,
dob, latest_age, latest_team_code, last_imported_at
```

The `fmc_*` column names are legacy names; under a tenant alias they refer to that tenant's swimmer mapping.

#### `hy3_swimmer_records`

Raw retained D1 evidence keyed by `(source_file, line_number)`:

```text
source_file, line_number, member_key, usaswimming_id,
fmc_swimmer_id, hy3_member_number, gender,
last_name, first_name, preferred_name, middle_initial,
age, dob, team_code, raw_record, imported_at
```

This supports import inspection and historical roster backfills. Do not expose `raw_record` or DOB through public result APIs.

## Standards database

`standards/standards.sqlite` is built by `uv run export-standards` and loaded through cached functions in `standards/loader.py`.

### `national_standards`

```text
source, source_url, source_season,
age_group, gender, event, course, standard, time, seconds
```

Lookup index: `(age_group, gender, event, course, seconds)`. Standards are B, BB, A, AA, AAA, and AAAA.

### `illinois_standards`

```text
source, source_url, source_season, meet_level,
gender, section, age_group, event, event_normalized,
course, time, seconds
```

Lookup index: `(age_group, gender, event_normalized, course, meet_level, seconds)`. `meet_level` distinguishes age-group/senior regional and championship rows.

The server requires this database file to exist but does not download or rebuild standards at startup.

## Schema-change checklist

1. Add the next numbered SQL migration.
2. Update `infra/schema.py` for global tables/data backfills or `infra/club_namespace.py` for tenant tables.
3. Update every tenant `TableSpec.columns`, primary key, and insert expressions affected by a column change.
4. Add indexes/constraints and migration tests using real SQLite.
5. Verify both existing-version upgrade and fresh-database creation.
6. Add FMC/RISE isolation coverage for tenant data.
7. Update this document and any deployment row-count exception only when the data migration truly requires it.
