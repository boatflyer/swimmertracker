import gzip
import re

from flask import current_app, request


def register_response_encoding(app):
    @app.after_request
    def encode_response(response):
        versioned_asset = request.args.get("v") == current_app.config["APP_BUILD_ID"]
        fingerprinted_font = re.fullmatch(
            r"/static/vendor/fonts/[a-z-]+-[0-9a-f]{16}\.woff2", request.path
        )
        if request.endpoint == "static" and (versioned_asset or fingerprinted_font):
            response.cache_control.no_cache = None
            response.cache_control.public = True
            response.cache_control.max_age = 31536000
            response.cache_control.immutable = True
        static_text = request.endpoint == "static" and response.mimetype in {
            "text/css", "text/javascript", "application/javascript", "image/svg+xml"
        }
        demo_text = request.endpoint == "demo" and response.mimetype in {
            "text/html", "text/css", "text/javascript", "application/javascript", "image/svg+xml"
        }
        report = request.method == "GET" and response.is_json and (
            "/api/v1/reports/" in request.path
            or "/api/v1/athletes" in request.path
            or request.path.endswith("/api/v1/standards")
        )
        if not (static_text or demo_text or report):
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
