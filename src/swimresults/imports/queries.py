from swimresults.shared.commands import CommandError
from .repository import list_import_runs_by_ids


def import_status(connection, arguments, access):
    rows = list_import_runs_by_ids(connection, [int(arguments["import_run_id"])])
    if not rows:
        raise CommandError("not_found", "Import not found.", 404)
    return {
        key: rows[0][key]
        for key in (
            "import_run_id",
            "source_kind",
            "source_file",
            "status",
            "meet_name",
            "swimmer_rows",
            "results_written",
            "created_at",
            "completed_at",
        )
    }
