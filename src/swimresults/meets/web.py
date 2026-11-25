from __future__ import annotations

from datetime import UTC, date, datetime
from flask import Flask, Response, redirect, render_template, request, session, url_for

from swimresults.admin.audit.service import record_audit_event
from swimresults.imports.repository import list_import_runs_for_planned_meet
from swimresults.platform.request_db import get_results_db
from swimresults.shared.season import (
    current_course_season,
    is_course_season_available,
    meet_course_type_for_date,
    roster_season_label,
    season_course_sort_key,
)
from swimresults.shared.web_security import is_valid_csrf_request
from swimresults.shared.public_ids import is_public_id
from swimresults.meets.repository import (
    fetch_planned_meet,
    list_planned_meets,
    linked_result_meet_ids,
)
from swimresults.meets.application import scoped_meet_payload
from swimresults.api.access import AccessContext
from swimresults.meets.repository import meet_deletion_summary, orphan_result_preview
from swimresults.meets.service import delete_planned_meet
from swimresults.meets.service import MEET_COURSES, MEET_STATUSES
from swimresults.meets.repository import meet_page_key, resolve_meet_page_key


def _meet_date_label(start_value: str, end_value: str | None) -> str:
    start = date.fromisoformat(start_value)
    end = date.fromisoformat(end_value) if end_value else start
    start_month = start.strftime("%b")
    end_month = end.strftime("%b")
    if start == end:
        return f"{start_month} {start.day}, {start.year}"
    if start.year == end.year and start.month == end.month:
        return f"{start_month} {start.day}–{end.day}, {start.year}"
    if start.year == end.year:
        return f"{start_month} {start.day} – {end_month} {end.day}, {start.year}"
    return (
        f"{start_month} {start.day}, {start.year} – {end_month} {end.day}, {end.year}"
    )


def register_meet_routes(
    app: Flask,
    *,
    csrf_enabled: bool = True,
) -> None:
    from swimresults.meets.commands import meet_view

    @app.url_defaults
    def public_meet_urls(endpoint, values):
        if (
            endpoint in {"planned_meet_detail", "planned_meet_delete"}
            and "planned_meet_id" in values
        ):
            local_id = values.pop("planned_meet_id")
            values["meet_key"] = (
                meet_page_key(get_results_db(), local_id)
                if not is_public_id(local_id) and str(local_id).isdecimal()
                else local_id
            )
            if values["meet_key"] is None:
                values["meet_key"] = str(local_id)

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

    def meet_list_context(*, error: str = "") -> dict[str, object]:
        today_value = date.today()
        meets = list_planned_meets(get_results_db())
        for meet in meets:
            meet["date_label"] = _meet_date_label(
                str(meet["start_date"]), meet.get("end_date")
            )
            meet["course_type"] = meet_course_type_for_date(
                date.fromisoformat(str(meet["start_date"]))
            )
        current_season = current_course_season(today_value)
        default_season_id = current_season.season_id
        default_season_key = current_season.key
        season_ids = {default_season_id}
        season_ids.update(
            int(meet["season_id"])
            for meet in meets
            if meet.get("season_id") is not None
        )
        season_keys = {
            (season_id, season_course_type)
            for season_id in season_ids
            for season_course_type in ("short", "long")
            if is_course_season_available(
                season_id, season_course_type, as_of=today_value
            )
        }
        return {
            "meets": meets,
            "today": today_value.isoformat(),
            "default_season_key": default_season_key,
            "season_options": [
                {
                    "value": f"{season_id}:{season_course_type}",
                    "label": roster_season_label(season_id, season_course_type),
                }
                for season_id, season_course_type in sorted(
                    season_keys,
                    key=lambda item: season_course_sort_key(item[0], item[1]),
                )
            ],
            "error": error,
        }

    @app.get("/meets/orphan-results")
    def orphan_results_preview() -> str:
        from pathlib import Path

        rows = orphan_result_preview(get_results_db())
        for row in rows:
            row["source_file"] = Path(row.pop("source_url")).name
        return render_template("orphan_results.html", rows=rows)

    @app.get("/meets")
    def planned_meets() -> str:
        return render_template("planned_meets.html", **meet_list_context())

    @app.get("/api/v1/meets")
    def meet_api_list():
        from swimresults.api.http import success
        from swimresults.shared.commands import CommandError
        from swimresults.meets.commands import list_meets

        try:
            cursor = int(request.args.get("cursor", "0"))
            limit = int(request.args.get("limit", "50"))
        except ValueError:
            raise CommandError(
                "invalid_pagination", "Use numeric cursor and limit."
            ) from None
        if not 0 <= cursor <= 2147483647 or not 1 <= limit <= 100:
            raise CommandError(
                "invalid_pagination",
                "Use a nonnegative cursor and limit from 1 to 100.",
            )
        return success(list_meets(get_results_db(), cursor=cursor, limit=limit))

    @app.get("/api/v1/meets/<int:planned_meet_id>")
    def meet_api_get(planned_meet_id):
        from swimresults.api.http import success
        from swimresults.meets.commands import get_meet

        data = get_meet(get_results_db(), planned_meet_id)
        response, status = success(data)
        response.set_etag(data["revision"])
        return response, status

    def meet_command(meet_id=None):
        from swimresults.api.http import json_command, idempotency_key, success
        from swimresults.api.commands import execute_once
        from swimresults.api.access import AccessContext
        from swimresults.meets.commands import save_meet

        payload = json_command(csrf_enabled=csrf_enabled)
        key = idempotency_key()
        access = AccessContext.from_request()
        revision = request.headers.get("If-Match", "").strip('"')
        data = execute_once(
            get_results_db(),
            club_id=access.club_id,
            principal=f"{access.role}:{access.principal_id}",
            command=f"meets.save:{meet_id}",
            key=key,
            payload={"fields": payload, "revision": revision},
            execute=lambda: save_meet(
                get_results_db(),
                payload,
                actor=actor_email(),
                meet_id=meet_id,
                revision=revision,
            ),
            after_commit=lambda result: record_audit_event(
                "meet.updated" if meet_id else "meet.created",
                "Meet details saved.",
                category="meet_planning",
                metadata={"planned_meet_id": result["id"]},
            ),
        )
        response, status = success(data, 200 if meet_id else 201)
        response.set_etag(data["revision"])
        response.headers["Location"] = url_for(
            "meet_api_get", planned_meet_id=data["id"]
        )
        return response, status

    @app.post("/api/v1/meets")
    def planned_meet_create():
        return meet_command()

    @app.get("/meets/<meet_key>")
    def planned_meet_detail(meet_key: str) -> str | Response:
        connection = get_results_db()
        planned_meet_id = resolve_meet_page_key(connection, meet_key)
        if planned_meet_id is None:
            return Response("That meet could not be found.", status=404)
        if not is_public_id(meet_key):
            return redirect(
                url_for(
                    "planned_meet_detail",
                    **{
                        **request.args.to_dict(flat=False),
                        "planned_meet_id": planned_meet_id,
                    },
                ),
                code=302,
            )
        access = AccessContext.from_request()
        entry_sheet = scoped_meet_payload(connection, access, planned_meet_id)
        if entry_sheet is None:
            return Response("That planned meet could not be found.", status=404)
        meet = entry_sheet["meet"]
        meet["entry_count"] = len(entry_sheet["entries"])
        meet["entered_swimmer_count"] = len(
            {entry["swimmer_id"] for entry in entry_sheet["entries"]}
        )
        roster_key = f"{meet['season_id']}:{meet_course_type_for_date(date.fromisoformat(meet['start_date']))}"
        results_url = url_for(
            "results_page",
            planned_meet_id=planned_meet_id,
            meet_page_id=meet["public_id"],
            roster_key=roster_key,
            result_season_key=roster_key,
            meet_id=linked_result_meet_ids(connection, planned_meet_id),
        )
        return render_template(
            "planned_meet_detail.html",
            entry_sheet=entry_sheet,
            results_url=results_url,
            deletion_summary=meet_deletion_summary(connection, planned_meet_id),
            meet=meet,
            meet_revision=meet_view(meet)["revision"],
            result_files=list_import_runs_for_planned_meet(connection, planned_meet_id),
            meet_statuses=MEET_STATUSES,
            meet_courses=MEET_COURSES,
            today=date.today().isoformat(),
            message=request.args.get("message", ""),
        )

    @app.route("/api/v1/meets/<int:planned_meet_id>", methods=["PATCH"])
    def planned_meet_update(planned_meet_id):
        return meet_command(planned_meet_id)

    @app.post("/meets/<meet_key>/delete")
    def planned_meet_delete(meet_key: str) -> Response:
        if (response := invalid_csrf()) is not None:
            return response
        planned_meet_id = resolve_meet_page_key(get_results_db(), meet_key)
        if planned_meet_id is None:
            return Response("That meet could not be found.", status=404)
        connection = get_results_db()
        meet = fetch_planned_meet(connection, planned_meet_id)
        if meet is None:
            return Response("That planned meet could not be found.", status=404)
        summary = delete_planned_meet(connection, planned_meet_id)
        record_audit_event(
            "meet.deleted",
            f"Deleted planned meet {meet['name']}.",
            category="meet_planning",
            metadata={"planned_meet_id": planned_meet_id, **summary},
        )
        return redirect(url_for("planned_meets"))
