# Registered read queries

Generated from `queries/registry.py` by `uv run python scripts/document_queries.py`.

`GET /club/<slug>/api/query/<query_type>` uses the existing refreshed Flask session. All successful responses use `{query, data, meta: {effective_scope}}`. Mutations and exports retain their explicit routes and CSRF checks.

Unknown query types return 404; unauthorized sessions 401; disallowed capability/family scope 403; invalid parameters 400; invisible objects 404; oversized selections 422. Errors contain `error` and `code` after dispatch. Authentication errors originate at the existing auth guard.

The dispatcher validates parameters, intersects effective gender/age restrictions, and uses the domain's roster/season rules. It removes restricted identity/token fields from serialization. Responses are private/no-store. Row limits count nested list items after projection; they are response bounds, not database execution budgets.

| Query | Capability | Family scopes | Inputs (* required) | Row scope | Maximum nested rows |
| --- | --- | --- | --- | --- | ---: |
| `dashboard.summary` | `dashboard.read` | None | None | Current club; refreshed coach permissions | 50000 |
| `swimmer.list` | `results.read` | results_page | `age_group`, `gender`, `roster_key`, `search` | Selected club roster intersected with effective gender/age scope | 50000 |
| `swimmer.detail` | `results.read` | results_page | `age_group`, `course`, `event_name`, `event_search`, `include`, `meet_id`, `pb_only`, `roster_key`, `season_key`, `swimmer_id*` | Same membership and scope as list; invisible ID returns 404 | 50000 |
| `group-times.options` | `results.read` | spreadsheet_all, spreadsheet_group | None | Effective family/coach season, gender and age choices | 50000 |
| `group-times.results` | `results.read` | spreadsheet_all, spreadsheet_group | `age_group`, `course`, `gender`, `season`, `season_id` | Selected club roster and participation; family season is authoritative | 50000 |
| `meet.entry-sheet` | `results.read` | None | `age_group`, `gender`, `planned_meet_id*` | Club-owned planned meet and roster; no family access | 50000 |
| `relay.recommendations` | `relays.read` | None | `age_group*`, `gender*`, `relay_type*`, `season*` | Selected club roster and championship age context | 50000 |
| `standards.list` | `results.read` | results_page, spreadsheet_all, spreadsheet_group | None | Public reference dimensions behind results capability | 50000 |
| `import.jobs` | `imports.manage` | None | `job_id` | Current club durable file status; no artifacts or identity decisions | 50000 |
| `import.status` | `imports.manage` | None | `import_run_id*` | Exact import ID in the current club namespace; no private review evidence | 50000 |

Swimmer charts request `swimmer.detail?swimmer_id=<id>&include=history,standards`; the `history` projection uses the same scoped result rows as `data.results`. `event_name` and `course` select the chart event, while `roster_key` controls membership. Chart PB milestones and age guides are derived in JavaScript; historical age/classification remain server-owned.

The legacy swimmer, analysis, spreadsheet, relay and national-standards GET APIs are removed. `/admin/diagnostics/metrics` remains an owner operational endpoint outside the tenant data gateway.
