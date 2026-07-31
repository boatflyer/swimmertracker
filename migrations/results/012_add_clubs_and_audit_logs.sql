CREATE TABLE IF NOT EXISTS clubs (
    club_id INTEGER PRIMARY KEY AUTOINCREMENT,
    slug TEXT NOT NULL UNIQUE,
    namespace_slug TEXT NOT NULL UNIQUE,
    display_name TEXT NOT NULL,
    team_codes TEXT NOT NULL DEFAULT '',
    coach_email_domains TEXT NOT NULL DEFAULT '',
    is_default INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    created_by TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_clubs_one_default
ON clubs (is_default)
WHERE is_default = 1;

CREATE TABLE IF NOT EXISTS audit_logs (
    audit_log_id INTEGER PRIMARY KEY AUTOINCREMENT,
    occurred_at TEXT NOT NULL,
    level TEXT NOT NULL,
    category TEXT NOT NULL,
    action TEXT NOT NULL,
    description TEXT NOT NULL,
    club_slug TEXT,
    actor_type TEXT NOT NULL,
    actor_id TEXT,
    actor_email TEXT,
    ip_address TEXT,
    user_agent TEXT,
    request_id TEXT,
    method TEXT,
    path TEXT,
    status_code INTEGER,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    exception_type TEXT,
    traceback_text TEXT
);

CREATE INDEX IF NOT EXISTS idx_audit_logs_occurred_at
ON audit_logs (occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_logs_level_time
ON audit_logs (level, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_logs_club_time
ON audit_logs (club_slug, occurred_at DESC);

CREATE INDEX IF NOT EXISTS idx_audit_logs_action_time
ON audit_logs (action, occurred_at DESC);
