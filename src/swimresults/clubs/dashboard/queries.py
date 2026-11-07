from .repository import fetch_dashboard_snapshot
from .service import build_dashboard_summary


def dashboard_summary(connection, arguments, access):
    return build_dashboard_summary(
        connection,
        club_slug=access.club_slug,
        fetch_snapshot_fn=fetch_dashboard_snapshot,
        can_upload="imports.manage" in access.capabilities,
        is_admin_or_owner=access.role == "admin",
    )
