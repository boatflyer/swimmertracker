from flask import Response
from werkzeug.utils import secure_filename


def download_response(data: bytes, *, filename: str, mimetype: str) -> Response:
    response = Response(data, mimetype=mimetype)
    response.headers["Content-Disposition"] = (
        f'attachment; filename="{secure_filename(filename)}"'
    )
    return response
