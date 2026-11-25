from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, date, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

from swimresults.platform.tenants import TenantRegistry
from swimresults.admin.audit.repository import (
    audit_summary,
    distinct_actions,
    distinct_club_slugs,
    list_audit_logs,
    security_summary,
)
from swimresults.platform.migrations import (
    get_schema_version,
    migration_label_for_version,
)
from swimresults.shared.paths import MIGRATIONS_DIR

AUDIT_PAGE_SIZE = 50


def _format_bytes(value: int) -> str:
    numeric = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB"):
        if numeric < 1024 or unit == "GB":
            return f"{numeric:.1f} {unit}" if unit != "B" else f"{int(numeric)} B"
        numeric /= 1024
    return f"{numeric:.1f} GB"


def _display_audit_logs(logs):
    for row in logs:
        try:
            row["metadata"] = json.loads(str(row.get("metadata_json") or "{}"))
        except json.JSONDecodeError:
            row["metadata"] = {}
        row["occurred_at_display"] = _audit_timestamp(row.get("occurred_at"))
    return logs


def _audit_timestamp(value):
    return str(value or "").replace("T", " ")[:19] + " UTC"


def build_activity(connection, filters, before_id):
    since = until = ""
    error = ""
    try:
        if filters["date_from"]:
            since = date.fromisoformat(filters["date_from"]).isoformat()
        if filters["date_through"]:
            until = (date.fromisoformat(filters["date_through"]) + timedelta(days=1)).isoformat()
        if since and until and since >= until:
            raise ValueError
    except (ValueError, OverflowError):
        error = "Choose a valid date range."
    logs = [] if error else list_audit_logs(
        connection, activity=True, club_slug=filters["club"], action=filters["action"],
        actor=filters["actor"], since=since, until=until, before_id=before_id, limit=AUDIT_PAGE_SIZE + 1,
    )
    return {
        **_audit_page(logs, before_id),
        "activity_error": error,
        "filters": filters,
        "actions": distinct_actions(connection, activity=True),
        "audit_club_slugs": distinct_club_slugs(connection),
    }


def _audit_page(logs, before_id):
    return {
        "logs": _display_audit_logs(logs[:AUDIT_PAGE_SIZE]),
        "before_id": before_id,
        "next_before": logs[AUDIT_PAGE_SIZE - 1]["audit_log_id"] if len(logs) > AUDIT_PAGE_SIZE else None,
    }


def build_diagnostics(
    connection: sqlite3.Connection,
    *,
    registry: TenantRegistry,
    results_db_path: Path,
    standards_db_path: Path,
    started_at: datetime,
    level: str = "",
    club_slug: str = "",
    action: str = "",
    before_id: int | None = None,
) -> dict[str, Any]:
    now = datetime.now(UTC)
    logs = list_audit_logs(
        connection,
        level=level,
        club_slug=club_slug,
        action=action,
        before_id=before_id,
        limit=AUDIT_PAGE_SIZE + 1,
    )
    flagged_ips = security_summary(connection, since=(now - timedelta(hours=24)).isoformat())
    for row in flagged_ips:
        row["last_seen"] = _audit_timestamp(row["last_seen"])

    club_rows: list[dict[str, Any]] = []
    for tenant in registry.all():
        from swimresults.admin.repository import club_data_counts

        club_rows.append(
            {
                "slug": tenant.slug,
                "name": tenant.display_name,
                "namespace_slug": tenant.database_slug,
                **club_data_counts(connection, tenant.database_slug),
            }
        )

    def file_info(path: Path) -> dict[str, Any]:
        try:
            size = path.stat().st_size
            exists = True
        except OSError:
            size = 0
            exists = False
        return {"path": str(path), "exists": exists, "size": _format_bytes(size)}

    return {
        "generated_at": now.isoformat(),
        "uptime": str(now - started_at).split(".", 1)[0],
        "python_version": sys.version.split()[0],
        "flask_version": version("flask"),
        "sqlite_version": sqlite3.sqlite_version,
        "schema_version": migration_label_for_version(
            MIGRATIONS_DIR, get_schema_version(connection)
        ),
        "database_files": [
            {"label": "Application", **file_info(results_db_path)},
            {"label": "Standards", **file_info(standards_db_path)},
        ],
        "audit_summary": audit_summary(
            connection, since=(now - timedelta(hours=24)).isoformat()
        ),
        "club_rows": club_rows,
        **_audit_page(logs, before_id),
        "flagged_ips": flagged_ips,
        "actions": distinct_actions(connection),
        "audit_club_slugs": distinct_club_slugs(connection),
        "filters": {"level": level, "club_slug": club_slug, "action": action},
    }
