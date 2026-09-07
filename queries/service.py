from dashboard.repository import fetch_dashboard_snapshot
from dashboard.service import build_dashboard_summary
from imports.repository import list_import_runs_by_ids
from shared.commands import CommandError
from . import application
from .registry import QUERY_SPECS
from .serialization import serialize_query_result

HANDLERS = {
    'swimmer.list':application.swimmers, 'swimmer.detail':application.swimmer_detail,
    'group-times.options':application.spreadsheet_options, 'group-times.results':application.spreadsheet_data,
    'meet.entry-sheet':application.spreadsheet_meet_data, 'relay.recommendations':application.relays_data,
    'standards.list':application.national_standards,
}


def _row_count(value):
    if isinstance(value,list):
        return len(value)+sum(_row_count(v) for v in value)
    if isinstance(value,dict):
        return sum(_row_count(v) for v in value.values())
    return 0


def execute_query(connection, name, arguments, access):
    spec=QUERY_SPECS[name]
    if spec.capability not in access.capabilities or (access.role=='parent' and access.family_scope not in spec.family_scopes):
        raise CommandError('forbidden','Your account does not have permission to use this feature.',403)
    arguments=arguments.copy()
    if access.gender and 'gender' in spec.inputs:
        arguments.setlist('gender',[access.gender])
    if access.age_group and 'age_group' in spec.inputs:
        arguments.setlist('age_group',[access.age_group])
    if name=='dashboard.summary':
        data=build_dashboard_summary(connection,club_slug=access.club_slug,fetch_snapshot_fn=fetch_dashboard_snapshot,
                                     can_upload='imports.manage' in access.capabilities,is_admin_or_owner=access.role=='admin')
    elif name=='import.status':
        rows=list_import_runs_by_ids(connection,[int(arguments['import_run_id'])])
        if not rows:
            raise CommandError('not_found','Import not found.',404)
        data={key:rows[0][key] for key in ('import_run_id','source_kind','source_file','status','meet_name','swimmer_rows','results_written','created_at','completed_at')}
    else:
        data=HANDLERS[name](connection,arguments,access)
    data=serialize_query_result(name,data)
    if _row_count(data)>spec.maximum_rows:
        raise CommandError('query_limit','This selection is too large. Choose a smaller roster or result filter.',422)
    return data
