import gzip

from flask import request


def register_response_encoding(app):
    @app.after_request
    def encode_response(response):
        static_text = request.endpoint == "static" and response.mimetype in {
            "text/css", "text/javascript", "application/javascript"
        }
        report = request.method == "GET" and response.is_json and (
            "/api/v1/reports/" in request.path
            or "/api/v1/athletes" in request.path
            or request.path.endswith("/api/v1/standards")
        )
        if not (static_text or report):
            return response
        response.vary.add("Accept-Encoding")
        if response.status_code != 200:
            return response
        if (
            request.accept_encodings["gzip"] <= 0
            or response.headers.get("Content-Encoding")
            or request.headers.get("Range")
        ):
            return response
        response.direct_passthrough = False
        body = response.get_data()
        if len(body) < 1024:
            return response
        compressed = gzip.compress(body, compresslevel=5, mtime=0)
        if len(compressed) >= len(body):
            return response
        response.set_data(compressed)
        response.headers["Content-Encoding"] = "gzip"
        etag, _ = response.get_etag()
        if etag:
            response.set_etag(etag, weak=True)
        return response
