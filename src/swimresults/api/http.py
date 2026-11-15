from hashlib import sha256
from uuid import uuid4

from flask import current_app, g, jsonify, request

from swimresults.shared.commands import CommandError
from swimresults.shared.web_security import is_valid_csrf_request


def is_api_request():
    return request.endpoint != "demo" and (
        "/api/v1/" in request.path or request.path.endswith("/api/v1")
    )


class _PreparedData:
    def __init__(self, data):
        self.encoded = current_app.json.dumps(data, sort_keys=True, separators=(",", ":"))
        self.etag = sha256(self.encoded.encode("utf-8")).hexdigest()


def encode_data(data):
    return _PreparedData(data)


def success(data, status=200, *, meta=None):
    response_meta = dict(meta or {})
    response_meta["request_id"] = g.api_request_id
    if isinstance(data, _PreparedData):
        response = current_app.response_class(
            '{"data":' + data.encoded + ',"error":null,"meta":'
            + current_app.json.dumps(response_meta) + '}\n',
            mimetype="application/json",
        )
    else:
        response = jsonify(data=data, error=None, meta=response_meta)
    response._api_envelope = True
    return response, status


def json_command(*, csrf_enabled=True):
    if not is_valid_csrf_request(enabled=csrf_enabled):
        raise CommandError("csrf_invalid", "Refresh the page and try again.", 403)
    if not request.is_json:
        raise CommandError(
            "unsupported_media_type", "Send an application/json object.", 415
        )
    data = request.get_json()
    if not isinstance(data, dict):
        raise CommandError("invalid_command", "Send a JSON object.")
    return data


def idempotency_key():
    key = request.headers.get("Idempotency-Key", "")
    if (
        not 8 <= len(key) <= 128
        or not key.isascii()
        or not all(c.isalnum() or c in "-_." for c in key)
    ):
        raise CommandError(
            "idempotency_key_required",
            "Provide an Idempotency-Key of 8–128 letters, numbers, dots, underscores or hyphens.",
        )
    return key


def register_api_http(app):
    @app.before_request
    def api_request_context():
        if is_api_request():
            g.api_request_id = getattr(g, "request_id", None) or uuid4().hex

    @app.errorhandler(CommandError)
    def command_error(error):
        if not is_api_request():
            return str(error), error.status
        return jsonify(
            error={"code": error.code, "message": str(error), "details": error.details}
        ), error.status

    @app.after_request
    def api_response(response):
        if not is_api_request():
            return response
        request_id = getattr(g, "api_request_id", None) or uuid4().hex
        response.headers["X-Request-ID"] = request_id
        response.headers["Cache-Control"] = (
            "private, no-cache" if request.endpoint == "query"
            and (request.view_args or {}).get("query_type") == "standards.list"
            and response.status_code < 400 else "private, no-store"
        )
        response.vary.add("Cookie")
        if response.status_code == 304:
            return response
        if response.status_code < 400 and response.is_json and not getattr(response, "_api_envelope", False):
            payload = response.get_json()
            if not isinstance(payload, dict) or set(payload) != {
                "data",
                "error",
                "meta",
            }:
                response.set_data(
                    app.json.dumps(
                        {
                            "data": payload,
                            "error": None,
                            "meta": {"request_id": request_id},
                        }
                    )
                )
        if response.status_code >= 400:
            payload = response.get_json(silent=True) or {}
            error = payload.get("error")
            if not isinstance(error, dict):
                codes = {
                    400: "invalid_request",
                    401: "unauthenticated",
                    403: "forbidden",
                    404: "not_found",
                    405: "method_not_allowed",
                    409: "conflict",
                    412: "stale_revision",
                    413: "upload_too_large",
                    415: "unsupported_media_type",
                    422: "validation_failed",
                    429: "rate_limited",
                    500: "internal_error",
                }
                error = {
                    "code": codes.get(response.status_code, "request_failed"),
                    "message": error
                    if isinstance(error, str) and response.status_code < 500
                    else (
                        "The request could not be completed."
                        if response.status_code >= 500
                        else response.status
                    ),
                    "details": {},
                }
            response.set_data(
                app.json.dumps(
                    {"data": None, "error": error, "meta": {"request_id": request_id}}
                )
            )
            response.mimetype = "application/json"
        return response
