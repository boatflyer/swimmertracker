CREATE TABLE IF NOT EXISTS roster_data_migration_markers (
    marker_name TEXT PRIMARY KEY,
    applied_at TEXT NOT NULL,
    status TEXT NOT NULL
);
