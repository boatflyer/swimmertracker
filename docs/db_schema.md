# Database schema

Current head: **31**. Apply schema changes offline with `uv run swimresults-migrate`. Runtime connections reject older heads. See [the illustrated schema](structural-reform.html#schema) for the schema-30 shared-fact cutover and [architecture](architecture.md) for application boundaries.

## Physical model

Schema 30 adds `api_commands` (club/principal/command-scoped idempotency receipts), `import_attempts` (lease and outcome history), and `import_worker_status` (operational heartbeat). These internal tables use explicit repository ownership rather than public resource names or request-local aliases. The migration translates persisted review commands; it does not rewrite result facts or grants.

Schema 31 adds `manual_pb_baselines`, a club-owned relationship keyed by swimmer, effective season, exact pool course, distance, and stroke. It stores coach-entered PB baselines separately from canonical result facts because they have no meet, date, round, source file, or result provenance. A qualifying official result supersedes the baseline at read time; the row remains auditable rather than being rewritten as an imported swim.

| Area | Tables | Boundary |
| --- | --- | --- |
| Control | `clubs`, `coach_accounts`, verification/reset tables, `audit_logs`, `schema_version` | Global control-plane repositories |
| Canonical identity | `athletes`, `athlete_identifiers` | Shared identity; no public global athlete enumeration |
| Club identity | `club_athletes`, `athlete_profiles`, `identity_decisions`, `membership_periods` | Numeric club ownership; local swimmer IDs preserved |
| Facts | `canonical_meets`, `meet_keys`, `result_facts` | Canonical facts plus club-local meet IDs |
| Visibility/provenance | `result_sources`, `source_evidence`, `result_grants` | Own source contributions or explicit historical grants |
| Planning | `club_meets`, `meet_events`, `meet_entries`, `meet_source_links`, `event_eligibility`, `meet_participants` | Club-owned planning, eligibility and participation |
| Rosters/sharing | `rosters`, `roster_members`, `family_links`, `manual_pb_baselines` | Seasonal eligibility, read-only family scope, and club-owned PB baselines |
| Imports | `imports`, `import_jobs`, `club_import_identities`, `import_identity_evidence`, `import_source_summaries` | Private source artifacts, decisions, lifecycle, summaries |
| Standards | `time_standards` | National/Illinois dimensions in one runtime table |
| Transfers/migration | `athlete_transfers`, `identity_conflicts`, `migration_inventory`, `legacy_archive`, `roster_data_migration_markers` | Durable audit and lossless historical reconciliation |

SQLite uses WAL, foreign keys and a five-second busy timeout. Composite club keys prevent cross-club child references for profiles, roster memberships and meet entries. Owned meet children/roster memberships cascade with their parent; factual identity/result deletion is not a cascade. Indexes cover source/result/meet lookups, canonical athlete membership, roster seasons and entries.

## Request-local contract

`src/swimresults/platform/table_specs.py` describes the temporary logical views. `src/swimresults/platform/shared_schema.py:STORAGE` maps them to physical relations. Most existing repositories continue to use `swimmers`, `results`, `planned_meets`, `team_rosters` and similar local vocabulary.

`results` joins own `result_sources` with `result_facts` and unions explicitly granted history. The grant projection maps back to the destination's local swimmer/meet IDs and replaces private origin source paths with `transfer://<id>`. Deleting a scoped result removes only that club's source contribution. Canonical facts are retained, including facts supporting grants.

`club_athletes.athlete_id` is canonical; its `swimmer_id` is a club-local UI/reference ID. Import evidence uses `club_swimmer_id` to avoid confusing the two. Imported member numbers are `source_member_number`; historical opaque source keys and URIs retain their spelling so remembered decisions remain valid.

Seasonal roster identity is the exact `(season_id, course_type)` key, where `season_id` names a September–August result year and `course_type` is `short` or `long`. Result pool course is an independent `Y`, `S`, or `L` value and is never inferred from roster course type. Lifecycle dates and availability live in `src/swimresults/shared/season.py:CourseSeason`, not in storage.

## Migrations 27–31

- **27:** completed-review/timing JSON and source-result evidence; backfills only surviving provenance.
- **28:** durable jobs, unique source/parser identity, artifact/review/decision JSON, leases and safe failure state.
- **29:** transactional shared-schema cutover, standards copy, trusted-identifier reconciliation, explicit visibility, transfer/membership audit, and retired club state.
- **30:** idempotency receipts, import attempt history, worker heartbeat, and persisted-review translation.
- **31:** club-owned manual PB baselines with exact event/course dimensions and swimmer ownership.

Before cutover, supported older roster/eligibility repairs run offline. The cutover inventories columns and counts, copies through the runtime scoped constraints, verifies counts and foreign keys, then removes the old physical tenant tables in the same transaction as the version-29 ledger entry. Unmodeled tables/columns are archived losslessly as private JSON in `legacy_archive`; their original inventory remains queryable. A failed cutover leaves the database at 28 with its legacy tables intact, ready for correction/retry. Earlier applied migrations are not rolled back across the entire upgrade program.

Do not infer matches from a coincident swimmer ID or meet label. USA identifiers require unambiguous matching profile facts; conflicts remain separate. Historical source hashes can identify shared meet provenance. Previously discarded cross-format source evidence cannot be reconstructed without an explicit reprocess.

`clubs.retired_at` removes a club from routing while preserving referenced history; pending work is cancelled during retirement. Public slugs can change independently of stable namespaces and numeric IDs.

## Standards maintenance

The live application reads `time_standards` from its result database. `resources/standards.sqlite` is an offline reference input. The migration accepts both the older two-table reference and new unified exports. To deliberately refresh standards at the current head, stop writers and run:

```bash
uv run swimresults-migrate --db results/swimresults.sqlite --standards resources/standards.sqlite
```

Restart the application afterward to clear reference caches. Classification dimensions, Illinois meet levels, national labels, championship ages and legacy `M`→SCM reads remain unchanged.

## Operational protection

Back up the SQLite database with its backup API and retain matching code before cutover. Stop both web and import services. Restore the matching pre-cutover backup and code to roll back; do not try to downgrade with reverse ALTER statements. Rehearsals must compare populated projections, not just empty schema creation. Sources, artifacts, profiles, tokens and archived payloads are private and must never be printed into deployment logs.
