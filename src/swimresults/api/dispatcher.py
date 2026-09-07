from flask import request
from werkzeug.datastructures import MultiDict

from swimresults.api.http import success
from swimresults.platform.request_db import get_results_db
from swimresults.shared.commands import CommandError
from swimresults.api.access import AccessContext
from swimresults.api.registry import QUERY_SPECS, API_PATHS
from swimresults.api.schemas import QueryInput
from swimresults.api.query_service import execute_query


def register_query_routes(app):
    def query(query_type, **path_values):
        access = AccessContext.from_request()
        arguments = MultiDict(request.args)
        for name, value in path_values.items():
            if name in arguments:
                raise CommandError(
                    "invalid_query", f"{name} belongs in the resource path."
                )
            arguments.setlist(name, [str(value)])
        try:
            inputs = QueryInput.parse(arguments, QUERY_SPECS[query_type])
        except ValueError as error:
            raise CommandError("invalid_query", str(error)) from error
        return success(
            execute_query(get_results_db(), query_type, inputs.arguments(), access),
            meta={
                "effective_scope": {
                    "club": access.club_slug,
                    "gender": access.gender,
                    "age_group": access.age_group,
                    "season_id": access.season_id,
                }
            },
        )

    for name, path in API_PATHS.items():
        app.get(path, endpoint="query", defaults={"query_type": name})(query)
