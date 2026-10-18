# Relay candidate retrieval — October 17, 2026

Implements [#60](https://github.com/boatflyer/fmc-swim-tracker/issues/60). On the frozen local dataset, repository median falls **25.14→5.35 ms** and complete relay API median **33.57→13.50 ms**, retaining all 46 winning swimmer/stroke rows and exact recommendations for 24 swimmers. Both server gains repeat in two alternating blocks. The Python solver is unchanged: top four candidates per medley stroke, at most 256 assignments. No migration, supporting index, persistent result cache or global connection is added.

## Root cause and invariant

The former repository built broad official/manual performance branches, joined participation and planned-title metadata, then selected the current authorized roster/course/distance and ranked each swimmer's strokes. Manual ranking did not bound effective season, allowing a future value to hide the applicable value. Repeated scoped-view expansion, broad participation/display joins and supersession work dominated the measured solver cost.

The exact current `(season_id, short|long)` roster determines membership. It is distinct from actual swim pool course (`Y`, `S`, `L`, with legacy `M` read as `S`) and championship-age eligibility. Older official swims remain valid candidates. The latest manual effective season no later than the current course season applies, ordered by the existing update ordering; an equal-or-faster eligible official individual swim in the same actual course, distance and stroke, from that effective season or later, supersedes it. Relay/DQ swims do not supersede manual values.

`results/relays/repository.py` now:

1. Resolves exact current roster, gender and existing championship-age contexts through canonical helpers and scoped views. An absent/empty selection returns before result-history work and never falls back to an earlier roster.
2. Materializes only those swimmers' positive, eligible individual results in the selected actual course aliases, required distance and strokes 1–4. Official history has no current-season restriction; future manual effective seasons are excluded before ranking.
3. Normalizes M→S at the comparison boundary, ranks applicable manuals, checks supersession against the same bounded eligible history and ranks performances with the existing time/manual-priority/date/meet/time-text rules. A final source-key tie-break makes otherwise indistinguishable source ties deterministic.
4. Loads scoped participation dates needed for ranking using selected swimmer/meet keys. It resolves planned display titles afterward in one batch for distinct winning `(meet_id, source_url)` pairs. Missing participation or title metadata retains the winning swim. Private keys are removed before returning the established projection.

The service, API boundary and browser execution paths are unchanged. Live coach restrictions still override client filters; families cannot query relay candidates. Transfers require explicit grants and retain local IDs/neutral provenance. The endpoint remains private/no-store, with no DOB/source keys exposed.

## Frozen inputs and protocol

This snapshot differs from the original issue's larger 14,299-fact audit. It contains two clubs, 451 club-athlete relationships, 9,890 facts, 9,202 sources, zero grants, nine rosters and 1,193 memberships; schema 1.16.0/ledger 40. The benchmark is **SCY, male, 15–16, 200 medley**, returning 46 fastest swimmer/stroke rows for 24 swimmers. Its 89 eligible performances contain no manual values; dedicated real-SQLite regressions cover manuals, supersession, malformed/ineligible data and grants. The browser additionally changes to 400 medley and compares that complete response.

The before tree freezes the workspace after #59, including earlier pending #56–#58 and other local changes. Only the relay repository changes in the measured after application. Each block clones the same read-only private snapshot into a disposable mode-0600 database and uses normal scoped coach authorization. No production data or deployment is modified.

| Input | SHA-256 |
| --- | --- |
| Before application | `af18fac3c042961c69a7a85a213bb3e7a23874eaeabca421d0a069b38a0f5aaa` |
| After application | `f41eaa8f3b380c5103068a7c25589035ad425996195896dbe0229b1d14779b20` |
| Frozen database | `86ba374c5ae3d9a659fe1ff33d78022c8f8f590eff50844d75bf5c3a89dca5ff` |
| Complete winning repository rows, both versions | `7db4e0e9ab40ef3ca0b62af9fd286a6320e178a45dbab1d9b6af1d5a2ea215f7` |

Application fingerprints cover sorted `src`, `static`, `templates` and `migrations`, excluding bytecode. Each measurement checks its source remains unchanged. Host: Linux 7.0.0-1013-oracle aarch64/glibc 2.43; Python 3.12.13; Chromium 145.0.7632.0.

Order is **before 1 → after 1 → before 2 → after 2**, ten measured requests and ten browser visits per block, twenty per condition. Each has an excluded warmup. Browser and server remain running within a block; HTTP cache is cleared/disabled between visits, service workers blocked, viewport 1440×1000, simulated latency 50 ms, CPU rate 1, no bandwidth cap. OS/SQLite caches and host scheduling remain uncontrolled. No tests or other benchmark jobs were deliberately run concurrently with these four final blocks. Initial exploratory runs used to correct benchmark request accounting were discarded.

## Complete server and repository timings

Handler time includes authorization, request connection setup, repository, solver, API processing and teardown. Nested categories overlap and must not be added or interpreted as guaranteed independent savings.

| Category | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Complete handler | 33.57 (31.48–59.19) | 13.50 (12.48–21.17) |
| Repository | 25.14 (23.69–33.27) | 5.35 (5.14–8.17) |
| Unchanged medley solver | 0.52 (0.50–1.14) | 0.51 (0.48–0.86) |
| Repository rows | 46 (46–46) | 46 (46–46) |

| Block | Repository before→after, ms | Handler before→after, ms | Solver before→after, ms |
| --- | ---: | ---: | ---: |
| 1 | 24.04→5.26 | 32.01→12.86 | 0.52→0.50 |
| 2 | 25.33→6.02 | 33.63→15.94 | 0.52→0.53 |

### Plan and candidate-work evidence

The old main statement's expanded plan has 86 nodes, including broad source lookups `source_swimmer_lookup (club_id=?)`, materialized `swimmer_meets` and `meet_display_contexts`, multiple `SCAN r` nodes, scoped result/participation UNION temp B-trees and window/order temp B-trees. Node names alone do not establish scanned row counts or per-swimmer full-database scans.

The new candidate statement has 56 plan nodes, plus a seven-node roster SELECT and eight-node winner-title batch. It materializes `selected_results`, uses the existing **`source_swimmer_lookup (club_id=? AND swimmer_id=?)`**, and applies course/distance/stroke/legs/positive/DQ/manual-season predicates before materialization/window processing. Participation is restricted to selected IDs/meet keys. Display context is absent from this ranking statement and read only in the separate winning-key batch. UNION, window and bounded intermediate scans remain. Existing indexed grant/owned-source checks preserve visibility. The measured lookup does not justify an extra index.

Untimed count probes on the captured SQL establish **89 materialized selected results → 89 performances → 46 winners**; manuals/active manuals are zero on this dataset. For comparison, evaluating the old unrestricted `performances` CTE separately yields 8,971 rows, while **its actual filtered window input is also 89 rows**. The separate 8,971-row probe changes the requested projection and cannot prove all those rows were physically materialized in a normal old request. The reduction claim rests on the expanded plans and repeatable repository timings, not a claim that ranking lost candidates. A structural regression separately adds unrelated swimmers, other courses/distances/strokes, DQ/relay/zero times and proves only four eligible rows enter the new materialized stage. Empty-roster testing denies history reads with SQLite's authorizer.

Full statement fingerprints and plan details, every timing sample, counts and profile are published without SQL values or private sources in [relay-candidates-2026-10-17.json](relay-candidates-2026-10-17.json).

## Browser readiness and interaction

Readiness requires a complete relay card with loading finished, then two animation frames. This measures the rendered recommendation and controls, rather than HTML arrival, DOMContentLoaded or network idle. The interactive metric starts before selecting 400 medley and ends after its new complete card and two frames. No partial lineup is substituted for the complete API recommendation. These are local uncached warm-process measurements, separate from fresh-process, mobile and deployed-production scenarios.

| Metric | Before median (range), ms | After median (range), ms |
| --- | ---: | ---: |
| Initial relay card | 347.75 (318.70–402.20) | 321.35 (314.70–512.00) |
| Interactive event change | 122.40 (116.10–149.40) | 122.50 (119.30–148.60) |

Initial block medians are 368.80→321.70 and 328.85→320.60 ms. The second improvement is small, ranges overlap and an after outlier reaches 512 ms; this is a modest local readiness result, not a guaranteed user-visible latency reduction. Interactive medians remain effectively unchanged: 122.40→122.30 and 122.25→122.80 ms. **No interactive speedup is claimed.** The independent #6/#7 Individual Times completion gate is unchanged.

Every measured visit checks the whole initial and interactive payloads, identical rendered initial-card hashes, successful expected responses, private/no-store headers and unchanged API request paths/counts. There is one 200-medley relay read, one 400-medley relay read and one pre-existing athlete bootstrap read across the visit/interaction. This change adds no requests. Initial resource lists can omit a still-running bootstrap response; they are not used as request-count proof. Response events across the complete visit provide that proof. Page errors, failed requests and real CSP violations must all be absent. Full expected payloads and repository rows stay in exclusive-created mode-0600 files, outside published evidence.

## Remaining critical path

A separate ten-request cProfile pass after the controlled measurements gives an overhead-inflated total of 17.20 ms/request: repository 5.55 ms, connection setup 4.56 ms (namespace installation 3.26 ms), service total 7.71 ms including solver 1.15 ms under profiling, recursive API row counting 0.47 ms and teardown 0.74 ms. These nested times are not additive or directly comparable to unprofiled category savings. Connection setup and remaining scoped projection are now comparable costs; solver restructuring remains unjustified.

Browser startup/resource scheduling and the unchanged athlete bootstrap compete with the relay read, while event-change latency has a substantial fixed network/rendering component. Further material opportunities require a frontend/resource trace or a separate namespace contract audit. This evidence does not establish which browser optimization would help. No additional solver, global caching or unrelated bootstrap changes are included.

## Validation

- TDD regression first failed because a future-effective manual 10.00 displaced the applicable 20.00. The corrected path returns the applicable value. Existing latest-effective manual and equal-time official supersession tests remain intact.
- `tests/test_relays_service.py`: nine passing tests cover exact current roster/no fallback, older official bests, 5,000 extra historical swims with bounded output, future/latest manuals, SCM/M normalization, same-course supersession with DQ/relay exclusion, all four strokes, exact source-specific title/date/text, deterministic assignments/alternates and a winner without participation metadata. Structural coverage proves early candidate bounds and empty-history avoidance.
- `tests/test_relay_scope.py`: four passing tests cover live coach filter overrides, exact championship DOB boundary despite conflicting stored current age, missing current roster, bare tenant denial, family denial, transfers with/without grants, immediate grant revocation and no private origin paths.
- The existing relay API contract and new Chromium dynamic-navigation/scope-change workflow passed together with the initial scope checks (five tests). The browser checks exact flying-start times/IDs, complete payload equality after navigating away/back, the same document, three expected relay reads, an empty gender selection and zero CSP/page errors. Existing custom-lineup interaction remains in the full suite.
- A separate unchanged-data comparison proves every returned repository field matches, including exact seconds/text, source-derived title/date, manual-origin indicator, ordering and internal age metadata; complete service/API recommendations and markup also match. The future-season correction is exercised separately rather than changing benchmark data.
- Full suite run once after implementation: `uv run pytest tests/ -q` — **615 passed, one skipped, 157 subtests passed in 599.24 seconds**. This includes real HY3, API/auth, seasonal roster, database and browser workflows. Changed/staged Python sources compile, benchmark CLI imports successfully and whitespace checks pass. The project has no configured static typechecker.

## Standards

No standards findings or actionable heuristic smells in the task-only diff. Checked repository SQL ownership, scoped-view access, manual-season eligibility, meet/source title resolution, real SQLite integration coverage, browser CSP/navigation assertions and benchmark privacy.

## Spec

No actionable spec findings. The implementation preserves exact roster/age scope, older official history, applicable manual ordering, same-course supersession, DQ/relay exclusion, deterministic performance ranking, winner-only source-title resolution and the bounded solver.

Two independent reviewers assessed the task-only diff against the frozen start, excluding unrelated pending work. Reviewers inspected tests but did not run them. Standards: zero findings; Spec: zero implementation findings. Both also checked final documentation, privacy and recomputed timing aggregates. One spec-review wording correction clarified that repository equality covers the manual-origin indicator rather than an unreturned flags field; it is corrected above. No open findings remain on either axis.

## Reproduce

Use the same script and private snapshot with both application trees, then aggregate four alternating blocks rather than averaging block medians. The first baseline block uses `--save-expected /private/expected.json`; subsequent blocks use `--expected` to require full equality. Example:

```bash
PYTHONHASHSEED=0 uv run python scripts/benchmark_relays.py \
  --database /private/snapshot.sqlite --club CLUB_SLUG --account-id COACH_ID \
  --runs 10 --browser --expected /private/expected.json \
  --output /tmp/relay-block.json
```

Select the baseline via its checkout/import path. The tool clones the database before app creation, records source/data fingerprints, captures query plans without publishing SQL values and compares complete authorized responses. Fixtures and exact expected data must remain private. Backend comparison, initial readiness and interactive latency remain separate metrics.
