from dataclasses import dataclass
from flask import g, session
from swimresults.access.context import effective_auth_role
from swimresults.platform.request_db import current_tenant, get_results_db
from swimresults.clubs.repository import fetch_club_by_slug


@dataclass(frozen=True)
class AccessContext:
    club_id: int
    club_slug: str
    principal_id: str
    role: str
    capabilities: frozenset[str]
    family_scope: str
    gender: str
    age_group: str
    season_id: int | None
    parent_permissions: dict
    coach_scope: dict
    can_manage_meets: bool

    @classmethod
    def from_request(cls):
        tenant = current_tenant()
        club = fetch_club_by_slug(get_results_db(), tenant.slug)
        if club is None:
            raise LookupError("Club not found")
        family = g.get("parent_permissions") or {}
        coach = g.get("coach_scope") or {}
        capabilities = set()
        if family or coach.get("can_view", True):
            capabilities.update({"results.read", "relays.read", "dashboard.read"})
        if not family and coach.get("can_upload", True):
            capabilities.add("imports.manage")
        return cls(
            int(club["club_id"]),
            tenant.slug,
            str(
                session.get("coach_account_id")
                or session.get("share_link_id")
                or session.get("admin_email")
                or "owner"
            ),
            effective_auth_role(),
            frozenset(capabilities),
            str(family.get("scope") or ""),
            str(family.get("allowed_gender") or coach.get("allowed_gender") or ""),
            str(
                family.get("allowed_age_group") or coach.get("allowed_age_group") or ""
            ),
            family.get("allowed_season_id"),
            family,
            coach,
            not family and bool(coach.get("can_manage_meets", True)),
        )
