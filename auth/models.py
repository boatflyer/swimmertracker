from __future__ import annotations

from typing import TypedDict


class ShareLinkRow(TypedDict):
    share_link_id: int
    token_hash: str
    label: str
    created_by: str
    created_at: str
    expires_at: str
    last_used_at: str | None
    use_count: int
    max_uses: int | None
    share_scope: str
    allowed_season_id: int | None
    allowed_gender: str | None
    allowed_age_group: str | None
    revoked_at: str | None


class ParentPermissions(TypedDict):
    share_link_id: int
    scope: str
    allowed_season_id: int | None
    allowed_gender: str
    allowed_age_group: str
