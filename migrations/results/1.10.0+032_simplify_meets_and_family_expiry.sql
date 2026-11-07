DROP TABLE IF EXISTS meet_events;

PRAGMA legacy_alter_table = ON;

ALTER TABLE family_links RENAME TO family_links_before_nullable_expiry;

CREATE TABLE family_links (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    share_link_id INTEGER NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    token_plaintext TEXT,
    label TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT,
    last_used_at TEXT,
    share_scope TEXT NOT NULL DEFAULT 'results_page',
    allowed_season_id INTEGER,
    allowed_gender TEXT,
    allowed_age_group TEXT,
    revoked_at TEXT,
    PRIMARY KEY (club_id, share_link_id)
);

INSERT INTO family_links (
    club_id, share_link_id, token_hash, token_plaintext, label,
    created_by, created_at, expires_at, last_used_at, share_scope,
    allowed_season_id, allowed_gender, allowed_age_group, revoked_at
)
SELECT
    club_id, share_link_id, token_hash, token_plaintext, label,
    created_by, created_at, expires_at, last_used_at, share_scope,
    allowed_season_id, allowed_gender, allowed_age_group, revoked_at
FROM family_links_before_nullable_expiry;

DROP TABLE family_links_before_nullable_expiry;

PRAGMA legacy_alter_table = OFF;
