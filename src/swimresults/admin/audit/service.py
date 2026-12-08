from __future__ import annotations

import json
import logging
import os
import sqlite3
import traceback
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from flask import current_app, g, has_app_context, has_request_context, request, session

from swimresults.shared.web_security import request_client_ip, safe_request_path

from swimresults.admin.audit.repository import insert_audit_log, prune_audit_logs


_SENSITIVE_KEYS = {"password", "token", "csrf", "secret", "authorization", "cookie"}


def _safe_metadata(value: dict[str, Any] | None) -> dict[str, Any]:
    if not value:
        return {}
    safe: dict[str, Any] = {}
    for key, item in value.items():
        lowered = str(key).lower()
        if any(fragment in lowered for fragment in _SENSITIVE_KEYS):
            continue
        if isinstance(item, (str, int, float, bool)) or item is None:
            safe[str(key)] = item
        elif isinstance(item, (list, tuple, set)):
            safe[str(key)] = [str(entry)[:200] for entry in list(item)[:25]]
        else:
            safe[str(key)] = str(item)[:500]
    return safe


def _actor_context() -> tuple[str, str | None, str | None]:
    if not has_request_context():
        return "system", None, None
    role = str(session.get("auth_role") or "anonymous")
    actor_id = session.get("coach_account_id") or session.get("share_link_id")
    email = session.get("admin_email") or session.get("coach_email")
    return (
        role,
        str(actor_id) if actor_id is not None else None,
        str(email) if email else None,
    )


def record_audit_event(
    action: str,
    description: str,
    *,
    category: str = "action",
    level: str = "info",
    club_slug: str | None = None,
    actor_type: str | None = None,
    actor_id: str | int | None = None,
    actor_email: str | None = None,
    status_code: int | None = None,
    metadata: dict[str, Any] | None = None,
    exception: BaseException | None = None,
    db_path: Path | None = None,
    request_id: str | None = None,
) -> None:
    if db_path is None and not has_app_context():
        return
    resolved_actor_type, resolved_actor_id, resolved_actor_email = _actor_context()
    if club_slug is None and has_request_context():
        explicit_slug = request.environ.get("swimresults.club_slug")
        club_slug = str(explicit_slug) if explicit_slug else None
    traceback_text = None
    exception_type = None
    if exception is not None:
        exception_type = type(exception).__name__
        traceback_text = "".join(
            traceback.format_exception(
                type(exception), exception, exception.__traceback__
            )
        )[-20000:]
    entry = {
        "occurred_at": datetime.now(UTC).isoformat(),
        "level": level.lower()
        if level.lower() in {"info", "warning", "error"}
        else "info",
        "category": str(category or "action")[:50],
        "action": str(action or "unknown")[:100],
        "description": str(description or "")[:1000],
        "club_slug": str(club_slug)[:32] if club_slug else None,
        "actor_type": str(actor_type or resolved_actor_type)[:32],
        "actor_id": str(actor_id if actor_id is not None else resolved_actor_id)[:100]
        if actor_id is not None or resolved_actor_id
        else None,
        "actor_email": str(actor_email or resolved_actor_email)[:254]
        if actor_email or resolved_actor_email
        else None,
        "ip_address": request_client_ip() if has_request_context() else None,
        "user_agent": str(request.user_agent)[:500] if has_request_context() else None,
        "request_id": (request_id or (getattr(g, "request_id", "") if has_request_context() else ""))[:64] or None,
        "method": request.method[:10] if has_request_context() else None,
        "path": safe_request_path()
        if has_request_context() and request.url_rule and not g.get("scanner_category")
        else None,
        "status_code": status_code,
        "metadata_json": json.dumps(
            _safe_metadata(metadata), sort_keys=True, separators=(",", ":")
        ),
        "exception_type": exception_type,
        "traceback_text": traceback_text,
    }
    if db_path is None:
        db_path = Path(current_app.config["RESULTS_DB_PATH"])
    retention = current_app.config.get("AUDIT_RETENTION_DAYS", 90) if has_app_context() else audit_retention_days()
    connection: sqlite3.Connection | None = None
    try:
        connection = sqlite3.connect(db_path, timeout=0.1)
        insert_audit_log(connection, entry)
        prune_audit_logs(
            connection,
            before=(datetime.now(UTC) - timedelta(days=retention)).isoformat(),
        )
        connection.commit()
    except Exception as logging_error:
        logger = current_app.logger if has_app_context() else logging.getLogger(__name__)
        logger.error("audit_log_failed action=%s error=%s", action, type(logging_error).__name__)
    finally:
        if connection is not None:
            connection.close()


def audit_retention_days() -> int:
    try:
        return max(1, int(os.getenv("SWIMRESULTS_AUDIT_RETENTION_DAYS", "90")))
    except ValueError:
        return 90


def configure_audit_defaults(app: Any) -> None:
    app.config.setdefault("AUDIT_RETENTION_DAYS", audit_retention_days())
    proxy_setting = os.getenv("SWIMRESULTS_TRUST_PROXY_HEADERS")
    if proxy_setting is None:
        app.config.setdefault("TRUST_PROXY_HEADERS", "0")
    else:
        app.config["TRUST_PROXY_HEADERS"] = proxy_setting
