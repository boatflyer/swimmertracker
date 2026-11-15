from pathlib import Path
import mimetypes
import re

from flask import Flask, Response, current_app, request, send_file


def demo_directory() -> Path | None:
    configured = current_app.config.get("DEMO_DIR")
    if not configured:
        return None
    directory = Path(configured).expanduser().resolve()
    return directory if (directory / "index.html").is_file() else None


def register_demo_routes(app: Flask) -> None:
    @app.get("/demo/", defaults={"filename": "index.html"})
    @app.get("/demo/<path:filename>")
    def demo(filename: str) -> Response:
        missing = Response("Demo not found.", status=404, mimetype="text/plain")
        missing.cache_control.no_store = True
        directory = demo_directory()
        if directory is None:
            return missing
        parts = filename.split("/")
        if any(part in {"", ".", ".."} or part.startswith(".") for part in parts) or "\\" in filename:
            return missing
        if request.path != "/demo/" and (
            not re.fullmatch(r"assets/[0-9a-f]{20}/.+", filename)
            or Path(filename).suffix not in {".json", ".js", ".css", ".svg", ".woff2", ".hy3", ".png"}
        ):
            return missing
        try:
            path = (directory / filename).resolve()
        except (OSError, RuntimeError, ValueError):
            return missing
        if not path.is_relative_to(directory) or not path.is_file():
            return missing
        immutable = filename != "index.html"
        compressed = path.with_suffix(path.suffix + ".gz")
        use_gzip = (
            immutable and request.accept_encodings["gzip"] > 0
            and not request.headers.get("Range") and compressed.is_file()
            and compressed.resolve().is_relative_to(directory)
        )
        response = send_file(
            compressed if use_gzip else path,
            mimetype=mimetypes.guess_type(path.name)[0] or "application/octet-stream",
            conditional=True,
            max_age=31536000 if immutable else 0,
        )
        if immutable:
            response.cache_control.immutable = True
            response.vary.add("Accept-Encoding")
        if use_gzip:
            response.headers["Content-Encoding"] = "gzip"
        return response
