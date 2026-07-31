from __future__ import annotations

import json
import sqlite3
import sys
from datetime import UTC, datetime, timedelta
from importlib.metadata import version
from pathlib import Path
from typing import Any

from app.tenants import TenantRegistry
from auditlog.repository import audit_summary, distinct_actions, distinct_club_slugs, list_audit_logs
from clubs.repository import list_clubs
from clubs.service import coach_email_domain_map, tenant_registry_from_rows
from infra.migrations import get_schema_version


def refresh_tenant_configuration(app: Any, connection: sqlite3.Connection) -> TenantRegistry:
    registry = tenant_registry_from_rows(
        list_clubs(connection),
        results_db_path=Path(app.config["RESULTS_DB_PATH"]),
        hy3_db_path=Path(app.config["HY3_DB_PATH"]),
        standards_db_path=Path(app.config["STANDARDS_DB_PATH"]),
    )
    app.config["TENANT_REGISTRY"] = registry
    app.config["COACH_EMAIL_DOMAIN_MAP"] = coach_email_domain_map(registry)
    return registry


def _safe_count(connection: sqlite3.Connection, table_name: str) -> int:
    if not table_name.replace("_", "").isalnum():
        return 0
    exists = connection.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?",
        (table_name,),
    ).fetchone()
    if exists is None:
        return 0
    row = connection.execute(f'SELECT COUNT(*) FROM "{table_name}"').fetchone()
    return int(row[0] or 0)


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
    hy3_db_path: Path,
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
        row["occurred_at_display"] = str(row.get("occurred_at") or "").replace("T", " ")[:19] + " UTC"

    club_rows: list[dict[str, Any]] = []
    for tenant in registry.all():
        prefix = f"club_{tenant.database_slug}__"
        club_rows.append(
            {
                "slug": tenant.slug,
                "name": tenant.display_name,
                "namespace_slug": tenant.database_slug,
                "swimmers": _safe_count(connection, f"{prefix}swimmers"),
                "results": _safe_count(connection, f"{prefix}results"),
                "hy3_members": _safe_count(connection, f"{prefix}hy3_members"),
                "share_links": _safe_count(connection, f"{prefix}share_links"),
                "groups": _safe_count(connection, f"{prefix}swimmer_groups"),
                "coaches": int(
                    connection.execute(
                        "SELECT COUNT(*) FROM coach_accounts WHERE club_slug = ?",
                        (tenant.slug,),
                    ).fetchone()[0]
                ),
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
        "schema_version": get_schema_version(connection),
        "database_files": [
            {"label": "Results", **file_info(results_db_path)},
            {"label": "HY3", **file_info(hy3_db_path)},
            {"label": "Standards", **file_info(standards_db_path)},
        ],
        "audit_summary": audit_summary(connection, since=(now - timedelta(hours=24)).isoformat()),
        "club_rows": club_rows,
        "logs": logs,
        "actions": distinct_actions(connection),
        "audit_club_slugs": distinct_club_slugs(connection),
        "filters": {"level": level, "club_slug": club_slug, "action": action},
    }
