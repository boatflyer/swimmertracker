from swimresults.clubs.dashboard.queries import dashboard_summary
from swimresults.imports.queries import import_status
from swimresults.athletes.queries import swimmers, swimmer_detail, roster_ages
from swimresults.results.groups.queries import spreadsheet_options, spreadsheet_data
from swimresults.meets.queries import spreadsheet_meet_data
from swimresults.results.relays.queries import relays_data
from swimresults.results.standards.queries import national_standards
from swimresults.shared.commands import CommandError
from swimresults.api.registry import QUERY_SPECS
from swimresults.api.query_serialization import serialize_query_result

HANDLERS = {
    "roster.ages": roster_ages,
    "dashboard.summary": dashboard_summary,
    "import.status": import_status,
    "swimmer.list": swimmers,
    "swimmer.detail": swimmer_detail,
    "group-times.options": spreadsheet_options,
    "group-times.results": spreadsheet_data,
    "meet.entry-sheet": spreadsheet_meet_data,
    "relay.recommendations": relays_data,
    "standards.list": national_standards,
}


def authorize_query(name, access):
    spec = QUERY_SPECS[name]
    if spec.capability not in access.capabilities or (
        access.role == "parent" and access.family_scope not in spec.family_scopes
    ):
        raise CommandError(
            "forbidden",
            "Your account does not have permission to use this feature.",
            403,
        )


def execute_query(connection, name, arguments, access):
    authorize_query(name, access)
    spec = QUERY_SPECS[name]
    arguments = arguments.copy()
    if access.gender and "gender" in spec.inputs:
        arguments.setlist("gender", [access.gender])
    if access.age_group and "age_group" in spec.inputs:
        arguments.setlist("age_group", [access.age_group])
    data = HANDLERS[name](connection, arguments, access)
    return serialize_query_result(name, data)
