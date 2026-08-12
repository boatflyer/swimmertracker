from __future__ import annotations

import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from flask import Flask, Response, g, jsonify, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from auditlog.service import record_audit_event
from infra.request_db import get_results_db
from seasonal_roster.service import current_season_defaults
from swimmers.roster_file import parse_roster_file
from swimmers.roster_import import import_roster_profiles
from shared.web_security import is_valid_csrf_request
from shared.championship_calendar import contexts_for_age_groups, group_metadata
from shared.time_utils import age_matches_group, age_on_date
from .service import (
    archive_roster_swimmer,
    archive_roster_swimmers,
    create_manual_swimmer,
    fetch_swimmer_detail,
    fetch_swimmer_summaries,
    roster_seasons,
    roster_swimmers,
    update_roster_swimmer,
)


def register_swimmer_routes(
    app: Flask,
    *,
    csrf_enabled: bool = True,
) -> None:
    def actor_email() -> str:
        return str(session.get("coach_email") or session.get("admin_email") or "unknown")

    def now() -> str:
        return datetime.now(UTC).isoformat()

    def invalid_csrf() -> Response | None:
        if is_valid_csrf_request(enabled=csrf_enabled):
            return None
        return Response("This form expired. Refresh the page and try again.", status=400)

    def scope_allows_form(form: Any, *, fallback_age: int | None = None) -> bool:
        scope = getattr(g, "coach_scope", None)
        if not scope:
            return True
        allowed_gender = str(scope.get("allowed_gender") or "")
        allowed_age_group = str(scope.get("allowed_age_group") or "")
        gender = str(form.get("gender") or "").upper()
        age = age_on_date(str(form.get("birth_date") or ""))
        if age is None:
            age = fallback_age
        if allowed_age_group:
            metadata = group_metadata(
                str(form.get("birth_date") or "") or None,
                age,
                contexts_for_age_groups((allowed_age_group,)),
            )
            return (not allowed_gender or gender == allowed_gender) and allowed_age_group in metadata["current_groups"]
        return (not allowed_gender or gender == allowed_gender) and (
            not allowed_age_group or age_matches_group(age, allowed_age_group)
        )

    @app.get("/team-results/swimmers")
    @app.get("/results")
    def results_page() -> str:
        auth_role = session.get("auth_role")
        if auth_role == "parent" and session.get("parent_share_scope") != "results_page":
            return Response("Forbidden", status=403)
        return render_template("index.html")

    @app.get("/roster")
    def roster_page() -> str:
        connection = get_results_db()
        season_defaults = current_season_defaults()
        available_rosters = roster_seasons(connection)
        current_key = (int(season_defaults["season_id"]), str(season_defaults["course_type"]))
        if current_key not in {
            (int(row["season_id"]), str(row["course_type"])) for row in available_rosters
        }:
            available_rosters.insert(
                0,
                {
                    "season_id": current_key[0],
                    "course_type": current_key[1],
                    "course_type_label": season_defaults["course_type_label"],
                    "label": season_defaults["season_label"],
                },
            )
        roster_key_text = str(request.args.get("roster_key") or "")
        requested_id, separator, requested_course_type = roster_key_text.partition(":")
        requested_key = (
            int(requested_id) if separator and requested_id.isdigit() else None,
            requested_course_type,
        )
        valid_keys = {
            (int(row["season_id"]), str(row["course_type"])) for row in available_rosters
        }
        selected_key = requested_key if requested_key in valid_keys else current_key
        is_current_roster = selected_key == current_key
        roster = roster_swimmers(
            connection,
            season_id=selected_key[0],
            course_type=selected_key[1],
        )
        coach_scope = getattr(g, "coach_scope", None)
        if coach_scope:
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            roster = [
                swimmer
                for swimmer in roster
                if (not allowed_gender or swimmer.get("gender") == allowed_gender)
                and (
                    not allowed_age_group
                    or allowed_age_group in (swimmer.get("current_groups") or [])
                    or (
                        not swimmer.get("current_groups")
                        and age_matches_group(swimmer.get("swimmer_age"), allowed_age_group)
                    )
                )
            ]
        selected_roster = next(
            row
            for row in available_rosters
            if (int(row["season_id"]), str(row["course_type"])) == selected_key
        )
        return render_template(
            "roster.html",
            roster=roster,
            roster_settings={
                "season_id": selected_key[0],
                "season_label": selected_roster["label"],
                "course_type": selected_key[1],
                "course_type_label": selected_roster["course_type_label"],
                "available": available_rosters,
                "is_current": is_current_roster,
            },
            message=request.args.get("message", ""),
            error=request.args.get("error", ""),
            roster_import_summary={
                key: request.args.get(key, type=int)
                for key in (
                    "parsed_rows",
                    "swimmer_rows",
                    "created_profiles",
                    "existing_profiles",
                    "updated_existing_profiles",
                    "skipped_non_swimmers",
                )
                if request.args.get(key) is not None
            }
            if request.args.get("roster_imported")
            else None,
        )

    @app.post("/roster/swimmers")
    def roster_swimmer_create() -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        if not scope_allows_form(request.form):
            return Response("That swimmer is outside your assigned roster scope.", status=403)
        try:
            swimmer_id = create_manual_swimmer(get_results_db(), request.form, timestamp=now())
        except ValueError as exc:
            return redirect(url_for("roster_page", error=str(exc)))
        record_audit_event(
            "member.created",
            "Created a swimmer manually.",
            category="membership",
            metadata={"swimmer_id": swimmer_id},
        )
        return redirect(url_for("roster_page", message="Swimmer added."))

    @app.post("/roster/swimmers/<int:swimmer_id>")
    def roster_swimmer_update(swimmer_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        existing = next(
            (row for row in roster_swimmers(get_results_db()) if int(row["swimmer_id"]) == swimmer_id),
            None,
        )
        if existing is None:
            return Response("Swimmer not found.", status=404)
        if not scope_allows_form(existing, fallback_age=existing.get("swimmer_age")):
            return Response("That swimmer is outside your assigned roster scope.", status=403)
        if not scope_allows_form(request.form, fallback_age=existing.get("swimmer_age")):
            return Response("That swimmer is outside your assigned roster scope.", status=403)
        try:
            updated = update_roster_swimmer(get_results_db(), swimmer_id, request.form, timestamp=now())
        except ValueError as exc:
            return redirect(url_for("roster_page", error=str(exc)))
        if not updated:
            return Response("Swimmer not found.", status=404)
        record_audit_event(
            "member.updated",
            "Updated a swimmer profile.",
            category="membership",
            metadata={"swimmer_id": swimmer_id},
        )
        return redirect(url_for("roster_page", message="Swimmer updated."))

    @app.post("/roster/swimmers/<int:swimmer_id>/archive")
    def roster_swimmer_archive(swimmer_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        existing = next(
            (row for row in roster_swimmers(get_results_db()) if int(row["swimmer_id"]) == swimmer_id),
            None,
        )
        if existing is None:
            return Response("Swimmer not found.", status=404)
        if not scope_allows_form(existing, fallback_age=existing.get("swimmer_age")):
            return Response("That swimmer is outside your assigned roster scope.", status=403)
        if not archive_roster_swimmer(
            get_results_db(),
            swimmer_id,
            actor=actor_email(),
            timestamp=now(),
        ):
            return Response("Swimmer not found.", status=404)
        record_audit_event(
            "member.archived",
            "Moved a swimmer to the owner-only Archive while preserving club history.",
            category="membership",
            metadata={"swimmer_id": swimmer_id, "swimmer_name": existing.get("name")},
        )
        return redirect(url_for("roster_page", message="Swimmer moved to Archive."))

    @app.post("/roster/swimmers/archive-selected")
    def roster_swimmers_archive_selected() -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        swimmer_ids = set(request.form.getlist("swimmer_id", type=int))
        if not swimmer_ids:
            return redirect(url_for("roster_page", error="Select at least one swimmer to remove."))
        scoped_roster = {int(row["swimmer_id"]): row for row in roster_swimmers(get_results_db())}
        if not swimmer_ids.issubset(scoped_roster):
            return Response("One or more swimmers are outside your assigned roster scope.", status=403)
        archived_ids = archive_roster_swimmers(
            get_results_db(),
            swimmer_ids,
            actor=actor_email(),
            timestamp=now(),
        )
        if archived_ids != swimmer_ids:
            return Response("One or more swimmers could not be moved to Archive.", status=409)
        record_audit_event(
            "member.bulk_archived",
            f"Moved {len(archived_ids)} swimmers to the owner-only Archive.",
            category="membership",
            metadata={
                "swimmer_ids": sorted(archived_ids),
                "swimmer_names": [scoped_roster[swimmer_id].get("name") for swimmer_id in sorted(archived_ids)],
            },
        )
        noun = "swimmer" if len(archived_ids) == 1 else "swimmers"
        return redirect(url_for("roster_page", message=f"{len(archived_ids)} {noun} moved to Archive."))

    @app.post("/roster/import")
    def roster_import() -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        uploaded = request.files.get("roster_file")
        if uploaded is None or not uploaded.filename:
            return redirect(url_for("roster_page", error="Choose a roster .xlsx or .csv file."))
        filename = secure_filename(uploaded.filename)
        suffix = Path(filename).suffix.lower()
        if suffix not in {".xlsx", ".csv"}:
            return redirect(url_for("roster_page", error="Roster import supports .xlsx and .csv files only."))

        temp_path: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
                temp_path = Path(handle.name)
                uploaded.save(handle)
            members = parse_roster_file(temp_path, swimmers_only=True, strict_identity=True)
            summary = import_roster_profiles(
                get_results_db(),
                members,
                imported_at=now(),
                source_label=filename,
            )
        except ValueError as exc:
            return redirect(url_for("roster_page", error=str(exc)))
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)

        record_audit_event(
            "member.roster_import",
            f"Imported roster file {filename}: {summary.created_profiles} new profiles, {summary.updated_existing_profiles} updated.",
            category="membership",
            metadata={"filename": filename, **summary.to_dict()},
        )
        return redirect(url_for("roster_page", roster_imported="1", **summary.to_dict()))

    @app.get("/api/swimmers")
    def swimmers() -> Any:
        gender = request.args.get("gender", "")
        selected_age_groups = tuple(dict.fromkeys(request.args.getlist("age_group")))
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            gender = parent_permissions.get("allowed_gender") or gender
            allowed_age_group = str(parent_permissions.get("allowed_age_group") or "")
            if allowed_age_group:
                selected_age_groups = (allowed_age_group,)
        if coach_scope:
            gender = str(coach_scope.get("allowed_gender") or "") or gender
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_age_group:
                selected_age_groups = (allowed_age_group,)
        payload = fetch_swimmer_summaries(
            get_results_db(),
            search=request.args.get("search", ""),
            gender=gender,
            age_groups=selected_age_groups,
            age_contexts=contexts_for_age_groups(selected_age_groups),
            season_key=request.args.get("season_key", ""),
        )
        return jsonify({"swimmers": payload})

    @app.get("/api/swimmers/<int:swimmer_id>")
    def swimmer_detail(swimmer_id: int) -> Any:
        detail_age_groups = tuple(dict.fromkeys(request.args.getlist("age_group")))
        parent_permissions = getattr(g, "parent_permissions", None)
        coach_scope = getattr(g, "coach_scope", None)
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            allowed_age_group = str(parent_permissions.get("allowed_age_group") or "")
            if allowed_age_group:
                detail_age_groups = (allowed_age_group,)
        if coach_scope:
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_age_group:
                detail_age_groups = (allowed_age_group,)
        payload = fetch_swimmer_detail(
            get_results_db(),
            swimmer_id,
            event_search=request.args.get("event_search", ""),
            season_key=request.args.get("season_key", ""),
            meet_ids=tuple(dict.fromkeys(request.args.getlist("meet_id", type=int))),
            pb_only=request.args.get("pb_only", "").lower() in {"1", "true", "yes", "on"},
            age_contexts=contexts_for_age_groups(detail_age_groups),
        )
        if payload is None:
            return jsonify({"error": "Swimmer not found"}), 404
        if parent_permissions and parent_permissions.get("scope") == "results_page":
            swimmer = payload.get("swimmer") or {}
            allowed_gender = parent_permissions.get("allowed_gender") or ""
            allowed_age_group = parent_permissions.get("allowed_age_group") or ""
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and allowed_age_group not in (swimmer.get("current_groups") or []):
                return jsonify({"error": "Swimmer not found"}), 404
        if coach_scope:
            swimmer = payload.get("swimmer") or {}
            allowed_gender = str(coach_scope.get("allowed_gender") or "")
            allowed_age_group = str(coach_scope.get("allowed_age_group") or "")
            if allowed_gender and swimmer.get("gender") != allowed_gender:
                return jsonify({"error": "Swimmer not found"}), 404
            if allowed_age_group and allowed_age_group not in (swimmer.get("current_groups") or []):
                return jsonify({"error": "Swimmer not found"}), 404
        return jsonify(payload)
