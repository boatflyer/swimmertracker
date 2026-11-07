# Issue tracker: GitHub

Engineering tickets, specs and the active backlog live in GitHub Issues for `boatflyer/fmc-swim-tracker`. Use the `gh` CLI inside this checkout.

GitHub Issues is the sole active backlog; issue state records completion and labels record triage. `docs/bugs.md` links to GitHub, and `docs/bug_plan.md` preserves historical acceptance criteria and regression plans. Link relevant historical plans and audits from issues.

When completing a requested issue, record a terse root-cause/fix/touched-files note and concrete regression evidence, then close it as completed. A broad smoke test alone does not establish completion.

## Operations

- Create: `gh issue create --title "..." --body-file <file>`.
- Read: `gh issue view <number> --json number,title,body,labels,comments`.
- List: `gh issue list --state open --json number,title,body,labels`.
- Comment: `gh issue comment <number> --body-file <file>`.
- Label: `gh issue edit <number> --add-label "..."`.
- Remove label: `gh issue edit <number> --remove-label "..."`.
- Close: `gh issue close <number>` after recording the outcome.

Use actual newlines in body files. Follow the repo's existing authorization rules for publishing and messaging.

When a skill says "publish to the issue tracker", create a GitHub issue. When it says "fetch the relevant ticket", read the referenced GitHub issue.

## Pull requests as a triage surface

**PRs as a request surface: no.**

## Wayfinding operations

A map is one issue labelled `wayfinder:map`, containing Notes, Decisions-so-far, Fog, and an ordered task list of child issues.

Child issues carry `wayfinder:<type>` labels: `research`, `prototype`, `grilling`, or `task`. Put `Part of #<map>` at the top of each child's body.

Record dependencies as `Blocked by: #<number>, #<number>`. An issue is unblocked when every blocker is closed. Choose the first open, unblocked, unassigned child in map order.

Claim with `gh issue edit <number> --add-assignee @me` before working. Resolve by recording the answer, closing the child, and adding a concise answer and issue link to the map's Decisions-so-far.
