from __future__ import annotations

import re
import sqlite3
from swimresults.clubs.repository import list_clubs
from pathlib import Path
from typing import Any

from swimresults.platform.tenants import Tenant, TenantRegistry
from swimresults.platform.club_namespace import normalize_club_slug


_DOMAIN_RE = re.compile(
    r"^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$"
)
_TEAM_CODE_RE = re.compile(r"^[A-Z0-9]{2,12}$")


def normalize_club_form(
    *,
    slug: str,
    display_name: str,
    team_codes: str,
    coach_email_domains: str,
) -> dict[str, str]:
    if not slug.strip():
        raise ValueError("Club slug is required.")
    normalized_slug = normalize_club_slug(slug)
    normalized_name = " ".join(display_name.split())
    if not normalized_name:
        raise ValueError("Club name is required.")
    if len(normalized_name) > 100:
        raise ValueError("Club name must be 100 characters or fewer.")
    if len(normalized_slug) < 2 or len(normalized_slug) > 32:
        raise ValueError("Club slug must be between 2 and 32 characters.")

    parsed_team_codes = sorted(
        {item.strip().upper() for item in team_codes.split(",") if item.strip()}
    )
    if not parsed_team_codes:
        parsed_team_codes = [normalized_slug.upper()]
    if any(not _TEAM_CODE_RE.fullmatch(item) for item in parsed_team_codes):
        raise ValueError("Team codes must contain 2–12 letters or numbers.")

    parsed_domains = sorted(
        {
            item.strip().lower().lstrip("@")
            for item in coach_email_domains.split(",")
            if item.strip()
        }
    )
    if any(not _DOMAIN_RE.fullmatch(item) for item in parsed_domains):
        raise ValueError("Enter valid coach email domains separated by commas.")

    return {
        "slug": normalized_slug,
        "display_name": normalized_name,
        "team_codes": ",".join(parsed_team_codes),
        "coach_email_domains": ",".join(parsed_domains),
    }


def tenant_registry_from_rows(
    rows: list[dict[str, Any]],
    *,
    results_db_path: Path,
    standards_db_path: Path,
) -> TenantRegistry:
    tenants: list[Tenant] = []
    default_index = 0
    for index, row in enumerate(rows):
        team_codes = frozenset(
            item.strip().upper()
            for item in str(row.get("team_codes") or "").split(",")
            if item.strip()
        )
        domains = frozenset(
            item.strip().lower()
            for item in str(row.get("coach_email_domains") or "").split(",")
            if item.strip()
        )
        tenants.append(
            Tenant(
                slug=str(row["slug"]),
                display_name=str(row["display_name"]),
                results_db_path=results_db_path,
                standards_db_path=standards_db_path,
                team_codes=team_codes or frozenset({str(row["slug"]).upper()}),
                namespace_slug=str(row.get("namespace_slug") or row["slug"]),
                coach_email_domains=domains,
            )
        )
        if row.get("is_default"):
            default_index = index
    if not tenants:
        raise RuntimeError("At least one club must be configured.")
    default = tenants[default_index]
    return TenantRegistry(
        default=default,
        others=[tenant for tenant in tenants if tenant.slug != default.slug],
    )


def coach_email_domain_map(registry: TenantRegistry) -> dict[str, str]:
    return {
        domain: tenant.slug
        for tenant in registry.all()
        for domain in tenant.coach_email_domains
    }


def refresh_tenant_configuration(
    app: Any, connection: sqlite3.Connection
) -> TenantRegistry:
    registry = tenant_registry_from_rows(
        list_clubs(connection),
        results_db_path=Path(app.config["RESULTS_DB_PATH"]),
        standards_db_path=Path(app.config["STANDARDS_DB_PATH"]),
    )
    app.config["TENANT_REGISTRY"] = registry
    return registry


def update_club_access_settings(connection, form):
    from datetime import UTC, datetime
    from swimresults.clubs.repository import fetch_current_club, save_club_access_settings
    from swimresults.platform.transactions import transaction

    codes = str(form.get("team_codes", ""))
    domains = str(form.get("coach_email_domains", ""))
    if len(codes) > 512 or len(domains) > 2048:
        raise ValueError("Use at most 512 characters for club codes and 2048 for email domains.")
    with transaction(connection):
        club = fetch_current_club(connection)
        if form.get("updated_at") != club["updated_at"]:
            raise ValueError("Club details changed in another session. Refresh before saving.")
        normalized = normalize_club_form(slug=club["slug"], display_name=club["display_name"],
                                         team_codes=codes, coach_email_domains=domains)
        save_club_access_settings(connection, team_codes=normalized["team_codes"],
                                  coach_email_domains=normalized["coach_email_domains"],
                                  updated_at=datetime.now(UTC).isoformat())
