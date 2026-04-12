from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from flask import Flask, jsonify, render_template, request


def register_swimmer_routes(
    app: Flask,
    *,
    connect_results_db_fn: Callable[[Path], Any],
    fetch_swimmer_summaries_fn: Callable[..., list[dict[str, Any]]],
    fetch_swimmer_detail_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        connection = connect_results_db_fn(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_summaries_fn(
                connection,
                search=request.args.get("search", ""),
                gender=request.args.get("gender", ""),
                age_group=request.args.get("age_group", ""),
            )
            return jsonify({"swimmers": payload})
        finally:
            connection.close()

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        connection = connect_results_db_fn(Path(app.config["RESULTS_DB_PATH"]))
        try:
            payload = fetch_swimmer_detail_fn(
                connection,
                swimmer_id,
                event_search=request.args.get("event_search", ""),
                course=request.args.get("course", ""),
                season_id=request.args.get("season_id", ""),
                pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
            )
            if payload is None:
                return jsonify({"error": "Swimmer not found"}), 404
            return jsonify(payload)
        finally:
            connection.close()
