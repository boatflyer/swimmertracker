# Multi-club isolation

Every tenant page/query/mutation requires `/club/<slug>/…`. `SwimLib.clubUrl()` supplies that prefix in the browser. Bare tenant data APIs fail closed. Global `/login` and `/signup` are entry pages; `/admin/…` is the separately authorized control plane.

## Identity and scope

- Public slug: editable URL identity.
- Namespace: stable private source-directory identity.
- `club_id`: server-derived numeric data ownership.
- Canonical `athlete_id`: shared factual identity.
- Club-local `swimmer_id`, `meet_id`, roster and planned-meet IDs: preserved UI references; never treated as global identity.

`get_results_db()` opens one connection per request. `src/swimresults/platform/club_namespace.py` installs temporary views/triggers over shared tables for the resolved numeric club. There are no physical `club_<namespace>__*` tables after migration 29. New-club provisioning creates the Archive row, not a new schema.

Ordinary repositories use scoped logical views. Only explicitly global owner/control repositories may query `main` facts/relations. SQLite does not provide native row-level security here: the resolved access context, scoped view definitions, composite foreign keys and cross-club tests form the enforcement boundary.

## Results and transfers

A club sees its own source contributions plus explicit `result_grants`. Sharing an athlete's canonical identity alone grants no times. Transfers are system-owner operations with a required destination season roster and explicit choice between membership-only and currently visible historical results. Grants are snapshots, do not copy result facts, and do not include future results. Origin history remains visible to the origin.

Private source paths and identity evidence do not travel through the grant projection. Coach/family gender, age, season and roster restrictions still apply after club visibility is resolved. An out-of-scope object ID returns 404.

Meet deletion removes the exact source/meet contribution from the current club. Other sources and grants remain supported by canonical facts. The global Admin Console links each club's read-only “Unlinked Results” report; a missing planning link is not proof that its factual result should be deleted.

Manual previous bests are result facts with `origin='manual'`, but visibility is supplied by exactly one club-owned `result_sources` row keyed to the local swimmer. Their canonical meet, local meet and source URLs are null, and transfer preview/grant queries accept official facts only. Another club sharing the canonical athlete cannot see or supersede the origin club's manual result.

## Club lifecycle

Creation and Archive provisioning are transactional. Rename changes public routing/configuration without renaming stored facts or directories. Retirement removes accounts and routes, marks `clubs.retired_at`, and preserves referenced historical data. The default club remains protected from retirement. Registry refresh and account refresh enforce changes for existing sessions.

Global `/login` accepts email and password once. One matching eligible membership opens its club directly; multiple credential-matching memberships require a club choice before the authenticated session is created. Retired `/club/<slug>/login` bookmarks redirect to the global form while preserving a safe club destination. Signup starts with a club chooser; that club's email-domain and approval rules remain authoritative. Family links continue directly to their club-bound access flow.

See [architecture](architecture.md), [schema](db_schema.md), [security](security.md), and [the visual report](structural-reform.html).
