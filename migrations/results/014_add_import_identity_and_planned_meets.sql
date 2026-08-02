ALTER TABLE coach_accounts
ADD COLUMN email_verified_at TEXT;

ALTER TABLE coach_accounts
ADD COLUMN scope_can_manage_meets INTEGER NOT NULL DEFAULT 1;

CREATE TABLE IF NOT EXISTS swimmer_identity_profiles (
    swimmer_id INTEGER PRIMARY KEY,
    first_name TEXT,
    last_name TEXT,
    preferred_name TEXT,
    birth_date TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS swimmer_identity_aliases (
    alias_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_kind TEXT NOT NULL,
    source_key TEXT NOT NULL,
    decision TEXT NOT NULL,
    swimmer_id INTEGER,
    source_name TEXT NOT NULL,
    source_gender TEXT,
    source_birth_date TEXT,
    source_team_code TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    UNIQUE (source_kind, source_key)
);

CREATE TABLE IF NOT EXISTS import_runs (
    import_run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    source_kind TEXT NOT NULL,
    source_file TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    meet_name TEXT,
    meet_start_date TEXT,
    mode TEXT NOT NULL,
    status TEXT NOT NULL,
    planned_meet_id INTEGER,
    swimmer_rows INTEGER NOT NULL DEFAULT 0,
    matched_rows INTEGER NOT NULL DEFAULT 0,
    created_profiles INTEGER NOT NULL DEFAULT 0,
    excluded_rows INTEGER NOT NULL DEFAULT 0,
    results_written INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    completed_at TEXT
);

CREATE TABLE IF NOT EXISTS planned_meets (
    planned_meet_id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    start_date TEXT NOT NULL,
    end_date TEXT,
    venue TEXT,
    course TEXT,
    entry_deadline TEXT,
    notes TEXT,
    status TEXT NOT NULL DEFAULT 'draft',
    season_id INTEGER,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS planned_meet_groups (
    planned_meet_id INTEGER NOT NULL,
    group_id INTEGER NOT NULL,
    member_snapshot_at TEXT NOT NULL,
    PRIMARY KEY (planned_meet_id, group_id)
);

CREATE TABLE IF NOT EXISTS planned_meet_attendance (
    planned_meet_id INTEGER NOT NULL,
    swimmer_id INTEGER NOT NULL,
    attendance_status TEXT NOT NULL DEFAULT 'undecided',
    source_group_id INTEGER,
    added_manually INTEGER NOT NULL DEFAULT 0,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    PRIMARY KEY (planned_meet_id, swimmer_id)
);

CREATE TABLE IF NOT EXISTS planned_meet_result_links (
    planned_meet_id INTEGER NOT NULL,
    imported_meet_id INTEGER NOT NULL,
    source_file TEXT NOT NULL,
    linked_at TEXT NOT NULL,
    linked_by TEXT NOT NULL,
    PRIMARY KEY (planned_meet_id, imported_meet_id, source_file)
);

CREATE INDEX IF NOT EXISTS idx_import_runs_created
ON import_runs (created_at DESC);

CREATE INDEX IF NOT EXISTS idx_planned_meets_dates
ON planned_meets (start_date, status);

CREATE INDEX IF NOT EXISTS idx_planned_meet_attendance_status
ON planned_meet_attendance (planned_meet_id, attendance_status);
