import json
from flask import request
from werkzeug.datastructures import MultiDict

from api.http import success
from infra.request_db import get_results_db
from shared.commands import CommandError
from .access import AccessContext
from .registry import QUERY_SPECS, API_PATHS
from .schemas import QueryInput
from .service import execute_query


def register_query_routes(app):
    def query(query_type, **path_values):
        access = AccessContext.from_request()
        arguments = MultiDict(request.args)
        for name, value in path_values.items():
            if name in arguments:
                raise CommandError('invalid_query', f'{name} belongs in the resource path.')
            arguments.setlist(name, [str(value)])
        try:
            inputs = QueryInput.parse(arguments, QUERY_SPECS[query_type])
        except ValueError as error:
            raise CommandError('invalid_query', str(error)) from error
        response, status = success(execute_query(get_results_db(), query_type, inputs.arguments(), access))
        payload = response.get_json()
        payload['meta']['effective_scope'] = {'club':access.club_slug,'gender':access.gender,'age_group':access.age_group,'season_id':access.season_id}
        response.set_data(json.dumps(payload))
        return response, status

    for name,path in API_PATHS.items():
        app.get(path, endpoint='query', defaults={'query_type': name})(query)
