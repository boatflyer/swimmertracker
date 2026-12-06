from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
from swimresults.api.registry import QUERY_SPECS, API_PATHS


def render() -> str:
    lines = ["# Registered read queries", "", "Generated from `src/swimresults/api/registry.py` by `uv run python scripts/document_queries.py`.", "",
             "Versioned GET endpoints listed below uses the existing refreshed Flask session. All successful responses use `{data, error: null, meta: {request_id, effective_scope}}`. Mutations and exports retain their explicit routes and CSRF checks.", "",
             "Unknown query types return 404; unauthorized sessions 401; disallowed capability/family scope 403; invalid parameters 400; invisible objects 404; oversized selections 422. Errors use `{data: null, error: {code, message, details}, meta: {request_id}}`, including authentication and framework failures.", "",
             "The dispatcher validates parameters, intersects effective gender/age restrictions, and uses the domain's roster/season rules. It removes restricted identity/token fields from serialization. Responses are private/no-store. Row limits count nested list items after projection; they are response bounds, not database execution budgets.", "",
             "Group Times uses empty/omitted `gender` for All. Its athlete projection includes `gender`, with each swimmer's classifications kept gender-specific and mixed-view reference rows labeled Male/Female. The dispatcher still replaces unrestricted requests with any effective coach/family gender restriction.", "",
             "| Endpoint (under `/club/<slug>`) | Capability | Family scopes | Inputs (* required) | Row scope | Maximum nested rows |", "| --- | --- | --- | --- | --- | ---: |"]
    for item in QUERY_SPECS.values():
        lines.append(f"| `{API_PATHS[item.name]}` | `{item.capability}` | {', '.join(sorted(item.family_scopes)) or 'None'} | {', '.join('`'+name+('*' if name in item.required else '')+'`' for name in sorted(item.inputs)) or 'None'} | {item.row_scope} | {item.maximum_rows} |")
    lines += ["", "Swimmer charts request `/api/v1/athletes/<id>?include=history,standards`; the `history` projection uses the same scoped result rows as `data.results`. `event_name` and `course` select the chart event, while `roster_key` controls membership. Chart PB milestones and age guides are derived in JavaScript; historical age/classification remain server-owned.", "",
              "Ordinary swimmer `results` and `history` contain eligible official swims only. With `pb_only=true`, `results` may additionally contain the one active coach-entered row for an event/course, identified by `origin: \"manual\"` and `is_manual_pb: true`; its meet, meet date, source URL and result URL are null. Source audit timestamps and actors are storage metadata and are not serialized.", "",
              "The `/api/query` gateway and legacy read APIs are removed. Read dispatch lives in `src/swimresults/api/query_service.py`; registered handlers live with athletes, meets, imports, clubs, and results; the HTTP dispatcher never calls Flask handlers or replaces request arguments. `/admin/diagnostics/metrics` remains an owner operational endpoint outside the tenant data gateway."]
    lines += ["", 'Standards presentation: every applied achievement in `standards.list` and swimmer history carries explicit `appearance` (`color`, `bold`, `italic`, `underline`) for both references and club collections. Resolved result/Group Times cell appearance includes color inheritance and qualification emphasis. Clients render the supplied metadata instead of inferring a palette from the label or collection source.']
    lines += ["", "Roster current ages: `roster.ages` returns scoped swimmer IDs, numeric ages, source/calculation date and freshness, plus server `age_day`; it denies family access, excludes DOB and history, and never writes. Roster profiles refresh only while visible and retry stale/failed reads. Individual Times uses saved seasonal groups without a birthday timer. Athlete list/detail include saved group basis metadata and separately named eligibility evidence; competition projections use `competition_age` separately from current numeric age and saved `group_age`."]
    lines += ["", "Historical achievements: main result and history-swim standard fields use the swim date’s championship-based seasonal age group and archived published edition, with explicit club corrections limited to their inclusive applicable seasons. `standards_basis` carries that evidence and applicable IDs/revisions in `club_versions`. Group Times and exports use the selected sheet’s applicable cuts and saved roster age groups for both meet times and Previous Bests. Group Times cells expose the comparison directly and include `standard_seconds` and `next_standard` for inspector gaps. Athlete results expose live evaluations separately in `current_comparison`, with `club_achievements` for current club badges. Analysis reference arrays remain current; manual previous bests have `standards_basis.kind=current_comparison`. See [historical standards](historical-standards.md)."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    Path(__file__).resolve().parents[1].joinpath("docs/query-api.md").write_text(render())
