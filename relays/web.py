from __future__ import annotations

from typing import Any

from flask import Flask, g, jsonify, render_template, request

from infra.request_db import get_results_db
from .service import build_relay_payload


def register_relays_routes(app: Flask) -> None:
    @app.get("/relays")
    def relays() -> str:
        return render_template("relays.html")

    @app.query("relay.recommendations")
    def relays_data() -> Any:
        season_key = request.args.get("season", "").strip()
        gender = request.args.get("gender", "").strip()
        age_group = request.args.get("age_group", "").strip()
        relay_type = request.args.get("relay_type", "").strip()
        coach_scope = getattr(g, "coach_scope", None)
        if coach_scope:
            gender = str(coach_scope.get("allowed_gender") or "") or gender
            age_group = str(coach_scope.get("allowed_age_group") or "") or age_group

        if not season_key or gender not in {"M", "F"} or not age_group or not relay_type:
            return jsonify({"error": "season, gender, age_group, and relay_type are required"}), 400

        season_id_text, separator, course = season_key.partition(":")
        try:
            season_id = int(season_id_text)
        except ValueError:
            return jsonify({"error": "Choose a valid season."}), 400
        if separator != ":" or course not in {"Y", "S", "L"}:
            return jsonify({"error": "Choose a valid season."}), 400

        try:
            payload = build_relay_payload(
                get_results_db(),
                season_id=season_id,
                gender=gender,
                age_group=age_group,
                relay_type=relay_type,
                course=course,
            )
        except ValueError as error:
            return jsonify({"error": str(error)}), 400
        return jsonify(payload)
