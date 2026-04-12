# Swimresults Architecture Handoff

Date: 2026-04-11

## Purpose

This handoff captures the whole-app design direction so future work is structured and not incremental spaghetti. It is intended for cross-checking with another AI or engineer.

## Product Direction

- Primary objective: coach-first workflow that is fast, reliable, and safe for parent read-only sharing.
- Current product pillars:
  - Results app
  - Spreadsheet app
  - HY3 ingest and sandbox
  - Standards classification (national and Illinois)
  - Scoped parent share links
- Long-term direction: support multi-club operation without rewriting the core.

## Current State Summary

- Core runtime is centralized in one Flask module that mixes routing, auth, SQL, business logic, and response shaping.
- Intake logic is modularized (FMC, HY3, standards, GoMotion), but schema governance is still ad hoc.
- Parent scope controls exist and are working (results-only, spreadsheet-all, spreadsheet-group).
- Test baseline exists, but route/auth/integration coverage is not yet at the same maturity as parser/business-helper tests.
- Deployment docs exist, but production hardening and migration governance need to be formalized.

## Main Risks If We Continue Incremental Edits

- High coupling in the monolith increases regression risk for every new feature.
- SQL logic scattered in route handlers makes changes expensive and error-prone.
- Runtime schema patching can cause drift and startup surprises.
- Frontend tightly depends on implicit API payload shape.
- Security controls (secrets handling, CSRF, throttling, auditing) are incomplete.
- Performance-sensitive flows do too much Python-side post-processing.

## Non-Negotiable Design Principles

- Separate concerns before adding more features.
- Preserve behavior while extracting structure.
- Give each query/domain a clear owner.
- Treat API contracts as stable interfaces.
- Enforce security defaults, not optional hardening.
- Require observability and rollback paths for each phase.

## Target Architecture (Incremental)

- App layer:
  - Flask app factory and route registration only.
- Auth/access layer:
  - Coach auth, session management, parent scope enforcement.
- Domain services:
  - Swimmer aggregation
  - Standards classification
  - Spreadsheet composition
  - Share-link lifecycle
- Data access layer:
  - Repository modules per aggregate/query family.
- Intake layer:
  - FMC, HY3, standards, GoMotion ingestion with explicit transaction boundaries.
- Infrastructure layer:
  - Config management, migrations, logging, health checks.

## Phased Priority Plan

### Phase 1: Structural Refactor Baseline (Highest Priority)

- Extract boundaries from the monolith with no behavior change.
- Move auth/share-link logic to dedicated service + repository.
- Move swimmer and spreadsheet query logic to repositories.
- Freeze non-critical feature additions during this phase.

Exit criteria:
- Existing behavior unchanged.
- Existing tests pass.
- New parity checks pass for critical routes/APIs.

### Phase 2: Data Reliability and Security Hardening

- Introduce migration system and schema version tracking.
- Enforce database startup settings (WAL, busy timeout, foreign keys).
- Add explicit transaction boundaries for multi-step writes.
- Move coach credentials to environment-backed config.
- Add CSRF for state-changing browser routes.
- Add throttling/rate limits for sensitive auth/share flows.
- Add minimal audit log for privileged actions.

Exit criteria:
- Migration drill from older DB passes.
- Write consistency verified under failure simulation.
- Security checks pass for auth/share flows.

### Phase 3: API Contracts and Quality Gates

- Define schema contracts for key endpoints.
- Add contract tests for frontend-consumed responses.
- Expand auth/route matrix tests across coach/parent/anonymous states.
- Add integration tests for scheduler retry/cooldown behavior.
- Enforce CI gates with test pass and coverage minimums.

Exit criteria:
- Frontend and backend can evolve with controlled compatibility.
- Critical paths are covered by unit + integration + route tests.

### Phase 4: Performance and Operational Readiness

- Profile spreadsheet and swimmer detail endpoints.
- Push hot filtering/aggregation into SQL where practical.
- Reduce Python in-memory processing in heavy payload builders.
- Add structured logs and health endpoint.
- Add basic operational metrics for sync and request latency.

Exit criteria:
- Target latency budgets met for representative datasets.
- On-call style diagnosis is possible from logs/health signals.

### Phase 5: Multi-Club and Product Expansion

- Introduce stronger tenant-aware config/branding.
- Add richer admin workflows only inside extracted module boundaries.
- Continue feature growth without touching monolith hotspots.

Exit criteria:
- New product features do not increase architectural coupling.

## Data and Schema Strategy

- Keep SQLite for current horizon; stabilize governance first.
- Stop runtime schema mutation as the default path.
- Manage changes through explicit migrations and version checks.
- Add missing indexes for known hot paths and validate with query plans.
- Treat cross-database dependencies as explicit integration contracts.

## Security and Access Strategy

- No hardcoded secrets in source.
- Parent access always enforced server-side by scope.
- CSRF enabled for all state-changing browser actions.
- Rate limiting on login/share endpoints.
- Audit records for create/revoke/auth events.

## Testing and CI Strategy

- Unit tests:
  - mapping/classification/helpers.
- Integration tests:
  - auth/session rules
  - DB transaction/migration behavior
  - scheduler retry and cooldown logic.
- Route tests:
  - full role matrix and scope restrictions.
- Contract tests:
  - API payload shape and required fields.
- CI gates:
  - required test pass
  - coverage threshold
  - lint/type checks for changed surfaces.

## Delivery Governance

- Two-week phases with explicit go/no-go checkpoints.
- No phase crossover without exit criteria.
- Parity tests required after each extraction slice.
- Ownership by module to reduce cross-cutting edits.

## Open Questions For Cross-Checking With Another AI

- Is SQLite still the best fit for expected 12-month concurrency and scale?
- Should auth/share metadata stay in the results DB or move to a dedicated auth store?
- What migration framework gives the best balance of simplicity and safety here?
- Where should standards classification run for best performance and testability?
- How strict should response schemas be to balance velocity and safety?
- What is the best strategy to reduce spreadsheet payload memory pressure?

## Anti-Patterns To Avoid

- Adding new business logic directly in monolith route handlers.
- Mixing auth checks, SQL, and response formatting in one function.
- Runtime schema edits without migration artifacts.
- Frontend dependence on undocumented incidental backend fields.
- Feature additions that bypass phase gates.

## Immediate Next Sprint Recommendation

- Extract auth/share-link service and repositories from the monolith.
- Extract swimmer and spreadsheet repositories with no SQL semantic changes.
- Add migration scaffold and schema version bootstrap.
- Add auth matrix regression tests.
- Add CI test + coverage pipeline.

## Definition of Success

- Change velocity increases while regression rate decreases.
- New work lands in modular boundaries, not monolith hotspots.
- Incidents are diagnosable via logs/health/metrics.
- Parent scope remains secure across tested routes.
- Multi-club expansion remains evolutionary, not rewrite-driven.