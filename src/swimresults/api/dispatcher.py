import hashlib
import json
from flask import request
from werkzeug.datastructures import MultiDict

from swimresults.api.http import success
from swimresults.platform.request_db import get_results_db
from swimresults.shared.commands import CommandError
from swimresults.api.access import AccessContext
from swimresults.api.registry import QUERY_SPECS, API_PATHS
from swimresults.api.schemas import QueryInput
from swimresults.api.query_service import authorize_query, execute_query


def register_query_routes(app):
    def query(query_type, **path_values):
        access = AccessContext.from_request()
        authorize_query(query_type, access)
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
        data = execute_query(get_results_db(), query_type, inputs.arguments(), access)
        response, _ = success(
            data,
            meta={
                "effective_scope": {
                    "club": access.club_slug,
                    "gender": access.gender,
                    "age_group": access.age_group,
                    "season_id": access.season_id,
                }
            },
        )
        if query_type == "standards.list":
            response.set_etag(hashlib.sha256(json.dumps(data, sort_keys=True).encode()).hexdigest())
            response.make_conditional(request)
        return response, response.status_code

    for name, path in API_PATHS.items():
        app.get(path, endpoint="query", defaults={"query_type": name})(query)
