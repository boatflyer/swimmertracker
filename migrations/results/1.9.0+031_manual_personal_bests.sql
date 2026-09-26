CREATE TABLE IF NOT EXISTS manual_pb_baselines (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    swimmer_id INTEGER NOT NULL,
    season_id INTEGER NOT NULL,
    event_course TEXT NOT NULL,
    event_distance INTEGER NOT NULL,
    event_stroke TEXT NOT NULL,
    time_text TEXT NOT NULL,
    time_seconds REAL NOT NULL,
    created_at TEXT NOT NULL,
    created_by TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    updated_by TEXT NOT NULL,
    CHECK (event_course IN ('Y', 'S', 'L')),
    CHECK (event_distance > 0),
    CHECK (event_stroke IN ('1', '2', '3', '4', '5')),
    CHECK (time_seconds > 0),
    PRIMARY KEY (
        club_id, swimmer_id, season_id, event_course,
        event_distance, event_stroke
    ),
    FOREIGN KEY (club_id, swimmer_id)
        REFERENCES club_athletes(club_id, swimmer_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS manual_pb_lookup
ON manual_pb_baselines (
    club_id, swimmer_id, event_course,
    event_distance, event_stroke, season_id
);
