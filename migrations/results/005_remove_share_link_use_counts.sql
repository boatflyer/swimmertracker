CREATE TABLE IF NOT EXISTS share_links_new (
    share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    share_scope TEXT NOT NULL DEFAULT 'results_page',
    allowed_season_id INTEGER,
    allowed_gender TEXT,
    allowed_age_group TEXT,
    revoked_at TEXT
);

INSERT INTO share_links_new (
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
)
SELECT
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
FROM share_links;

DROP TABLE share_links;
ALTER TABLE share_links_new RENAME TO share_links;
CREATE INDEX IF NOT EXISTS idx_share_links_expires ON share_links (expires_at);

CREATE TABLE IF NOT EXISTS club_fmc__share_links_new (
    share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    share_scope TEXT NOT NULL DEFAULT 'results_page',
    allowed_season_id INTEGER,
    allowed_gender TEXT,
    allowed_age_group TEXT,
    revoked_at TEXT
);

INSERT INTO club_fmc__share_links_new (
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
)
SELECT
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
FROM club_fmc__share_links;

DROP TABLE club_fmc__share_links;
ALTER TABLE club_fmc__share_links_new RENAME TO club_fmc__share_links;
CREATE INDEX IF NOT EXISTS idx_fmc_share_links_expires ON club_fmc__share_links (expires_at);

CREATE TABLE IF NOT EXISTS club_rise__share_links_new (
    share_link_id INTEGER PRIMARY KEY AUTOINCREMENT,
    token_hash TEXT UNIQUE NOT NULL,
    label TEXT NOT NULL,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    last_used_at TEXT,
    share_scope TEXT NOT NULL DEFAULT 'results_page',
    allowed_season_id INTEGER,
    allowed_gender TEXT,
    allowed_age_group TEXT,
    revoked_at TEXT
);

INSERT INTO club_rise__share_links_new (
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
)
SELECT
    share_link_id,
    token_hash,
    label,
    created_by,
    created_at,
    expires_at,
    last_used_at,
    share_scope,
    allowed_season_id,
    allowed_gender,
    allowed_age_group,
    revoked_at
FROM club_rise__share_links;

DROP TABLE club_rise__share_links;
ALTER TABLE club_rise__share_links_new RENAME TO club_rise__share_links;
CREATE INDEX IF NOT EXISTS idx_rise_share_links_expires ON club_rise__share_links (expires_at);
