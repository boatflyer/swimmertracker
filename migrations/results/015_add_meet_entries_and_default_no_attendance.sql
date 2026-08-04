DELETE FROM planned_meet_attendance
WHERE attendance_status IN ('undecided', 'not_attending');

CREATE TABLE IF NOT EXISTS planned_meet_events (
    planned_meet_id INTEGER NOT NULL,
    event_key TEXT NOT NULL,
    event_distance INTEGER NOT NULL,
    event_stroke TEXT NOT NULL,
    course TEXT NOT NULL,
    is_relay INTEGER NOT NULL DEFAULT 0,
    sort_order INTEGER NOT NULL,
    PRIMARY KEY (planned_meet_id, event_key)
);

CREATE TABLE IF NOT EXISTS planned_meet_entries (
    planned_meet_id INTEGER NOT NULL,
    swimmer_id INTEGER NOT NULL,
    event_key TEXT NOT NULL,
    entry_status TEXT NOT NULL DEFAULT 'entered',
    seed_time TEXT,
    notes TEXT,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    PRIMARY KEY (planned_meet_id, swimmer_id, event_key)
);

CREATE INDEX IF NOT EXISTS idx_planned_meet_entries_swimmer
ON planned_meet_entries (planned_meet_id, swimmer_id);
