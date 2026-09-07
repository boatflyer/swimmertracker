# Architecture

The application remains a Flask/Jinja application with Alpine and vanilla JavaScript. All existing JSON consumers, meet creation/editing, and meet-result submissions use `/club/{club_slug}/api/v1`. Flask serves both the API and presentation pages in one release. See [the current API contract and remaining scope](api-v1.md). See [the illustrated structure and implementation report](structural-reform.html), [query reference](query-api.md), and [delivery roadmap](cleanup-roadmap.md).

## Runtime composition and boundaries

`app/factory.py:create_app()` composes configuration, the persisted club registry, refreshed session authorization, routes, request connections, security headers and diagnostics. `app/server.py` serves Waitress. `app/migrate.py` is the offline schema-changing command. `imports/runtime.py` supervises one short-lived child per durable import stage inside the backend server lifecycle. Parser/application heaps are released on child exit. The parent polls only lightweight queue metadata and stops processing with the server. `imports/worker.py` executes persisted jobs against the same result database. Only the web service needs supervision.

Normal connections require schema 30. `infra/club_namespace.py` resolves the stable namespace to a numeric `club_id` and installs temporary scoped views and mutation triggers. There are no per-club physical tables after cutover. New-club provisioning inserts the Archive roster into existing shared tables; requests do not create persistent schema.

```text
Browser → /club/<slug>/… → refreshed auth guard → domain web adapter
  GET data → query registry → validated effective scope → service → repository
  Mutation → CSRF + capability checks → service transaction → repository
  SQLite → request-scoped views → club relationships + authorized canonical facts
```

The temporary views preserve club-local swimmer/meet/roster IDs and the established repository vocabulary. Physical canonical athlete IDs are distinct from those local IDs. There is no SQLite row-level-security engine: server-derived scope, qualified owner repositories, and integration tests enforce the boundary. Repositories for ordinary features must never query global facts directly.

## Domain ownership

| Package | Ownership |
| --- | --- |
| `app`, `infra` | Composition, connections, scoped views, schema cutover, runtime CLI |
| `auth`, `clubs` | Authentication, global entry pages, family access, club configuration |
| `athletes` | System-owner transfer preview/application, membership periods and history grants |
| `dashboard`, `adminpanel`, `auditlog` | Season overview, owner operations, aggregate diagnostics and audit |
| `swimmers`, `seasonal_roster` | Local identity profiles, rosters, Archive, Individual Times and shared chart projection |
| `meets`, `spreadsheet`, `exports` | Planning, entries, Group Times, consistent CSV/XLSX selections |
| `imports` | Upload web flow, normalized models, matching rules, repository writes, durable jobs and worker |
| `hy3/parser.py`, `meet_manager/parser.py` | Format adapters; both return the same parsed athlete/meet/result types |
| `queries` | Read registry, parameter validation, capability/family scope, envelopes and serialization |
| `standards` | Offline reference import, unified runtime standard rows, existing classification rules |
| `relays`, `shared`, `notifications` | Bounded solver, common age/season/security rules, email delivery |

Historical namespace creation and repairs remain in `infra/legacy_namespace.py` and the pre-cutover portion of `infra/schema.py` solely for supported offline upgrades. They are not request/runtime compatibility layers.

## Durable import

1. Receive and validate bounded uploads, including ZIP path/count/expansion/compression checks. Retain private source files in the established `results/hy3_uploads/<namespace>/` location.
2. Store a unique job keyed by namespace, SHA-256 and parser version. Duplicate delivery returns its existing job. Browser upload uses measured XHR bytes; the response points to persisted progress.
3. The backend-owned processor claims a job with a token and lease. It parses outside a write transaction into a versioned private JSON artifact, then builds and persists a review. The server lifecycle holds an exclusive filesystem lock; a heartbeat thread extends leases while parsing. The processing loop retries infrastructure errors automatically.
4. Review reads only the saved preview, never decoding the parser artifact or rerunning fuzzy matching. Confirmation validates capability, CSRF, snapshot/state and identity revisions, persists decisions and reviewer identity, and queues application. Submission `is_approved` projects that persisted state; canonical performance rows are written only during application. Batch review computes the identity revision once for all files.
5. Identity evidence always uses the current job source path, including cancelled uploads restarted with an existing artifact. Embedded parser paths are not storage keys. The worker applies identity decisions, source evidence, results, participation, roster eligibility, optional planned meet, links, completed snapshot and job completion in one transaction. Failure rolls back that file; other files retain their committed state.
6. Completed reviews use saved snapshots even without source files. Saved review has no reprocess button; upload a corrected source to change results. The explicit reprocess API reuses its artifact for the existing parser version. A changed parser version creates a new job from the retained source.

Preview matching builds identity and normalized-name lookup tables once, resolves saved decisions and USA IDs first, and runs the full fuzzy search only when exact identity lookup cannot resolve the swimmer. Name matches retain gender/DOB filters and unaffiliated swimmers still require explicit decisions. See the [matching plan and CPU benchmark](swimmer-matching-performance.md).

Timings retain receive/storage-extraction, hash verification, parse, matching, artifact encoding, writer wait and application durations. HTML responses include measured render `Server-Timing`. Receive/storage values are explicitly batch-level.

Stages are `uploaded → parsing → needs_review → ready → importing → completed`. Failed work is retryable; uncommitted queued/reading/review work can be cancelled. Expired leases are reclaimed after a crashed worker releases its process lock. Readers report indeterminate progress while the parser cannot measure its internal work; batch labels count actual ready/finished files. Never synthesize a parsing percentage.

HY3 retains its D1-only roster-membership rule for a single-course meet. MDB membership remains based on participating result athletes. Those intentional differences are preserved inside the shared application flow.

## Shared facts and transfers

`athletes` owns canonical identity; `club_athletes` supplies club-local IDs and operational profile state. `athlete_profiles` remains private to its club; canonical birth date is restricted storage. `canonical_meets` and `result_facts` hold facts; `result_sources` and `result_grants` decide visibility. Saved rosters and entries are club-owned relationships.

Migration merges trusted USA identifiers only when name/gender and known DOB agree and the identifier is unambiguous. Conflicts remain separate and enter `identity_conflicts`. Meet-name coincidence does not establish shared identity; retained source hashes provide stronger migration evidence. New parsed imports can supply complete meet metadata. Unknown facts retain conservative club-specific keys.

System owners use `/admin/athletes/transfers` to preview a specific origin swimmer, destination club and destination seasonal roster. Confirmation records an effective membership period and either no history or a snapshot grant of currently visible results. It inserts no athlete or result-fact copies. Origin rosters/history remain available. Future results are not automatically granted, and future-dated transfers are rejected rather than silently applied early.

## Preserved feature rules

- Dashboard/roster years roll over August 1; meet/result years roll over September 1. Imported meet course is Long April–August, Short otherwise. Saved roster seasons remain authoritative.
- Archive hides the club profile without deleting identity/history; restore is owner-only.
- Individual Times and charts use `swimmer.detail?include=history,standards` and the same scoped rows. Browser-only PB milestones/age guides do not create another backend.
- Group Times and exports share selected-roster and imported event-age eligibility rules. Empty meet programs still mean the full catalog.
- Planned-meet deletion removes exact linked source contributions. Shared facts, other-club sources, explicit grants, durable identities and historical rosters survive.
- The medley solver remains at four candidates per stroke and at most 256 assignments.
- Alpine components register during `alpine:init` and clean up requests/timers/listeners in `destroy()`; dynamic navigation replaces `.app-shell`. No frontend build step was added.
