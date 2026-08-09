from __future__ import annotations

from typing import Any

from flask import Flask, jsonify
from .service import national_standards_payload


def register_standards_routes(app: Flask) -> None:
    @app.get("/api/national-standards")
    def national_standards() -> Any:
        response = jsonify({"standards": national_standards_payload()})
        response.cache_control.public = True
        response.cache_control.max_age = 86400
        return response
