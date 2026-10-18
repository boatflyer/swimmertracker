# Current ages and saved seasonal groups — October 17, 2026

Issue [#61](https://github.com/boatflyer/fmc-swim-tracker/issues/61) separates four ages: current birthday age, saved seasonal championship assignment, recorded swim age, and competition-context age. Previously consumers repeatedly derived groups from rolling championship dates or reused enrollment/result ages; imported ages could overwrite DOB-derived ages. This violated stable membership and authorization across birthdays, imports and DOB corrections.

`shared/ages.py` owns the fixed UTC−05:00 day and immutable assignment resolver. Assignment uses the explicit CourseSeason end-year and the existing championship calendar, including staggered cutoffs and multiple memberships. Migration 41 persists one assignment per club/seasonal roster/swimmer independently of removable membership. Physical insertion covers imports, transfers, season setup and profile enrollment; re-add/restore retains the prior assignment. A separate correction service requires an actor/reason and atomically audits before/after values. Published-calendar changes and ordinary DOB writes cannot silently reassign a saved season.

Current numeric projection has separate imported fallback evidence, freshness, next-birthday date, source and revision. Both meet-result and roster import paths record evidence even when it equals DOB current age. DOB triggers recompute immediately; invalid DOB uses the retained fallback and schedules no invented birthday. The independent managed worker catches up before READY, rechecks if catch-up crosses 05:00 UTC, uses indexed due rows and a per-club marker inside BEGIN IMMEDIATE, then commits ages/marker together. Errors reach existing diagnostics and retry with bounded backoff. February 29 follows the existing March 1 policy in non-leap years.

Saved assignments now control roster labels, filters and coach/family scope, Individual Times, Group Times, relay admission and export selection. Meet authorization uses those saved memberships while numeric meet age and event eligibility retain their meet-date context. Export exact-age tabs union all contributing saved bands and retain explicit admitted swimmer IDs; shared bands cannot broaden scope after DOB corrections. A build-local AgeContextResolver evaluates each complete DOB/fallback/context tuple once and returns independent metadata. Historical results and enrollment eligibility remain separately named facts.

Only a visible Roster profile owns a birthday timer, foreground listener and abortable age-only query. Failed responses do not advance freshness. Individual Times retains group-only cards/headers with no birthday fetch or rendering. Ordinary roster reads perform no DOB/championship calculations and no writes.

## Private migration rehearsal

The before workspace was frozen at HEAD `35d892c` plus its existing pending #56–#58/#7 changes. All execution used disposable copies of a private backup; no live database or deployment was migrated. Pending ledger 40 was applied first, then the new `1.17.0+041` migration was rehearsed independently.

The rehearsal checks exact row/content fingerprints for **44 untouched existing tables**, every original club-athlete identity column except the intentionally refreshed numeric age, all saved eligibility ages, and foreign keys. It verifies every assignment against the canonical explicit-season resolver and original DOB/eligibility evidence. The new counts are **1,193 assignments** and **2 club daily markers**, with zero foreign-key errors. This backup differs from the issue's earlier 1,803-membership dataset; it is not a production count. Existing-table row counts do not change, so deployment's strict default row-count audit remains applicable. Migration and worker rollback/retry are also exercised with real SQLite failures.

Full fingerprints, query plan, samples and settings are in [the measurement artifact](seasonal-current-ages-2026-10-17.json). Before source SHA-256: `945bc804f4bae82f70efc6ef28ba3317572cce1d6811f3b26062cb1e606741eb`; after: `06c3e5429c7d4b38153a2dd1a47d288a869258540714f2d5d772a30367fa55ee`. These include the pending work already present at task start.

## Handler and birthday measurements

Twenty warm Flask test-client samples per condition use the same frozen data, club/account, CourseSeason and selected swimmer (the benchmark athlete). They include routing, scoped connection, service and JSON serialization, excluding HTTP queue/network/browser work. Each condition asserts complete payload equality across its samples. Cross-condition authorized IDs/counts and historical result/group-cell fact fingerprints match exactly; complete payload hashes differ because current-age provenance, saved-group basis and competition-age metadata intentionally changed.

| Handler | Authorized rows | Before median [min–max], ms | After median [min–max], ms |
| --- | ---: | ---: | ---: |
| Individual roster, 30:short | 284 | 64.21 [63.39–70.25] | 66.05 [65.18–79.76] |
| Selected swimmer detail | 82 results | 36.73 [35.09–77.16] | 36.17 [35.29–63.09] |
| Group Times, 29/Y/M/15–16 | 24 | 52.04 [50.21–83.95] | 54.77 [52.54–96.79] |

There is no demonstrated handler speedup. Persistence removes repeated membership interpretation and stabilizes scope; measured request costs retain JSON assignment reads and independent competition calculations.

Separately, twenty birthday-batch runs reset a disposable projection to October 16 and refresh at October 17 05:00 UTC. **6 due rows / 451 club profiles** update in **2.11 ms median [2.06–2.73]**, including the worker's short-lived connection and commits across two clubs. EXPLAIN uses `club_athlete_age_due` for the club/due predicate and the profile identity index for DOB lookup. Tests assert zero age calculations on a day with no birthdays and exactly one committed update across concurrent workers. Resolver tests demonstrate twenty repeated requests for one two-context tuple perform two context evaluations, with reversed context order forming a separate key.

## Uncached warm-browser measurement

Five before visits and five after visits use Chromium 145.0.7632.0, an already-running browser and eight-thread server, 1440×1000 viewport, 50 ms simulated network latency and CPU rate 1. HTTP cache is cleared and disabled between visits; OS/SQLite caches remain warm. Source stays unchanged within each condition. Every visit verifies complete API output against that condition's private baseline and the complete rendered projection. Cross-condition roster IDs and exact historical facts match; the visible-render SHA-256 is identical. No CSP violations or page errors were reported.

| Readiness on direct uncached reload | Before median [range], ms | After median [range], ms |
| --- | ---: | ---: |
| Complete result DOM | 379.40 [371.40–409.60] | 437.80 [390.90–540.50] |
| Complete result paint | 492.00 [465.80–511.70] | 539.00 [500.20–666.90] |
| All-roster DOM | 543.70 [525.80–574.70] | 603.60 [568.70–725.20] |
| Roster frame completion | 577.10 [558.70–607.50] | 636.40 [601.70–758.30] |

Full-result completion on an interactive swimmer selection is 158.40 [142.60–174.20] ms before and 173.90 [158.80–194.80] ms after. The after reload and selection medians are slower in this block; these samples establish no performance gain. All-roster DOM/frame readiness does not establish off-screen card paint under content-visibility. These measurements use 284 swimmers/82 results, distinct from the production warm-browser dataset of 254/88. The after full-result paint median is 539 ms and exceeds 500 ms. No production, mobile, fresh-process or #6/#7 completion claim follows.

## Regression proof

`tests/test_age_projections.py` covers winter/summer 04:59:59→05:00, leap years, cutoff days, December/January, exact multi-year catch-up, stable multi-membership assignments, imported equal-age fallback through both importers, manual/season profile provenance, DOB correction, unknown evidence, remove/re-add and archive/restore, audited recalculation, rollback/concurrent workers, startup crossing the boundary, diagnostic retry, offline migration rollback and exact export collisions/scope. Existing championship examples retain their representative dates/values; fixture setup explicitly establishes intended saved assignments instead of relying on DOB edits to alter membership.

`tests/test_shared_athletes.py` verifies destination assignments use the destination CourseSeason and source assignments/history remain intact. `tests/test_api_contracts.py` retains exact meet-date ages and hidden-entry preservation while requiring saved-group admission.

Real-CSP browser coverage exercises direct/dynamic profile loads, missed-boundary foreground activation, failed age-query retry, duplicate activation suppression, cleanup, stable group labels and a full subsequent day of zero Individual Times birthday requests/DOM mutations. The age query returns authorized numeric projections/freshness without DOB or result history. The full run completed in 637.84 seconds: 644 passed, one skipped, and 160 subtests passed, with one failure in a deliberately minimal ledger-32 fixture lacking the real schema’s `swimmer_url` column. Adding that column retained every original manual/official result assertion; the complete database test file then passed all 18 tests in 1.71 seconds. No application source changed after the full run. The proposed commit separately passed 57 integration tests and all three birthday browser workflows in a disposable checkout.

## Standards review

The independent standards review reported four actionable findings: exact-age export tabs discarded a contributing saved band; equal-age imports lost fallback evidence; startup crossing 05:00 could skip the new day; and a broader standards band could reintroduce swimmers outside a coach's saved-group authorization. Each violated the documented separation of saved assignment, imported evidence and competition age, or the fixed-boundary freshness requirement. Real SQLite regressions reproduced each failure before its fix. Final read-only review found no remaining actionable findings.

## Spec review

The independent specification review reported the same export omission, equal-age fallback loss and startup boundary race, then identified the remaining roster-import identity/name update paths. Those paths now record evidence explicitly. A subsequent writer audit caught manual profile/season saves reusing a DOB-derived value as imported evidence; these now let the DOB projection write the numeric age and retain the original fallback. Transfer inserts also preserve an explicitly unknown imported fallback. It also confirmed the meet authorization interpretation: saved groups control access while meet-date age remains competition data. Final read-only review found no remaining defects in the reviewed fixes and no scope creep.

Review summary: four standards findings and five spec findings, all resolved; the highest severity within each axis was omitted or unauthorized exported swimmers. No findings remain open from either review.
