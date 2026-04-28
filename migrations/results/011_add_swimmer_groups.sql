-- Coach-defined swimmer groups (e.g. "Senior 1", "Pre-Comp"). Lets club
-- admins assign rosters to logical groups for filtering and reporting.
-- Per-tenant by club_namespace convention; the unprefixed tables here are
-- the legacy bootstrap copies the namespace layer mirrors.

CREATE TABLE IF NOT EXISTS swimmer_groups (
    group_id     INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL,
    description  TEXT,
    created_at   TEXT NOT NULL,
    created_by   TEXT NOT NULL,
    updated_at   TEXT NOT NULL,
    UNIQUE (name)
);

CREATE TABLE IF NOT EXISTS swimmer_group_members (
    group_id    INTEGER NOT NULL,
    swimmer_id  INTEGER NOT NULL,
    added_at    TEXT NOT NULL,
    PRIMARY KEY (group_id, swimmer_id)
);

CREATE INDEX IF NOT EXISTS idx_swimmer_group_members_swimmer
    ON swimmer_group_members (swimmer_id);
