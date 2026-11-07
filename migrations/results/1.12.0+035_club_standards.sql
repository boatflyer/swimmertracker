CREATE TABLE IF NOT EXISTS club_standard_sets (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    standard_set_id TEXT NOT NULL,
    name TEXT NOT NULL,
    reference_source TEXT,
    enabled INTEGER NOT NULL DEFAULT 1 CHECK(enabled IN (0,1)),
    removed INTEGER NOT NULL DEFAULT 0 CHECK(removed IN (0,1)),
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision > 0),
    PRIMARY KEY(club_id, standard_set_id),
    UNIQUE(club_id, reference_source),
    CHECK(removed = 0 OR (reference_source IS NOT NULL AND enabled = 0))
);
CREATE TABLE IF NOT EXISTS club_standard_tables (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    standard_set_id TEXT NOT NULL,
    age_group TEXT NOT NULL,
    gender TEXT NOT NULL CHECK(gender IN ('M','F')),
    course TEXT NOT NULL CHECK(course IN ('SCY','SCM','LCM')),
    rows_json TEXT NOT NULL CHECK(json_valid(rows_json) AND json_type(rows_json)='array'),
    PRIMARY KEY(club_id, standard_set_id, age_group, gender, course),
    FOREIGN KEY(club_id, standard_set_id) REFERENCES club_standard_sets(club_id, standard_set_id) ON DELETE CASCADE
);
