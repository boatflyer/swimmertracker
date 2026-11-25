from __future__ import annotations
from swimresults.shared.constants import AGE_GROUPS as age_groups
from swimresults.access.context import external_club_url
from swimresults.access.context import forbidden_response
from swimresults.access.context import format_datetime_label
from swimresults.access.context import get_coach_scope_permissions
from swimresults.access.context import is_coach_session
from swimresults.access.context import is_valid_csrf
from swimresults.shared.constants import (
    PARENT_SHARE_SCOPE_RESULTS_PAGE as parent_share_scope_results_page,
)
from swimresults.shared.constants import (
    PARENT_SHARE_SCOPE_SPREADSHEET as parent_share_scope_spreadsheet,
)
from swimresults.shared.constants import (
    PARENT_SHARE_SCOPE_SPREADSHEET_GROUP as parent_share_scope_spreadsheet_group,
)
from swimresults.access.context import scope_age_groups
from swimresults.shared.constants import (
    SHARE_LINK_DEFAULT_LABEL as share_link_default_label,
)

import secrets

from datetime import UTC, datetime

from typing import Any

from flask import (
    Response,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)


from swimresults.admin.audit.service import record_audit_event


from swimresults.access.repository import (
    create_share_link,
    fetch_share_link_by_id,
    fetch_share_link_by_token_hash,
    increment_share_link_usage,
    list_share_links,
    revoke_share_link,
)


from swimresults.access.service import (
    build_parent_permissions,
    can_activate_share_link,
    hash_share_token,
    is_share_link_active,
    normalize_parent_share_scope,
    parent_share_scope_label,
    share_link_landing_path,
)
from swimresults.access.share_expiration import (
    DEFAULT_SHARE_EXPIRATION,
    share_expiration,
    share_expiration_label,
)

from swimresults.platform.request_db import current_tenant, get_results_db


from swimresults.athletes.service import available_seasons


def register_family_routes(app, *, limiter=None):
    _limit = (
        limiter.limit
        if limiter is not None
        else lambda value, **options: lambda function: function
    )
    share_access_rate_limit = str(
        app.config.get("SHARE_ACCESS_RATE_LIMIT", "20/minute")
    )

    @app.get("/share/access/<token>")
    @_limit(share_access_rate_limit, methods=["GET"])
    def share_access(token: str) -> str | Response:
        connection = get_results_db()
        row = fetch_share_link_by_token_hash(connection, hash_share_token(token))
        if row is None or not can_activate_share_link(row):
            return Response("This share link is invalid or expired.", status=403)
        landing_path = share_link_landing_path(row)
        if session.get("auth_role") in {"coach", "admin"}:
            record_audit_event(
                "share.previewed",
                f"Family share link {row['share_link_id']} was previewed.",
                category="sharing",
                metadata={"scope": row.get("share_scope")},
            )
            session["family_preview"] = {
                "club_slug": current_tenant().slug,
                "share_link_id": int(row["share_link_id"]),
            }
            return redirect(url_for("spreadsheet" if landing_path == "/spreadsheet" else "index"))
        increment_share_link_usage(
            connection, int(row["share_link_id"]), used_at=datetime.now(UTC).isoformat()
        )
        session.clear()
        session.permanent = True
        session["auth_role"] = "parent"
        session["tenant_slug"] = current_tenant().slug
        session["share_link_id"] = row["share_link_id"]
        session["parent_link_expires_at"] = row["expires_at"]
        permissions = build_parent_permissions(row)
        session["parent_share_scope"] = permissions["scope"]
        session["parent_allowed_season_id"] = permissions["allowed_season_id"]
        session["parent_allowed_gender"] = permissions["allowed_gender"]
        session["parent_allowed_age_group"] = permissions["allowed_age_group"]
        record_audit_event(
            "share.accessed",
            f"Parent share link {row['share_link_id']} was opened.",
            category="sharing",
            actor_type="parent",
            actor_id=int(row["share_link_id"]),
            metadata={"scope": permissions["scope"]},
        )
        if landing_path == "/spreadsheet":
            return redirect(url_for("spreadsheet"))
        return redirect(url_for("index"))

    @app.post("/share/preview/return")
    def family_preview_return() -> Response:
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        if session.get("auth_role") not in {"coach", "admin"}:
            return forbidden_response()
        preview = session.pop("family_preview", {})
        slug = session.get("tenant_slug") or preview.get("club_slug") or current_tenant().slug
        return redirect(f"/club/{slug}/")

    def audit_share_creation(metadata):
        record_audit_event(
            "share.created", f"Created share link {metadata['label']}.",
            category="sharing", metadata=metadata,
        )

    def create_share_link_submission(
        connection: Any,
        *,
        form_data: dict[str, Any],
        available_season_ids: set[int],
    ) -> tuple[str, str, dict | None]:
        error = ""
        label = str(form_data.get("label", "")).strip() or share_link_default_label
        if len(label) > 120:
            return "", "Use a shorter family or purpose label.", None
        expires_option = str(form_data.get("expires_option", "")).strip().lower()
        expires_hours_text = str(form_data.get("expires_hours", "")).strip()
        share_scope = normalize_parent_share_scope(
            str(form_data.get("share_scope", ""))
        )
        allowed_season_text = str(form_data.get("allowed_season_id", "")).strip()
        allowed_gender = str(form_data.get("allowed_gender", "")).strip()
        allowed_age_group = str(form_data.get("allowed_age_group", "")).strip()
        coach_scope = get_coach_scope_permissions()

        now = datetime.now(UTC)
        try:
            expires_at, expires_hours = share_expiration(
                now,
                option=expires_option or DEFAULT_SHARE_EXPIRATION,
                custom_hours=expires_hours_text,
            )
        except ValueError as error:
            return "", str(error), None

        allowed_season_id: int | None = None
        if share_scope == parent_share_scope_spreadsheet_group:
            try:
                allowed_season_id = int(allowed_season_text)
            except ValueError:
                error = "Season is required for spreadsheet group sharing."
            if not error and allowed_season_id not in available_season_ids:
                error = "Selected season is not valid."
            if not error and allowed_gender not in {"M", "F"}:
                error = "Gender is required for spreadsheet group sharing."
            if not error and allowed_age_group not in scope_age_groups:
                error = "Age group is required for spreadsheet group sharing."
            if error:
                return "", error, None
        elif share_scope == parent_share_scope_results_page:
            allowed_season_id = None
            if allowed_gender not in {"", "M", "F"}:
                return "", "Gender filter is not valid.", None
            if allowed_age_group and allowed_age_group not in scope_age_groups:
                return "", "Age group filter is not valid.", None
        else:
            allowed_season_id = None
            allowed_gender = ""
            allowed_age_group = ""

        if coach_scope:
            scope_gender = str(coach_scope.get("allowed_gender") or "")
            scope_age_group = str(coach_scope.get("allowed_age_group") or "")
            if share_scope == parent_share_scope_spreadsheet:
                if scope_gender or scope_age_group:
                    return (
                        "",
                        "Scoped coaches cannot create unrestricted spreadsheet links.",
                        None,
                    )
            if scope_gender and allowed_gender != scope_gender:
                return "", "Share link gender must match your coach scope.", None
            if scope_age_group and allowed_age_group != scope_age_group:
                return "", "Share link age group must match your coach scope.", None

        token = secrets.token_urlsafe(32)
        share_link_id = create_share_link(
            connection,
            token_hash=hash_share_token(token),
            token_plaintext=token,
            label=label,
            created_by=session.get("coach_email")
            or session.get("admin_email")
            or "system",
            created_at=now.isoformat(),
            expires_at=expires_at,
            share_scope=share_scope,
            allowed_season_id=allowed_season_id,
            allowed_gender=allowed_gender,
            allowed_age_group=allowed_age_group,
        )
        return external_club_url("share_access", token=token), "", {
            "share_link_id": share_link_id, "label": label, "scope": share_scope,
            "expires_hours": expires_hours, "allowed_season_id": allowed_season_id,
            "allowed_gender": allowed_gender, "allowed_age_group": allowed_age_group,
        }

    @app.route("/share-links", methods=["GET", "POST"])
    def share_links() -> str | Response:
        if not is_coach_session():
            return forbidden_response()

        created_link_url = ""
        error = ""
        connection = get_results_db()
        season_rows = available_seasons(connection)
        available_season_ids = {int(row["id"]) for row in season_rows}
        if request.method == "POST":
            if not is_valid_csrf():
                error = "Invalid request token."
            else:
                created_link_url, error, audit_data = create_share_link_submission(
                    connection,
                    form_data=request.form.to_dict(),
                    available_season_ids=available_season_ids,
                )
                if audit_data is not None:
                    audit_share_creation(audit_data)
                    return redirect(
                        url_for("share_links", created=audit_data["share_link_id"]), code=303
                    )

        created_link_id = request.args.get("created", type=int)
        if request.method == "GET" and created_link_id is not None:
            created_row = fetch_share_link_by_id(connection, created_link_id)
            token_plaintext = (
                str(created_row.get("token_plaintext") or "").strip()
                if created_row
                else ""
            )
            if token_plaintext:
                created_link_url = external_club_url(
                    "share_access", token=token_plaintext
                )

        rows = list_share_links(connection)
        for row in rows:
            row["is_active"] = is_share_link_active(row)
            row["scope_label"] = parent_share_scope_label(row.get("share_scope"))
            row["created_at_display"] = format_datetime_label(row.get("created_at"))
            row["expires_at_display"] = share_expiration_label(
                row.get("expires_at"), format_datetime_label
            )
            row["last_used_at_display"] = format_datetime_label(row.get("last_used_at"))
            token_plaintext = str(row.get("token_plaintext") or "").strip()
            if token_plaintext:
                row["share_link_url"] = external_club_url(
                    "share_access", token=token_plaintext
                )
            else:
                row["share_link_url"] = ""
            sid = row.get("allowed_season_id")
            if sid is not None:
                start_year = 1996 + int(sid)
                row["season_label"] = (
                    f"{str(start_year)[-2:]}-{str(start_year + 1)[-2:]}"
                )
            else:
                row["season_label"] = None
        return render_template(
            "share_links.html",
            links=rows,
            created_link_url=created_link_url,
            error=error,
            seasons=season_rows,
            age_groups=age_groups,
        )

    @app.post("/api/v1/access/family-links")
    def api_share_links_create() -> Any:
        if not is_coach_session():
            return forbidden_response()
        from swimresults.api.commands import execute_once
        from swimresults.api.http import idempotency_key, json_command
        from swimresults.api.access import AccessContext
        from swimresults.shared.commands import CommandError

        payload = json_command()
        allowed_fields = {
            "label",
            "expires_option",
            "expires_hours",
            "share_scope",
            "allowed_season_id",
            "allowed_gender",
            "allowed_age_group",
        }
        if set(payload) - allowed_fields or any(
            not isinstance(value, str) for value in payload.values()
        ):
            raise CommandError(
                "invalid_family_link",
                "Use only the documented family-link fields.",
            )
        connection = get_results_db()
        access = AccessContext.from_request()
        season_rows = available_seasons(connection)
        available_season_ids = {int(row["id"]) for row in season_rows}

        audit_data = None

        def create_command() -> dict[str, str]:
            nonlocal audit_data
            created_link_url, error, audit_data = create_share_link_submission(
                connection,
                form_data=payload,
                available_season_ids=available_season_ids,
            )
            if error:
                raise CommandError("invalid_family_link", error, 422)
            return {"created_link_url": created_link_url}

        return jsonify(
            execute_once(
                connection,
                club_id=access.club_id,
                principal=f"{access.role}:{access.principal_id}",
                command="access.family-links.create",
                key=idempotency_key(),
                payload={"command": payload, "scope": access.coach_scope},
                execute=create_command,
                after_commit=lambda _: audit_share_creation(audit_data),
            )
        )

    @app.post("/share-links/<int:share_link_id>/revoke")
    def share_link_revoke(share_link_id: int) -> Response:
        if not is_coach_session():
            return forbidden_response()
        if not is_valid_csrf():
            return Response("Invalid request token.", status=400)
        connection = get_results_db()
        row = fetch_share_link_by_id(connection, share_link_id)
        revoke_share_link(
            connection, share_link_id, revoked_at=datetime.now(UTC).isoformat()
        )
        record_audit_event(
            "share.revoked",
            f"Revoked share link {row.get('label') if row else share_link_id}.",
            category="sharing",
            metadata={
                "share_link_id": share_link_id,
                "label": row.get("label") if row else None,
            },
        )
        return redirect(url_for("share_links"))
