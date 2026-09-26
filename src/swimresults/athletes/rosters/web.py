from __future__ import annotations

import tempfile
from dataclasses import asdict
from itsdangerous import URLSafeTimedSerializer, BadSignature
from datetime import UTC, datetime
from pathlib import Path

from flask import current_app, Flask, Response, redirect, render_template, request, session, url_for
from werkzeug.utils import secure_filename

from swimresults.admin.audit.service import record_audit_event
from swimresults.platform.request_db import get_results_db, current_tenant
from swimresults.shared.web_security import is_valid_csrf_request
from swimresults.athletes.rosters.file import parse_roster_file, RosterMember

from swimresults.athletes.rosters.service import (
    ArchivedIdentityError,
    archive_rows,
    archive_history,
    current_season_defaults,
    restore_archived_swimmer,
    save_current_season,
    season_setup_context,
)


def register_seasonal_roster_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    def actor_email() -> str:
        return str(
            session.get("coach_email") or session.get("admin_email") or "unknown"
        )

    def now() -> str:
        return datetime.now(UTC).isoformat()

    def invalid_csrf() -> Response | None:
        if is_valid_csrf_request(enabled=csrf_enabled):
            return None
        return Response(
            "This form expired. Refresh the page and try again.", status=400
        )

    def additions_from_form() -> list[dict[str, str]]:
        first_names = request.form.getlist("add_first_name")
        last_names = request.form.getlist("add_last_name")
        birth_dates = request.form.getlist("add_birth_date")
        genders = request.form.getlist("add_gender")
        usas_ids = request.form.getlist("add_usaswimming_id")
        preferred_names = request.form.getlist("add_preferred_name")
        count = max(
            len(first_names),
            len(last_names),
            len(birth_dates),
            len(genders),
            len(usas_ids),
            len(preferred_names),
        )
        return [
            {
                "first_name": first_names[index] if index < len(first_names) else "",
                "last_name": last_names[index] if index < len(last_names) else "",
                "birth_date": birth_dates[index] if index < len(birth_dates) else "",
                "gender": genders[index] if index < len(genders) else "",
                "usaswimming_id": usas_ids[index] if index < len(usas_ids) else "",
                "preferred_name": preferred_names[index]
                if index < len(preferred_names)
                else "",
            }
            for index in range(count)
        ]

    def render_setup(
        *,
        edit: bool,
        error: str = "",
        season_id: int | None = None,
        source_season_id: int | None = None,
        course_type: str | None = None,
        source_course_type: str | None = None,
        status: str = "",
    ) -> str:
        context = season_setup_context(
            get_results_db(),
            season_id=season_id
            if season_id is not None
            else current_season_defaults()["season_id"],
            source_season_id=source_season_id,
            course_type_value=course_type,
            source_course_type=source_course_type,
        )
        if edit and context.get("configured") is None:
            return render_template(
                "current_season_setup.html",
                setup=context,
                edit=False,
                error="Set up the current season before editing it.",
                status=status,
            )
        context["edit"] = edit
        context["error"] = error
        context["status"] = status
        context["show_copy_preview"] = bool(
            context.get("can_copy")
            and (
                request.args.get("source_roster_key") is not None
                or (not edit and source_season_id is not None)
            )
        )
        return render_template(
            "current_season_setup.html",
            setup=context,
            edit=edit,
            error=error,
            status=status,
        )

    def handle_save(*, edit: bool) -> Response | tuple[str, int]:
        if (response := invalid_csrf()) is not None:
            return response
        try:
            season_id = int(str(request.form.get("season_id") or "").strip())
        except ValueError:
            return render_setup(
                edit=edit, error="Choose a valid season.", status="error"
            ), 400
        if edit and season_id != int(current_season_defaults()["season_id"]):
            return render_setup(
                edit=True,
                error="Only the current season can be edited from this page.",
                status="error",
            ), 400
        mode = (
            str(request.form.get("mode") or ("edit" if edit else "copy"))
            .strip()
            .lower()
        )
        allowed_modes = {"edit", "correction"} if edit else {"upload", "copy"}
        if mode not in allowed_modes:
            return render_setup(
                edit=edit, error="Choose a valid roster update method.", status="error"
            ), 400
        selected_course_type = str(request.form.get("course_type") or "").strip()
        if edit and selected_course_type != str(
            current_season_defaults()["course_type"]
        ):
            return render_setup(
                edit=True,
                error="Only the current course season can be edited from this page.",
                status="error",
            ), 400
        source_roster_key = str(request.form.get("source_roster_key") or "").strip()
        source_season_id = None
        source_course_type = None
        if source_roster_key:
            source_id_text, separator, source_course_type = source_roster_key.partition(
                ":"
            )
            if not separator:
                return render_setup(
                    edit=edit, error="Choose a valid roster to copy.", status="error"
                ), 400
            try:
                source_season_id = int(source_id_text)
            except ValueError:
                return render_setup(
                    edit=edit, error="Choose a valid roster to copy.", status="error"
                ), 400
        temp_path: Path | None = None
        members = []
        expected_impact = None
        serializer = URLSafeTimedSerializer(current_app.secret_key, salt="roster-replacement-review")
        binding = [current_tenant().slug, actor_email(), season_id, selected_course_type, mode]
        try:
            if mode in {"upload", "correction"}:
                review_token = request.form.get("review_token")
                if review_token:
                    try:
                        review = serializer.loads(review_token, max_age=1800)
                    except BadSignature as exc:
                        raise ValueError("This roster review expired or is invalid. Upload the file again.") from exc
                    if review.get("binding") != binding:
                        raise ValueError("This review belongs to another roster or account. Upload again.")
                    members = [RosterMember(**row) for row in review["members"]]
                    expected_impact = review["impact"]
                else:
                    uploaded = request.files.get("roster_file")
                    if uploaded is None or not uploaded.filename:
                        raise ValueError("Choose a roster .xlsx or .csv file.")
                    filename = secure_filename(uploaded.filename)
                    suffix = Path(filename).suffix.lower()
                    if suffix not in {".xlsx", ".csv"}:
                        raise ValueError(
                            "Roster import supports .xlsx and .csv files only."
                        )
                    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as handle:
                        temp_path = Path(handle.name)
                        uploaded.save(handle)
                    members = parse_roster_file(
                        temp_path,
                        swimmers_only=True,
                        strict_identity=True,
                    )
            result = save_current_season(
                get_results_db(),
                season_id=season_id,
                course_type_value=selected_course_type,
                actor=actor_email(),
                mode=mode,
                source_season_id=source_season_id,
                source_course_type=source_course_type,
                upload_members=members,
                retained_swimmer_ids=request.form.getlist(
                    "retained_swimmer_id", type=int
                ),
                additions=additions_from_form(),
                timestamp=now(),
                preview=mode in {"upload", "correction"} and expected_impact is None,
                expected_impact=expected_impact,
            )
            if mode in {"upload", "correction"} and expected_impact is None:
                token = serializer.dumps({"binding": binding, "members": [asdict(member) for member in members], "impact": result.pop("impact")})
                return render_template("roster_replacement_preview.html", summary=result,
                    review_token=token, mode=mode, members=members, return_url=url_for("current_season_edit" if edit else "current_season_setup"))
        except (ValueError, ArchivedIdentityError) as exc:
            return (
                render_setup(
                    edit=edit,
                    error=str(exc),
                    season_id=season_id,
                    source_season_id=source_season_id,
                    course_type=selected_course_type,
                    source_course_type=source_course_type,
                    status="error",
                ),
                400,
            )
        finally:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
        record_audit_event(
            "season.roster_saved",
            f"Saved the {result['season_label']} current-season roster.",
            category="membership",
            metadata=result,
        )
        return redirect(url_for("index", message="Current season saved."))

    @app.get("/current-season/setup")
    def current_season_setup() -> str | Response:
        if (
            season_setup_context(
                get_results_db(),
                season_id=current_season_defaults()["season_id"],
            ).get("configured")
            is not None
        ):
            return redirect(url_for("current_season_edit"))
        return render_setup(
            edit=False,
            season_id=request.args.get("season_id", type=int),
            source_season_id=(
                int(request.args["source_roster_key"].partition(":")[0])
                if request.args.get("source_roster_key", "").partition(":")[0].isdigit()
                else None
            ),
            course_type=request.args.get("course_type", type=str),
            source_course_type=request.args.get("source_roster_key", "").partition(":")[
                2
            ]
            or None,
        )

    @app.post("/current-season/setup")
    def current_season_setup_save() -> Response | tuple[str, int]:
        return handle_save(edit=False)

    @app.get("/current-season/edit")
    def current_season_edit() -> str:
        return render_setup(edit=True)

    @app.post("/current-season/edit")
    def current_season_edit_save() -> Response | tuple[str, int]:
        return handle_save(edit=True)

    @app.get("/current-season/archive")
    def current_season_archive() -> str:
        return render_template(
            "archive.html",
            archive=archive_rows(get_results_db()),
            message=request.args.get("message", ""),
        )

    @app.get("/current-season/archive/<int:swimmer_id>")
    def current_season_archive_history(swimmer_id: int) -> str | Response:
        row = archive_history(get_results_db(), swimmer_id)
        if row is None:
            return Response("Archived swimmer not found.", status=404)
        return render_template("archive_history.html", swimmer=row)

    @app.post("/current-season/archive/<int:swimmer_id>/restore")
    def current_season_archive_restore(swimmer_id: int) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        if not restore_archived_swimmer(
            get_results_db(),
            swimmer_id,
            actor=actor_email(),
            timestamp=now(),
        ):
            return Response("Archived swimmer not found.", status=404)
        record_audit_event(
            "member.restored",
            "Restored a swimmer from the owner-only Archive.",
            category="membership",
            metadata={"swimmer_id": swimmer_id},
        )
        return redirect(url_for("current_season_archive", message="Swimmer restored."))
