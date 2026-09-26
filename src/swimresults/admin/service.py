from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

from swimresults.platform.tenants import TenantRegistry
from swimresults.admin.audit.repository import (
    audit_summary,
    distinct_actions,
    distinct_club_slugs,
    list_audit_logs,
)
from swimresults.clubs.repository import list_clubs
from swimresults.clubs.service import coach_email_domain_map, tenant_registry_from_rows
from swimresults.platform.migrations import (
    get_schema_version,
    migration_label_for_version,
)
from swimresults.shared.paths import MIGRATIONS_DIR


def refresh_tenant_configuration(
    app: Any, connection: sqlite3.Connection
) -> TenantRegistry:
    registry = tenant_registry_from_rows(
        list_clubs(connection),
        results_db_path=Path(app.config["RESULTS_DB_PATH"]),
        standards_db_path=Path(app.config["STANDARDS_DB_PATH"]),
    )
    app.config["TENANT_REGISTRY"] = registry
    app.config["COACH_EMAIL_DOMAIN_MAP"] = coach_email_domain_map(registry)
    return registry


def _format_bytes(value: int) -> str:
    numeric = float(max(0, value))
    for unit in ("B", "KB", "MB", "GB"):
        if numeric < 1024 or unit == "GB":
            return f"{numeric:.1f} {unit}" if unit != "B" else f"{int(numeric)} B"
        numeric /= 1024
    return f"{numeric:.1f} GB"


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
) -> dict[str, Any]:
    now = datetime.now(UTC)
    logs = list_audit_logs(
        connection,
        level=level,
        club_slug=club_slug,
        action=action,
        limit=200,
    )
    for row in logs:
        try:
            row["metadata"] = json.loads(str(row.get("metadata_json") or "{}"))
        except json.JSONDecodeError:
            row["metadata"] = {}
        row["occurred_at_display"] = (
            str(row.get("occurred_at") or "").replace("T", " ")[:19] + " UTC"
        )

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
        "logs": logs,
        "actions": distinct_actions(connection),
        "audit_club_slugs": distinct_club_slugs(connection),
        "filters": {"level": level, "club_slug": club_slug, "action": action},
    }
