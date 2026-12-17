# Registered read queries

Generated from `src/swimresults/api/registry.py` by `uv run python scripts/document_queries.py`.

Versioned GET endpoints listed below uses the existing refreshed Flask session. All successful responses use `{data, error: null, meta: {request_id, effective_scope}}`. Mutations and exports retain their explicit routes and CSRF checks.

Unknown query types return 404; unauthorized sessions 401; disallowed capability/family scope 403; invalid parameters 400; invisible objects 404; oversized selections 422. Errors use `{data: null, error: {code, message, details}, meta: {request_id}}`, including authentication and framework failures.

The dispatcher validates parameters, intersects effective gender/age restrictions, and uses the domain's roster/season rules. It removes restricted identity/token fields from serialization. Responses are private/no-store. Row limits count nested list items after projection; they are response bounds, not database execution budgets.

Group Times uses empty/omitted `gender` for All. Its athlete projection includes `gender`, with each swimmer's classifications kept gender-specific and mixed-view reference rows labeled Male/Female. The dispatcher still replaces unrestricted requests with any effective coach/family gender restriction.

| Endpoint (under `/club/<slug>`) | Capability | Family scopes | Inputs (* required) | Row scope | Maximum nested rows |
| --- | --- | --- | --- | --- | ---: |
| `/api/v1/athletes/ages` | `results.read` | None | `roster_key*` | Selected club seasonal roster and live coach gender/group scope; no family access | 50000 |
| `/api/v1/reports/dashboard` | `dashboard.read` | None | None | Current club; refreshed coach permissions | 50000 |
| `/api/v1/athletes` | `results.read` | results_page | `age_group`, `gender`, `meet_id`, `roster_key`, `search` | Selected club roster intersected with effective gender/age scope | 50000 |
| `/api/v1/athletes/<int:swimmer_id>` | `results.read` | results_page | `age_group`, `course`, `event_name`, `event_search`, `include`, `meet_id`, `pb_only`, `roster_key`, `season_key`, `swimmer_id*` | Same membership and scope as list; invisible ID returns 404 | 50000 |
| `/api/v1/reports/group-times/options` | `results.read` | spreadsheet_all, spreadsheet_group | None | Effective family/coach season, gender and age choices | 50000 |
| `/api/v1/reports/group-times` | `results.read` | spreadsheet_all, spreadsheet_group | `age_group`, `course`, `edit_entries`, `entry_roster`, `gender`, `season`, `season_id` | Selected club roster and participation; family season is authoritative | 50000 |
| `/api/v1/meets/<int:planned_meet_id>/entry-sheet` | `results.read` | None | `age_group`, `gender`, `planned_meet_id*` | Club-owned planned meet and roster; no family access | 50000 |
| `/api/v1/reports/relays` | `relays.read` | None | `age_group*`, `course*`, `gender*`, `relay_type*` | Selected club roster and championship age context | 50000 |
| `/api/v1/standards` | `results.read` | results_page, spreadsheet_all, spreadsheet_group | None | Applied standards for the current club behind results capability | 50000 |
| `/api/v1/meet-results/runs/<int:import_run_id>` | `imports.manage` | None | `import_run_id*` | Exact import ID in the current club namespace; no private review evidence | 50000 |

Meet managers can request `edit_entries=1` on Group Times to include editable meet IDs, empty planned rows and the full event catalog. A meet link supplies `entry_roster` to select the calendar roster independently of the pool course. The entry sheet exposes `can_view` for opening the grid and `can_edit` for saving marks. Once a results file is linked, the sheet returns only recorded individual events within the authorized roster, including DQs. Counts use the same pairs. Group Times omits planned X marks for the entire linked meet, even when the file covers only some swimmers.

Swimmer charts request `/api/v1/athletes/<id>?include=history,standards`; the `history` projection uses the same scoped result rows as `data.results`. `event_name` and `course` select the chart event, while `roster_key` controls membership. Chart PB milestones and age guides are derived in JavaScript; historical age/classification remain server-owned.

Ordinary swimmer `results` and `history` contain eligible official swims only. With `pb_only=true`, `results` may additionally contain the one active coach-entered row for an event/course, identified by `origin: "manual"` and `is_manual_pb: true`; its meet, meet date, source URL and result URL are null. Source audit timestamps and actors are storage metadata and are not serialized.

The `/api/query` gateway and legacy read APIs are removed. Read dispatch lives in `src/swimresults/api/query_service.py`; registered handlers live with athletes, meets, imports, clubs, and results; the HTTP dispatcher never calls Flask handlers or replaces request arguments. `/admin/diagnostics/metrics` remains an owner operational endpoint outside the tenant data gateway.

Standards presentation: every applied achievement in `standards.list` and swimmer history carries explicit `appearance` (`color`, `bold`, `italic`, `underline`) for both references and club collections. Resolved result/Group Times cell appearance includes color inheritance and qualification emphasis. Clients render the supplied metadata instead of inferring a palette from the label or collection source.

Roster current ages: `roster.ages` returns scoped swimmer IDs, numeric ages, source/calculation date and freshness, plus server `age_day`; it denies family access, excludes DOB and history, and never writes. Roster profiles refresh only while visible and retry stale/failed reads. Individual Times uses saved seasonal groups without a birthday timer. Athlete list/detail include saved group basis metadata and separately named eligibility evidence; competition projections use `competition_age` separately from current numeric age and saved `group_age`.

Historical achievements: main result and history-swim standard fields use the swim date’s championship-based seasonal age group and archived published edition, with explicit club corrections limited to their inclusive applicable seasons. `standards_basis` carries that evidence and applicable IDs/revisions in `club_versions`. Group Times and exports use the selected sheet’s applicable cuts and saved roster age groups for both meet times and Previous Bests. Group Times cells expose the comparison directly and include `standard_seconds` and `next_standard` for inspector gaps. Athlete results expose live evaluations separately in `current_comparison`, with `club_achievements` for current club badges. Analysis reference arrays remain current; manual previous bests have `standards_basis.kind=current_comparison`. See [historical standards](historical-standards.md).
