# Domain docs

## Layout and reading rules

This repo uses a single-context layout:

- `GLOSSARY.md` at the repo root defines domain vocabulary.
- `docs/adr/` holds architecture decision records.

Before domain exploration, read the glossary and ADRs relevant to the task. If these files do not exist, proceed silently. Domain-modeling creates them when terms or decisions are resolved; setup does not create placeholders.

Continue following the task-specific reading rules in `AGENTS.md`.

## Vocabulary and decisions

Use glossary terms in issue titles, proposals, hypotheses, and tests. Reconsider unfamiliar synonyms; record genuine vocabulary gaps for domain-modeling.

Surface conflicts with an existing ADR explicitly, naming the ADR and explaining why reopening the decision may be justified.
