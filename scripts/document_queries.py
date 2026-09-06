from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from queries.registry import QUERY_SPECS


def render() -> str:
    lines = ["# Registered read queries", "", "Generated from `queries/registry.py` by `uv run python scripts/document_queries.py`.", "",
             "`GET /club/<slug>/api/query/<query_type>` uses the existing refreshed Flask session. All successful responses use `{query, data, meta: {effective_scope}}`. Mutations and exports retain their explicit routes and CSRF checks.", "",
             "Unknown query types return 404; unauthorized sessions 401; disallowed capability/family scope 403; invalid parameters 400; invisible objects 404; oversized selections 422. Errors contain `error` and `code` after dispatch. Authentication errors originate at the existing auth guard.", "",
             "The dispatcher validates parameters, intersects effective gender/age restrictions, and uses the domain's roster/season rules. It removes restricted identity/token fields from serialization. Responses are private/no-store. Row limits count nested list items after projection; they are response bounds, not database execution budgets.", "",
             "| Query | Capability | Family scopes | Inputs (* required) | Row scope | Maximum nested rows |", "| --- | --- | --- | --- | --- | ---: |"]
    for item in QUERY_SPECS.values():
        lines.append(f"| `{item.name}` | `{item.capability}` | {', '.join(sorted(item.family_scopes)) or 'None'} | {', '.join('`'+name+('*' if name in item.required else '')+'`' for name in sorted(item.inputs)) or 'None'} | {item.row_scope} | {item.maximum_rows} |")
    lines += ["", "Swimmer charts request `swimmer.detail?swimmer_id=<id>&include=history,standards`; the `history` projection uses the same scoped result rows as `data.results`. `event_name` and `course` select the chart event, while `roster_key` controls membership. Chart PB milestones and age guides are derived in JavaScript; historical age/classification remain server-owned.", "",
              "The legacy swimmer, analysis, spreadsheet, relay and national-standards GET APIs are removed. `/admin/diagnostics/metrics` remains an owner operational endpoint outside the tenant data gateway."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    Path(__file__).resolve().parents[1].joinpath("docs/query-api.md").write_text(render())
