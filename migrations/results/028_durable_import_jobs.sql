CREATE TABLE import_jobs (
    job_id INTEGER PRIMARY KEY,
    club_namespace TEXT NOT NULL REFERENCES clubs(namespace_slug),
    source_file TEXT NOT NULL,
    source_hash TEXT NOT NULL,
    parser_version TEXT NOT NULL,
    status TEXT NOT NULL CHECK(status IN ('uploaded','parsing','needs_review','ready','importing','completed','failed','cancelled')),
    artifact_json TEXT,
    preview_json TEXT,
    context_json TEXT NOT NULL DEFAULT '{}',
    decisions_json TEXT NOT NULL DEFAULT '{}',
    timings_json TEXT NOT NULL DEFAULT '{}',
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    lease_token TEXT,
    lease_until REAL,
    completed_run_id INTEGER,
    error_message TEXT,
    UNIQUE(club_namespace, source_hash, parser_version)
);
CREATE INDEX import_jobs_pending ON import_jobs(status, job_id);
