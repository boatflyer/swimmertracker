# Meet-entry snapshot — October 17, 2026

Implements [#59](https://github.com/boatflyer/fmc-swim-tracker/issues/59). Entry-sheet API median falls from **114.60 to 18.74 ms** and planned-meet HTML from **118.41 to 30.04 ms** on the frozen local dataset. Both gains repeat in the second alternating block. The complete API payload, normalized page content and all rendered entry rows remain equal. No schema/index migration, persistent payload cache or global connection is added.

## Invariant and implementation

One planned meet selects one canonical `(season_id, short|long)` roster. That roster is distinct from the result's actual pool course and from age on the competition date. Resolve live coach restrictions first, compute ages using the existing meet-date helper, and retain every authorized roster member, including swimmers with no results.

The old roster query calculated coach-entry and linked-result existence for each swimmer. A separate query traversed linked history again for event pairs, repeating roster/meet metadata work. The service now loads one lean roster, one coach-entry snapshot and one linked-participation snapshot, bounded by authorized local swimmer IDs. Exact `(imported_meet_id, source_file)` pairs identify linked source contributions through the existing scoped views. No global fact query bypasses ownership or transfer grants.

Any linked result establishes participation; a valid individual event pair is a narrower concept. The materialized projection retains a null event key for relay-only, unknown-stroke or missing-distance evidence. It produces individual keys only for one-leg results with known stroke/distance, and the service validates the union of coach/imported pairs against the course catalog. The legacy `has_individual_result` field retains its any-linked-result meaning. This also corrects the former accidental individual mark from a relay with an otherwise valid distance/stroke.

The meet page consumes the same sheet for its meet metadata and entry counts, removing its extra meet fetch. The obsolete linked-event query and repository metadata rereads are removed. Catalog and canonical roster selection occur once per build. Save validation consumes the server-built sheet's catalog and editable IDs without rebuilding it; replacement only touches those IDs, preserving hidden entries. Deletion-summary behavior is unchanged.

Touched implementation: `meets/repository.py`, `service.py`, `application.py`, `web.py`. Existing CSRF, family write denial, naming, season, age and private/no-store policies continue to apply. Birth dates and private source paths do not enter the entry response.

## Controlled comparison

This dataset differs from the original issue's 294-swimmer, three-source audit. The private backup contains two clubs, 451 club-athlete relationships, 9,890 facts, 9,202 sources, nine rosters, 1,193 memberships and 27 planned meets; schema 1.16.0, ledger 40. The selected meet has two linked sources, **146 authorized roster swimmers, 18 catalog events and 254 merged entry pairs**. There are no coach-entered pairs for this particular benchmark meet; populated regression fixtures separately exercise coach-only/overlapping/hidden entries, malformed events and transfer grants.

The before tree freezes the working application immediately before #59, including existing pending #56–#58 and other local work. The after tree changes only the four meet application files. No production database or deployment is involved. Frozen application fingerprints cover `src`, `static`, `templates` and `migrations`, excluding bytecode:

| Input | SHA-256 |
| --- | --- |
| Before application | `e689948ba4f7b8d3e402148c41362f908bbb14a64725d6781c9b02fecde324a8` |
| After application | `af18fac3c042961c69a7a85a213bb3e7a23874eaeabca421d0a069b38a0f5aaa` |
| Frozen database | `86ba374c5ae3d9a659fe1ff33d78022c8f8f590eff50844d75bf5c3a89dca5ff` |

Each block clones the same read-only snapshot into a disposable private database and uses ordinary scoped coach authorization. Order is **before 1 → after 1 → before 2 → after 2**, ten samples per request/page in each block, twenty per condition. Each endpoint/page has one excluded warmup. Processes and standards are warm within a block; source fingerprints are checked before/after. No tests or other benchmark jobs were deliberately run concurrently with these blocks. OS/SQLite caches, host scheduling and external host workloads remain uncontrolled.

Host: Linux 7.0.0-1013-oracle aarch64/glibc 2.43; Python 3.12.13; Chromium 145.0.7632.0. Browser/server stay running within each block. Viewport 1440×1000, 50 ms simulated network latency, CPU rate 1, no bandwidth throttle, service workers blocked. HTTP cache is cleared and disabled before every visit. This is an uncached warm-process local comparison, separate from fresh-process, mobile and deployed-production scenarios.

### Complete request timings

Flask test-client timings include authentication, connection setup, sheet building, API response passes or HTML rendering and teardown. Instrumented nested categories below overlap and cannot be added.

| Request | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Entry-sheet API | 114.60 (107.74–151.31) | 18.74 (17.37–62.83) |
| Planned-meet HTML | 118.41 (116.60–133.98) | 30.04 (26.31–67.50) |

| Block | API before → after, ms | HTML before → after, ms |
| --- | ---: | ---: |
| 1 | 116.28 → 17.58 | 117.62 → 27.61 |
| 2 | 114.17 → 21.07 | 120.55 → 30.97 |

### Work and query plans

| Entry API category | Before median, ms | After median, ms | Returned rows/calls per build |
| --- | ---: | ---: | --- |
| Roster | 45.52 | 1.18 | 146 / one in both |
| Separate linked events → shared participation | 55.80 | 4.69 | 254 / one in both; after also supplies flags |
| Coach entries | 0.16 | 0.20 | zero / one in both |
| Event catalog | 0.46 | 0.47 | 18 / one in both |
| Whole sheet | 104.92 | 8.49 | one in both |

The old roster's main SELECT contains five correlated nodes, including per-swimmer coach/result existence and roster/archive rules. Its separate linked-event SELECT has three correlated nodes, repeats roster selection and uses UNION temp B-trees. Source lookup includes `source_swimmer_lookup (club_id=?)`. These main SELECT plans do **not** demonstrate full-database scans per swimmer. Separately traced helper introspection scans `sqlite_temp_master`/`sqlite_master`; those are metadata, not result-history scans.

The new roster main SELECT retains two correlated membership/archive checks and no result-history existence query. The linked projection has `MATERIALIZE selected_results`, uses the existing source index with **`club_id=? AND swimmer_id=?`**, and resolves links through the existing club/planned-meet covering key. One correlated grant/owned-source exclusion remains in the scoped result view. `SCAN results` and `SCAN selected_results` refer to the bounded view/materialized intermediates; the plan also retains UNION/distinct temp B-trees. No supporting index change was warranted by this measured lookup.

The new history read returns 254 distinct participation/event rows here; null-key participation rows are exercised separately by tests. An empty authorized roster skips both entry/history reads. SQL trace regression proves one linked-history SELECT per build, independent of swimmer count, and rejects the removed per-swimmer existence path. The page uses the same build: roster 1.32 ms, linked participation 4.60 ms, whole sheet 9.03 ms. Deletion summary remains one call at 1.58→1.57 ms.

Raw evidence contains every timing sample, hashed statements and full `EXPLAIN QUERY PLAN` details without SQL values or source paths: [meet-entry-snapshot-2026-10-17.json](meet-entry-snapshot-2026-10-17.json).

### Uncached browser readiness and equality

Readiness requires initialized meet detail, or the complete entry payload and all 146 entry rows in the normal DOM, followed by two animation frames. It is a rendering-completion proxy, not a claim that every off-screen pixel was painted. Partial entry views are not counted. Both before/after show all authorized swimmers and marks. No frontend code changes are part of this issue.

| Page | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Planned-meet page | 333.05 (315.50–387.30) | 257.75 (237.00–333.00) |
| Complete entry grid | 894.50 (745.40–1,850.00) | 770.65 (663.10–997.60) |

Meet-page block medians repeat the gain: 333.05→256.30 and 330.70→273.55 ms. Entry-grid block medians are 1,123.20→756.10 and **788.10→844.50 ms**. The second block reverses direction and ranges overlap, so **no repeatable entry-grid readiness gain is established**, despite the overall median difference. Backend improvements alone do not establish browser acceptance or the independent #6/#7 Individual Times gate.

Every visit checks complete entry API equality, full normalized meet-page content, identical rendered entry-row hashes, all 146 rows, successful expected API responses, exact API request paths/counts and private/no-store entry responses. Entry-grid loads retain one options request, one standards request and one entry-sheet request; no extra reads are introduced. Page errors, failed requests and real `securitypolicyviolation` events are captured and must be absent. Volatile CSRF values and asset version hashes alone are normalized in page comparisons. Expected payloads stay in a private 0600 file; published evidence contains hashes/counts rather than swimmer data.

## Remaining critical path

A separate ten-request cProfile pass after the controlled comparisons records overhead-inflated API/page totals of 24.97/38.05 ms. Nested cumulative times are not additive or comparable to unprofiled savings. API sheet work is 9.75 ms, linked projection 4.73 ms, request connection setup 4.86 ms and recursive API row counting 2.62 ms. Page connection setup is 12.89 ms, sheet work 10.84 ms, Jinja rendering 5.80 ms and deletion summary 1.70 ms. The page retains the existing full namespace/trigger setup policy; broadening read-only route registration would need its own write-contract audit. No deletion rewrite is justified here.

The remaining grid delay is mainly outside the now-small entry handler: after-change median entry response completion is 522.60 ms from navigation, DOM completeness 683.20 ms and two-frame readiness 770.65 ms. Per-visit response-to-DOM median is 161.65 ms (123.20–248.40). Startup dependencies and main-thread creation of the complete 146×18 entry matrix are material candidates for a separate frontend profile. Resource timings identify this interval but do not by themselves attribute CPU cost or prove a particular rendering optimization. The current change retains every row and existing request/cancellation behavior.

## Regression and review evidence

- TDD: a relay-only result with a valid-looking distance/stroke reproduced the old erroneous individual mark; the new projection preserves participation and produces no individual entry.
- `tests/test_linked_meets.py`: exact roster order, blank/coach-only swimmers, duplicate links/results, multiple exact source contributions to a shared imported meet, malformed events, archived/out-of-roster exclusion, unlinked/empty scopes, one history read, local transfer contribution/grant behavior and no leaked DOB/source fields.
- `tests/test_api_contracts.py::test_meet_entry_scope_uses_meet_date_and_scoped_saves_preserve_hidden_entries`: live coach overrides of URL filters; immediately before/on/after a birthday; exact merged pairs and exact persisted rows after a scoped save; hidden entries retained; forbidden swimmer save rejected.
- Both changed backend test files: **21 passed**. New Chromium workflow `test_linked_meet_entry_counts_and_marks_survive_dynamic_save_with_csp`: **one passed**, checking exact marks/counts through dynamic open, save, return and reopen, the same document, exactly two entry reads and zero CSP/page errors.
- Full suite, run once after implementation: `uv run pytest tests/ -q` — **606 passed, one skipped, 157 subtests passed in 599.04 seconds**. This includes real HY3, seasonal-roster, authorization and browser workflows. Changed and staged Python sources compile; whitespace checks pass. The benchmark CLI imports successfully. This project has no configured static typechecker.

## Standards

No findings. The task diff preserves repository/service/web ownership, tenant-scoped reads, authoritative coach restrictions, private/no-store responses and snapshot-based saves. No actionable baseline smell identified.

## Spec

No findings. The task diff preserves exact source matching, transfer-grant visibility, relay/invalid-event participation, valid event merging, meet-date age filtering, authorized roster completeness and hidden entries during scoped saves. Snapshot reuse removes duplicate reads, including catalog/roster work during saves.

Two independent read-only reviewers assessed the task-only diff against the frozen starting tree, excluding unrelated pending work. Standards: **zero findings**; spec: **zero findings**. Reviewers did not run tests; runtime evidence above is from the implementation checks.

## Reproduction

Run `scripts/benchmark_meet_entries.py` against a private backup with an authorized coach. Use `--save-expected /private/expected.json` for the first baseline block and `--expected /private/expected.json` for subsequent blocks. Select before/after code with the appropriate checkout or `PYTHONPATH`; keep the benchmark script and dependencies identical. It selects the planned meet with the most linked sources. Example block:

```bash
PYTHONHASHSEED=0 uv run python scripts/benchmark_meet_entries.py \
  --database /private/snapshot.sqlite --club CLUB_SLUG --account-id COACH_ID \
  --runs 10 --browser --expected /private/expected.json \
  --output /tmp/meet-entry-block.json
```

Keep four alternating blocks, compare whole payload/content/row hashes, record actual source/data fingerprints and aggregate raw samples rather than block medians. The helper copies the database before creating the app, preserves cache-control/CSP checks and verifies the source remains unchanged throughout each measurement. The existing pending cross-page profiler is also updated to name the new linked-participation and export load/projection seams.
