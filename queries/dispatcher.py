from flask import current_app, g, jsonify, make_response, request
from infra.request_db import get_results_db
from imports.repository import list_import_runs_by_ids
from dashboard.repository import fetch_dashboard_snapshot
from dashboard.service import build_dashboard_summary
from .access import AccessContext
from .registry import QUERY_SPECS
from .schemas import QueryInput
from .serialization import serialize_query_result


def _row_count(value):
    if isinstance(value, list):
        return len(value) + sum(_row_count(item) for item in value)
    if isinstance(value, dict):
        return sum(_row_count(item) for item in value.values())
    return 0


def register_query_routes(app):
    @app.get("/api/query/<query_type>")
    def query(query_type):
        spec = QUERY_SPECS.get(query_type)
        if spec is None:
            return jsonify(error="Query not found", code="not_found"), 404
        access = AccessContext.from_request()
        g.query_access = access
        if spec.capability not in access.capabilities or (access.role == "parent" and access.family_scope not in spec.family_scopes):
            return jsonify(error="Your account does not have permission to use this feature.", code="forbidden"), 403
        try:
            inputs = QueryInput.parse(request.args, spec)
        except ValueError as exc:
            return jsonify(error=str(exc), code="invalid_query"), 400
        arguments = inputs.arguments()
        if access.gender and "gender" in spec.inputs:
            arguments.setlist("gender", [access.gender])
        if access.age_group and "age_group" in spec.inputs:
            arguments.setlist("age_group", [access.age_group])
        request.args = arguments
        if query_type == "dashboard.summary":
            data = build_dashboard_summary(get_results_db(), club_slug=access.club_slug, fetch_snapshot_fn=fetch_dashboard_snapshot,
                                           can_upload="imports.manage" in access.capabilities, is_admin_or_owner=access.role == "admin")
        elif query_type == "import.jobs":
            from imports.repository import list_jobs
            from infra.request_db import current_tenant
            from pathlib import Path
            jobs = list_jobs(get_results_db(), current_tenant().database_slug, [int(value) for value in arguments.getlist("job_id") if value])
            for job in jobs:
                job["source_file"] = Path(job["source_file"]).name
            data = {"jobs": jobs}
        elif query_type == "import.status":
            rows = list_import_runs_by_ids(get_results_db(), [int(arguments["import_run_id"])])
            if not rows:
                return jsonify(error="Import not found", code="not_found"), 404
            data = {key: rows[0][key] for key in ("import_run_id", "source_kind", "source_file", "status", "meet_name", "swimmer_rows", "results_written", "created_at", "completed_at")}
        else:
            handler = current_app.config["QUERY_HANDLERS"][query_type]
            kwargs = {key: int(arguments[key]) for key in ("swimmer_id", "planned_meet_id") if key in spec.required}
            response = make_response(handler(**kwargs))
            data = response.get_json()
            if response.status_code >= 400:
                return jsonify(error=(data or {}).get("error", "Query failed"), code="not_found" if response.status_code == 404 else "invalid_query"), response.status_code
        data = serialize_query_result(query_type, data)
        if _row_count(data) > spec.maximum_rows:
            return jsonify(error="This selection is too large. Choose a smaller roster or result filter.", code="query_limit"), 422
        response = jsonify(query=query_type, data=data, meta={"effective_scope": {"club": access.club_slug, "gender": access.gender, "age_group": access.age_group, "season_id": access.season_id}})
        response.headers["Cache-Control"] = spec.cache_policy
        return response
