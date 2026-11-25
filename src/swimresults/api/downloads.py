from flask import Response
from werkzeug.utils import secure_filename

from swimresults.admin.audit.service import record_audit_event


def download_response(data: bytes, *, filename: str, mimetype: str, audit_action: str, audit_description: str, audit_metadata: dict) -> Response:
    response = Response(data, mimetype=mimetype)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{secure_filename(filename)}"'
    )
    record_audit_event(
        audit_action, audit_description, category="data_export",
        status_code=response.status_code, metadata={**audit_metadata, "outcome": "Generated"},
    )
    return response
