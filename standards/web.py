from __future__ import annotations

from typing import Any, Callable

from flask import Flask, jsonify


def register_standards_routes(
    app: Flask,
    *,
    national_standards_payload_fn: Callable[[], list[dict[str, Any]]],
) -> None:
    @app.get("/api/national-standards")
    def national_standards() -> Any:
        response = jsonify({"standards": national_standards_payload_fn()})
        response.cache_control.public = True
        response.cache_control.max_age = 86400
        return response
