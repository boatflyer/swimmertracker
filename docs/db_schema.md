# Database schema

Historical achievement reads immutable published cuts from `resources/standards_history.json`, independently of the live `time_standards` table. No classification is written into result facts. Explicit club season corrections can reclassify matching swims; a live reference refresh cannot replace archived cuts. Recorded swim facts remain unchanged by birthdays, roster changes, standards edits or reads. See [historical standards](historical-standards.md).

Current head: **1.19.0** (compatibility ledger **43**). Apply schema changes offline with `uv run swimresults-migrate`. Runtime connections reject older heads. See [the illustrated schema](structural-reform.html#schema) for the `1.7.0+029` shared-fact cutover and [architecture](architecture.md) for application boundaries.

## Physical model

Schema 1.16.0 (`+040`) adds the global `standards_state(singleton, database_uuid, epoch)` control row and nine permanent insert/update/delete triggers on `time_standards`, `club_standard_sets` and `club_standard_tables`. The singleton UUID distinguishes database origins; the transactional epoch detects every standards mutation, including raw SQL without a public revision change. These support bounded per-process immutable compiled lookups with cross-worker freshness. This global table is described separately from tenant-owned table specifications and is not exposed through scoped aliases. A covering `source_swimmer_lookup(club_id,swimmer_id,result_id,meet_id)` index also lets scoped result reads select swimmer contributions before joining facts. Existing rows and counts are unchanged. New-club provisioning preserves the control row. Migration failure rolls back the row, triggers and ledger together.

Schema 1.15.1 (`+039`) adds the `(club_id, imported_meet_id, source_file)` lookup index on `meet_source_links` and corrects only the verified FMC planned meet `11` from FMC Time Trial to 2026 FMC Red, White, Blue Intersquad. The correction requires the original title, October 2 date, imported ID `4135973059`, and matching linked participation evidence. It preserves every existing-table count, imported label, result fact/source, entry and other-club row; an already-renamed record is untouched.

`meet_display_contexts` is a read-only temporary view, rebuilt with the existing scoped aliases. It resolves one unambiguous planned display name per imported-meet/source pair without adding a stored duplicate title. The original `swimmer_meets`/`meet_participants` labels remain provenance, and result dates remain actual imported dates. Ambiguous historical links retain imported result labels rather than selecting an arbitrary planned title or multiplying result rows.

Schema 1.8.0 (`+030`) adds `api_commands` (club/principal/command-scoped idempotency receipts), `import_attempts` (lease and outcome history), and `import_worker_status` (operational heartbeat). These internal tables use explicit repository ownership rather than public resource names or request-local aliases. The migration translates persisted review commands; it does not rewrite result facts or grants.

Schema 1.9.0 (`+031`) introduced the former `manual_pb_baselines` relationship. Schema 1.11.0 (`+033`) replaces it with first-class unlinked result facts. A manual result has `result_facts.origin = 'manual'`, a null canonical meet, and exactly one club-owned `result_sources` row with null meet/source/result URLs. Source-side created/updated actor and timestamp fields are audit metadata, not swim dates. The migration backfills every baseline with its exact effective season/course/event/time and audit values, verifies counts, values, ownership, null linkage, grants and foreign keys, then drops `manual_pb_baselines`.

Schema 1.10.0 (`+032`) removes the unused `meet_events` relation; meet entry columns now always come from the canonical course-specific individual event catalog. It also makes `family_links.expires_at` nullable so **Never** is a real no-expiration state rather than a distant timestamp.

`result_facts.origin` is `official` or `manual`; origin is never encoded in `flags`. Official facts require a canonical meet. Manual facts require null canonical-meet linkage and valid individual event/course/time dimensions. `result_sources` requires meet and source URL together or neither. Manual facts are never granted across clubs; their one owning source row supplies the club/swimmer boundary.

`result_facts.flags` is the canonical result-status field; no additional DQ column is needed. Importers normalize disqualification to `DQ`. The fact and its participation/source evidence remain durable, while time-consuming projections exclude it. This behavior uses the existing schema and does not advance the migration head.

| Area | Tables | Boundary |
| --- | --- | --- |
| Control | `clubs`, `coach_accounts`, verification/reset tables, `account_email_changes`, `audit_logs`, `schema_version` | Global control-plane repositories |
| Canonical identity | `athletes`, `athlete_identifiers` | Shared identity; no public global athlete enumeration |
| Club identity | `club_athletes`, `athlete_profiles`, `identity_decisions`, `membership_periods` | Numeric club ownership; local swimmer IDs preserved |
| Facts | `canonical_meets`, `meet_keys`, `result_facts` | Official meet-backed facts and manual unlinked swimmer results |
| Visibility/provenance | `result_sources`, `source_evidence`, `result_grants` | Club ownership, imported source contributions, or explicit official-history grants |
| Planning | `club_meets`, `meet_entries`, `meet_source_links`, `event_eligibility`, `meet_participants` | Club-owned planning, eligibility and participation |
| Rosters/sharing | `rosters`, `roster_members`, `family_links` | Seasonal eligibility and read-only family scope |
| Imports | `imports`, `import_jobs`, `club_import_identities`, `import_identity_evidence`, `import_source_summaries` | Private source artifacts, decisions, lifecycle, summaries |
| Standards | `time_standards`, `club_standard_sets`, `club_standard_tables` | Shared reference cuts; club-owned application settings and editable age/gender/course tables |
| Transfers/migration | `athlete_transfers`, `identity_conflicts`, `migration_inventory`, `legacy_archive`, `roster_data_migration_markers` | Durable audit and lossless historical reconciliation |

SQLite uses WAL, foreign keys and a five-second busy timeout. Each connection sets `temp_store=MEMORY` for temporary storage and `synchronous=NORMAL` when WAL is active; other journal modes retain their existing synchronization level. WAL/NORMAL preserves database consistency but can lose recent committed transactions after an operating-system crash or power loss. Composite club keys prevent cross-club child references for profiles, roster memberships and meet entries. Owned meet children/roster memberships cascade with their parent; factual identity/result deletion is not a cascade. Indexes cover source/result/meet lookups, canonical athlete membership, roster seasons and entries.

Schema 1.11.1 (`+034`) verifies each result source against its fact's athlete and canonical meet, then guards source insert/update. Once a fact has a source or transfer grant, its athlete, canonical meet and origin cannot change. Migration SQL and its ledger entry commit together; runtime checks the complete applied ledger sequence.

## Request-local contract

`src/swimresults/platform/table_specs.py` describes the temporary logical views. `src/swimresults/platform/shared_schema.py:STORAGE` maps them to physical relations. Most existing repositories continue to use `swimmers`, `results`, `planned_meets`, `team_rosters` and similar local vocabulary.

`results` joins own `result_sources` with `result_facts` and unions explicitly granted official history. The grant projection maps back to the destination's local swimmer/meet IDs and replaces private origin source paths with `transfer://<id>`. Manual facts cannot enter grants and remain visible only through their owning club/source row. Deleting an imported scoped result removes only that club's source contribution. Canonical official facts are retained when supporting grants; superseded manual facts with no owner are removed.

`club_athletes.athlete_id` is canonical; its `swimmer_id` is a club-local UI/reference ID. Import evidence uses `club_swimmer_id` to avoid confusing the two. Imported member numbers are `source_member_number`; historical opaque source keys and URIs retain their spelling so remembered decisions remain valid.

Seasonal roster identity is the exact `(season_id, course_type)` key, where `season_id` names a September–August result year and `course_type` is `short` or `long`. Result pool course is an independent `Y`, `S`, or `L` value and is never inferred from roster course type. Lifecycle dates and availability live in `src/swimresults/shared/season.py:CourseSeason`, not in storage.

## Migration versioning

Migration files use `MAJOR.MINOR.PATCH+NNN_description.sql`.

- `MAJOR.MINOR.PATCH` is the human-facing schema release. A minor version adds or deliberately changes a schema capability; a patch version performs cleanup or a bounded data correction within that capability.
- `+NNN` is immutable SemVer build metadata carrying the original integer ledger ID already stored in deployed `schema_version` rows. The runner still compares this ledger ID internally, so renaming files cannot replay an applied migration.
- Both semantic versions and ledger IDs must be unique and increase together. The loader rejects malformed, duplicate, or reordered migration files.

| Schema | Ledger | Purpose |
| --- | ---: | --- |
| **1.0.0** | 17 | Establish the centralized current-schema baseline. |
| **1.0.1** | 18 | Remove obsolete bare runtime tables after the baseline. |
| **1.1.0** | 19 | Introduce durable team-roster storage. |
| **1.2.0** | 20 | Make rosters exact course-season records with historical membership. |
| **1.3.0** | 21 | Retain HY3 roster identity/evidence needed for membership reconstruction. |
| **1.3.1** | 22 | Preserve the official historical roster during reconstruction. |
| **1.3.2** | 23 | Correct official Long Course eligibility. |
| **1.3.3** | 24 | Reconcile the copied official roster without overwriting edits. |
| **1.3.4** | 25 | Restore eligible over-18 roster members. |
| **1.4.0** | 26 | Persist imported-meet event age/gender eligibility. |
| **1.5.0** | 27 | Persist import review/timing JSON and surviving source-result evidence. |
| **1.6.0** | 28 | Add durable import jobs, artifacts, decisions, leases, and safe failure state. |
| **1.7.0** | 29 | Cut over transactionally to shared facts, explicit grants, transfers, membership audit, and retired-club state. |
| **1.8.0** | 30 | Add API idempotency receipts, import-attempt history, worker heartbeat, and persisted-review translation. |
| **1.9.0** | 31 | Add club-owned manual PB baselines with exact event/course dimensions. |
| **1.10.0** | 32 | Remove offered-event storage and add true non-expiring family links. |
| **1.11.0** | 33 | Backfill PB baselines as club-owned unlinked results and remove the parallel table. |
| **1.11.1** | 34 | Guard result-source athlete/meet ownership and linked fact identity. |
| **1.12.0** | 35 | Add club-owned standard collections and age/gender/course tables. |
| **1.13.0** | 36 | Persist standard-copy provenance, merge Illinois youth reference settings, and assign opaque meet page IDs. |
| **1.14.0** | 37 | Add club-owned branding/logo settings and hashed, cancellable coach invitations. |
| **1.15.0** | 38 | Add preset themes and personal account profile/security settings. |
| **1.15.1** | 39 | Resolve linked meet display names and correct the verified FMC Red White Blue title. |
| **1.16.0** | 40 | Add transactional standards epoch and cross-worker cache invalidation. |
| **1.17.0** | 41 | Persist current-age freshness and retained seasonal assignments; schedule indexed birthday refresh. |
| **1.18.0** | 42 | Club standard season ranges, overlap constraints and append-only revision snapshots. |
| **1.19.0** | 43 | Global standards use the same stored season applicability columns as club standards. |

Before cutover, supported older roster/eligibility repairs run offline. The cutover inventories columns and counts, copies through the runtime scoped constraints, verifies counts and foreign keys, then removes the old physical tenant tables in the same transaction as the `1.7.0+029` ledger entry. Unmodeled tables/columns are archived losslessly as private JSON in `legacy_archive`; their original inventory remains queryable. A failed cutover leaves the database at `1.6.0+028` with its legacy tables intact, ready for correction/retry. Earlier applied migrations are not rolled back across the entire upgrade program.

Do not infer matches from a coincident swimmer ID or meet label. USA identifiers require unambiguous matching profile facts; conflicts remain separate. Historical source hashes can identify shared meet provenance. Previously discarded cross-format source evidence cannot be reconstructed without an explicit reprocess.

`clubs.retired_at` removes a club from routing while preserving referenced history; pending work is cancelled during retirement. Public slugs can change independently of stable namespaces and numeric IDs.

## Standards maintenance

`club_standard_sets` uses `(club_id, standard_set_id)` ownership. Reference collections group `time_standards.source` by canonical reference key; Illinois youth Regionals/Age Groups share one key per source season. Stable UUID-derived public IDs apply to every reference; a club row stores only its enabled/removed state and revision. Custom collections have no reference source; `replaces_standard_set_id` links copies to the original collection version. Applying a version atomically disables its source and sibling copies. `club_standard_tables` stores one validated achievement-row document per age/gender/course tab, with a composite cascading foreign key to its owning collection. Achievement rows optionally include `appearance: {color, bold, italic, underline}`; colors are six-digit hexadecimal strings or null for no override and formatting flags are booleans. Older rows without appearance derive defaults, so this addition needs no schema migration. Blank cells mean no cut; seconds are derived from canonical time text. Removing a reference collection affects only that club and can be restored from Manage. Deleting a custom collection cascades to its tables. Existing results and shared reference rows are preserved.

The live application reads `time_standards` from its result database. `resources/standards.sqlite` is an offline reference input containing USA 2024–2028 motivational and Illinois 2026–2027 youth/Senior reference cuts. The importer uses layout-preserving PDF extraction for Illinois tables and rejects malformed individual-event rows. The migration accepts both the older two-table reference and new unified exports. An explicit reference refresh works at the current head or alongside a schema upgrade. To deliberately refresh standards, stop writers and run:

```bash
uv run swimresults-migrate --db results/swimresults.sqlite --standards resources/standards.sqlite
```

Restart the application afterward to clear reference caches. Classification dimensions, Illinois meet levels, national labels, championship ages and legacy `M`→SCM reads remain unchanged.

## Operational protection

Back up the SQLite database with its backup API and retain matching code before cutover. Stop both web and import services. Restore the matching pre-cutover backup and code to roll back; do not try to downgrade with reverse ALTER statements. Rehearsals must compare populated projections, not just empty schema creation. Sources, artifacts, profiles, tokens and archived payloads are private and must never be printed into deployment logs.

Meet pages use `club_meets.public_id`, an immutable random 32-character hexadecimal ID. Migration 36 backfills existing meets; an insert trigger assigns IDs to every producer, including imports. Numeric IDs remain private relational keys and V1 command identifiers. Numeric page bookmarks redirect to the canonical opaque page URL.

## Branding and invitations

Schema 1.14.0 (`+037`) adds `club_branding` and `club_invitations`, exposed as scoped `branding_settings` and `coach_invitations`. Branding has one `settings_id='brand'` row per club with short name, theme key, normalized PNG BLOB, and revision. The display name remains canonical in `clubs`; branding saves update it atomically with the owned row. Revisions reject stale saves/resets.

Invitations store an opaque ID, immutable recipient email, globally unique SHA-256 token hash, creator and UTC creation/expiry timestamps, plus sent/accepted/cancelled/delivery-failed timestamps. Raw invite tokens are never persisted. Acceptance inserts a verified, active full-scope coach and consumes the invitation in the same immediate transaction. Existing accounts cannot be promoted or overwritten through an invitation. Cancelled, expired, accepted, or failed invitations cannot authorize signup. Migration 37 creates new tables/index only and preserves every existing row.


## Themes and account settings

Migration `1.15.0+038` renames branding's accent column to `theme_key`, maps existing palette choices to named color families, and preserves short name/logo/revision and every existing account field. Canonical choices live in `shared/branding.py`. Account rows add optional `display_name`, monotonic `auth_revision` (initially zero), and nullable stable `bootstrap_email`, unique per club when present. Bootstrap identity keeps owner materialization stable after an editable email changes.

The global control-plane `account_email_changes` table stores only a SHA-256 bearer hash, account foreign key (delete cascade), new email, credential revision, and UTC creation/expiry/consumption timestamps. Account membership supplies club binding. A pending link is valid only before its 24-hour expiry, while unconsumed and matching the account's current credential revision and live eligibility. Confirmation checks email uniqueness and updates the same account atomically. No account role, scope, ID or result relationship changes.

## Current ages and seasonal assignments (1.17.0, ledger 41)

`club_athletes.swimmer_age` is the current numeric projection. `imported_age` retains the separate fallback evidence even while DOB controls current age, and `age_revision` distinguishes projection writes from imported age writes. `age_source` is `dob`, `imported_age`, or `unknown`; `age_calculated_on` and `next_age_refresh_on` are ISO local dates for fixed UTC−05:00. Unknown/imported fallback values have no birthday schedule. `club_athlete_age_due(club_id,next_age_refresh_on,swimmer_id)` bounds the daily batch. Profile DOB writes and swimmer age imports use the same projection helper through physical storage triggers; a stale import cannot replace a valid DOB-derived age.

`roster_age_assignments`, exposed as scoped `season_age_assignments`, has one row keyed by `(club_id,team_roster_id,swimmer_id)`, independent of the removable roster-member row. Its JSON stores explicit season ID/course, championship end-year/cycle, rule version, evidence kind, and all matching group memberships with age and cutoff kind/date/source. Foreign keys retain club identity ownership; deleting a membership or archiving does not delete an assignment. Archive itself creates no assignment. Re-add/restore preserves it. The explicit correction service records before/after assignments and a required actor/reason in `audit_logs` in the same transaction.

`club_age_refresh_state`, exposed as `age_refresh_state`, stores one durable completion date per club. The managed birthday worker catches up before READY, acquires `BEGIN IMMEDIATE`, rechecks the marker, recomputes only due rows, and commits projections and marker together. Requests remain read-only. Existing `roster_members.eligibility_age` and every historical result age remain unchanged.

The offline migration backfills each saved seasonal roster using the same explicit `CourseSeason` resolver as new membership writes. Verified DOB or saved eligibility evidence determines groups; missing/invalid evidence remains unknown. New clubs receive an initial incomplete marker and use the same physical write triggers. See [the age audit](audits/seasonal-current-ages-2026-10-17.md) for private-backup integrity evidence.

## Standards season versions (ledger 42)

`club_standard_sets` adds nullable integer `applies_from_season` and `applies_through_season`, with inclusive ordering/type constraints. `replaces_standard_set_id` identifies the original series for sibling club versions; published IDs remain virtual until a club stores application preferences. The club/series/range expression index and insert/update triggers reject overlapping enabled siblings. Reference baselines can coexist with corrections, whose ranges determine precedence.

`club_standard_revisions` stores full JSON snapshots, actions (`baseline`, `save`, `apply`, `delete`, `split`), actor and timestamp. Its primary key is `(club_id,standard_set_id,revision)`. It references the club but deliberately does not cascade from the current collection; immutable triggers retain revisions after deletion. Migration seeds exact baseline snapshots of existing stored versions without changing old column values, shared cuts or result facts. Both relations have tenant-scoped aliases; ordinary requests still do no persistent DDL. Existing standards mutation triggers cover bound changes and version splits through the same durable epoch.

## Shared standards applicability (ledger 43)

`time_standards` stores the same nullable inclusive integer `applies_from_season` and `applies_through_season` columns as `club_standard_sets`. Migration 43 backfills packaged reference ranges without changing existing cuts, IDs or row counts. Type, domain and range-order constraints match the club model. Scope determines edit permission; reference application preferences cannot override a global collection's range. Archived editions use the same fields and preserve equivalent original boundaries.
