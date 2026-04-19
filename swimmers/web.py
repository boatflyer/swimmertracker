from __future__ import annotations

from typing import Any, Callable

from flask import Flask, jsonify, render_template, request

from infra.request_db import get_results_db


def register_swimmer_routes(
    app: Flask,
    *,
    fetch_swimmer_summaries_fn: Callable[..., list[dict[str, Any]]],
    fetch_swimmer_detail_fn: Callable[..., dict[str, Any] | None],
) -> None:
    @app.get("/")
    def index() -> str:
        return render_template("index.html")

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        payload = fetch_swimmer_summaries_fn(
            get_results_db(),
            search=request.args.get("search", ""),
            gender=request.args.get("gender", ""),
            age_group=request.args.get("age_group", ""),
        )
        return jsonify({"swimmers": payload})

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        payload = fetch_swimmer_detail_fn(
            get_results_db(),
            swimmer_id,
            event_search=request.args.get("event_search", ""),
            course=request.args.get("course", ""),
            season_id=request.args.get("season_id", ""),
            pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
        )
        if payload is None:
            return jsonify({"error": "Swimmer not found"}), 404
        return jsonify(payload)
