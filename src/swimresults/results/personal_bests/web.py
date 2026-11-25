from flask import Flask, session

from swimresults.admin.audit.service import record_audit_event
from swimresults.api.access import AccessContext
from swimresults.api.commands import execute_once
from swimresults.api.http import idempotency_key, json_command, success
from swimresults.platform.request_db import get_results_db
from swimresults.results.personal_bests.service import (
    save_manual_personal_best,
    save_manual_personal_bests,
)


def register_personal_best_routes(app: Flask, *, csrf_enabled: bool = True) -> None:
    @app.post("/api/v1/personal-bests")
    def manual_personal_best_update():
        payload = json_command(csrf_enabled=csrf_enabled)
        access = AccessContext.from_request()
        actor = str(
            session.get("coach_email") or session.get("admin_email") or "unknown"
        )
        is_batch = "updates" in payload
        data = execute_once(
            get_results_db(),
            club_id=access.club_id,
            principal=f"{access.role}:{access.principal_id}",
            command="personal-bests.save",
            key=idempotency_key(),
            payload=payload,
            execute=lambda: (
                save_manual_personal_bests(
                    get_results_db(), access, payload, actor=actor
                )
                if is_batch
                else save_manual_personal_best(
                    get_results_db(), access, payload, actor=actor
                )
            ),
            after_commit=lambda result: record_audit_event(
                "personal_best.updated", "Coach-entered personal best saved.", category="results",
                metadata={
                    "updated_count": result.get("updated_count", 1),
                    "swimmer_id": result.get("swimmer_id"),
                    "season_id": result.get("season_id", payload.get("season_id")),
                    "course": result.get("course", payload.get("course")),
                    "event": result.get("event"),
                },
            ),
        )
        return success(data)
