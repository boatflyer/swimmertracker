CREATE TABLE api_commands (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    principal TEXT NOT NULL,
    command TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL,
    PRIMARY KEY(club_id, principal, command, idempotency_key)
);
CREATE TABLE import_attempts (
    attempt_id INTEGER PRIMARY KEY,
    job_id INTEGER NOT NULL REFERENCES import_jobs(job_id),
    lease_token TEXT NOT NULL UNIQUE,
    stage TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    outcome TEXT,
    error_code TEXT
);
CREATE INDEX import_attempts_job ON import_attempts(job_id, attempt_id);
CREATE TABLE import_worker_status (
    worker_id TEXT PRIMARY KEY,
    heartbeat_at REAL NOT NULL
);
UPDATE import_jobs SET decisions_json = json_object(
    'mode', COALESCE(json_extract(decisions_json, '$.mode_0'), ''),
    'planned_meet_id', CASE WHEN json_extract(decisions_json, '$.planned_meet_id_0') GLOB '[0-9]*' THEN CAST(json_extract(decisions_json, '$.planned_meet_id_0') AS INTEGER) ELSE NULL END,
    'create_meet', json(CASE WHEN json_extract(decisions_json, '$.planned_meet_id_0') = 'new' THEN 'true' ELSE 'false' END),
    'decisions', json(COALESCE((SELECT json_group_object(substr(key,12),value) FROM json_each(import_jobs.decisions_json) WHERE key LIKE 'decision_0_%'), '{}')),
    'reviewed_by', COALESCE(json_extract(decisions_json, '$._reviewed_by'), created_by)
) WHERE decisions_json != '{}';
