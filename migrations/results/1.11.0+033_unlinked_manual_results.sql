CREATE TABLE result_facts_v33 (
    result_id INTEGER PRIMARY KEY,
    athlete_id INTEGER NOT NULL REFERENCES athletes,
    canonical_meet_id INTEGER REFERENCES canonical_meets,
    fact_key TEXT NOT NULL UNIQUE,
    season_id INTEGER,
    swimmer_age INTEGER,
    event_age TEXT,
    event_id TEXT NOT NULL,
    event_name TEXT NOT NULL,
    event_course TEXT,
    event_distance INTEGER,
    event_stroke TEXT,
    num_legs INTEGER,
    round_name TEXT,
    time_text TEXT NOT NULL,
    time_seconds REAL,
    place_text TEXT,
    improvement_text TEXT,
    flags TEXT,
    origin TEXT NOT NULL CHECK (origin IN ('official', 'manual')),
    CHECK (
        (origin = 'official' AND canonical_meet_id IS NOT NULL)
        OR (origin = 'manual' AND canonical_meet_id IS NULL)
    ),
    CHECK (
        origin != 'manual'
        OR (
            event_course IN ('Y', 'S', 'L')
            AND event_distance > 0
            AND event_stroke IN ('1', '2', '3', '4', '5')
            AND num_legs = 1
            AND time_seconds > 0
            AND flags IS NULL
        )
    )
);

INSERT INTO result_facts_v33 (
    result_id, athlete_id, canonical_meet_id, fact_key, season_id,
    swimmer_age, event_age, event_id, event_name, event_course,
    event_distance, event_stroke, num_legs, round_name, time_text,
    time_seconds, place_text, improvement_text, flags, origin
)
SELECT
    result_id, athlete_id, canonical_meet_id, fact_key, season_id,
    swimmer_age, event_age, event_id, event_name, event_course,
    event_distance, event_stroke, num_legs, round_name, time_text,
    time_seconds, place_text, improvement_text, flags, 'official'
FROM result_facts;

CREATE TABLE result_sources_v33 (
    club_id INTEGER NOT NULL REFERENCES clubs,
    swimmer_id INTEGER NOT NULL,
    meet_id INTEGER,
    result_id INTEGER NOT NULL REFERENCES result_facts_v33,
    source_url TEXT,
    result_url TEXT,
    source_key TEXT NOT NULL,
    created_at TEXT,
    created_by TEXT,
    updated_at TEXT,
    updated_by TEXT,
    PRIMARY KEY (club_id, source_key),
    FOREIGN KEY (club_id, swimmer_id)
        REFERENCES club_athletes(club_id, swimmer_id),
    FOREIGN KEY (club_id, meet_id)
        REFERENCES meet_keys(club_id, meet_id),
    CHECK (
        (meet_id IS NULL AND source_url IS NULL)
        OR (meet_id IS NOT NULL AND source_url IS NOT NULL)
    )
);

INSERT INTO result_sources_v33 (
    club_id, swimmer_id, meet_id, result_id, source_url, result_url,
    source_key, created_at, created_by, updated_at, updated_by
)
SELECT
    club_id, swimmer_id, meet_id, result_id, source_url, result_url,
    source_key, NULL, NULL, NULL, NULL
FROM result_sources;

CREATE TABLE result_grants_v33 (
    club_id INTEGER NOT NULL REFERENCES clubs,
    result_id INTEGER NOT NULL REFERENCES result_facts_v33,
    transfer_id INTEGER NOT NULL REFERENCES athlete_transfers,
    PRIMARY KEY (club_id, result_id)
);

INSERT INTO result_grants_v33 (club_id, result_id, transfer_id)
SELECT club_id, result_id, transfer_id
FROM result_grants;

INSERT INTO result_facts_v33 (
    athlete_id, canonical_meet_id, fact_key, season_id, swimmer_age,
    event_age, event_id, event_name, event_course, event_distance,
    event_stroke, num_legs, round_name, time_text, time_seconds,
    place_text, improvement_text, flags, origin
)
SELECT
    athlete.athlete_id,
    NULL,
    json_array(
        'manual', baseline.club_id, athlete.athlete_id, baseline.season_id,
        baseline.event_course, baseline.event_distance,
        baseline.event_stroke, baseline.time_text, baseline.time_seconds
    ),
    baseline.season_id,
    NULL,
    NULL,
    'manual-pb:' || baseline.season_id || ':' || baseline.event_course || ':' ||
        baseline.event_distance || ':' || baseline.event_stroke,
    CAST(baseline.event_distance AS TEXT) || ' ' || baseline.event_course || ' ' ||
        CASE baseline.event_stroke
            WHEN '1' THEN 'Free'
            WHEN '2' THEN 'Back'
            WHEN '3' THEN 'Breast'
            WHEN '4' THEN 'Fly'
            ELSE 'IM'
        END,
    baseline.event_course,
    baseline.event_distance,
    baseline.event_stroke,
    1,
    NULL,
    baseline.time_text,
    baseline.time_seconds,
    NULL,
    NULL,
    NULL,
    'manual'
FROM manual_pb_baselines baseline
JOIN club_athletes athlete
  ON athlete.club_id = baseline.club_id
 AND athlete.swimmer_id = baseline.swimmer_id;

INSERT INTO result_sources_v33 (
    club_id, swimmer_id, meet_id, result_id, source_url, result_url,
    source_key, created_at, created_by, updated_at, updated_by
)
SELECT
    baseline.club_id,
    baseline.swimmer_id,
    NULL,
    fact.result_id,
    NULL,
    NULL,
    json_array(
        'manual', baseline.swimmer_id, baseline.season_id,
        baseline.event_course, baseline.event_distance, baseline.event_stroke
    ),
    baseline.created_at,
    baseline.created_by,
    baseline.updated_at,
    baseline.updated_by
FROM manual_pb_baselines baseline
JOIN club_athletes athlete
  ON athlete.club_id = baseline.club_id
 AND athlete.swimmer_id = baseline.swimmer_id
JOIN result_facts_v33 fact
  ON fact.fact_key = json_array(
      'manual', baseline.club_id, athlete.athlete_id, baseline.season_id,
      baseline.event_course, baseline.event_distance,
      baseline.event_stroke, baseline.time_text, baseline.time_seconds
  );

CREATE TABLE result_model_v33_verification (
    valid INTEGER NOT NULL CHECK (valid = 1)
);

INSERT INTO result_model_v33_verification
SELECT CASE WHEN
    (SELECT COUNT(*) FROM result_facts_v33 WHERE origin = 'official') =
        (SELECT COUNT(*) FROM result_facts)
    AND (SELECT COUNT(*) FROM result_sources_v33 WHERE meet_id IS NOT NULL) =
        (SELECT COUNT(*) FROM result_sources)
    AND (SELECT COUNT(*) FROM result_grants_v33) =
        (SELECT COUNT(*) FROM result_grants)
THEN 1 ELSE 0 END;

INSERT INTO result_model_v33_verification
SELECT CASE WHEN
    (SELECT COUNT(*) FROM manual_pb_baselines) =
        (SELECT COUNT(*)
         FROM result_sources_v33 source
         JOIN result_facts_v33 fact USING (result_id)
         WHERE fact.origin = 'manual')
    AND NOT EXISTS (
        SELECT 1
        FROM manual_pb_baselines baseline
        LEFT JOIN result_sources_v33 source
          ON source.club_id = baseline.club_id
         AND source.swimmer_id = baseline.swimmer_id
         AND source.source_key = json_array(
             'manual', baseline.swimmer_id, baseline.season_id,
             baseline.event_course, baseline.event_distance,
             baseline.event_stroke
         )
        LEFT JOIN result_facts_v33 fact USING (result_id)
        WHERE fact.result_id IS NULL
           OR fact.origin != 'manual'
           OR fact.canonical_meet_id IS NOT NULL
           OR source.meet_id IS NOT NULL
           OR source.source_url IS NOT NULL
           OR source.result_url IS NOT NULL
           OR fact.season_id != baseline.season_id
           OR fact.event_course != baseline.event_course
           OR fact.event_distance != baseline.event_distance
           OR fact.event_stroke != baseline.event_stroke
           OR fact.time_text != baseline.time_text
           OR fact.time_seconds != baseline.time_seconds
           OR source.created_at != baseline.created_at
           OR source.created_by != baseline.created_by
           OR source.updated_at != baseline.updated_at
           OR source.updated_by != baseline.updated_by
    )
    AND NOT EXISTS (
        SELECT result_id
        FROM result_sources_v33
        JOIN result_facts_v33 USING (result_id)
        WHERE origin = 'manual'
        GROUP BY result_id
        HAVING COUNT(*) != 1
    )
    AND NOT EXISTS (
        SELECT 1
        FROM result_grants_v33 grant_row
        JOIN result_facts_v33 fact USING (result_id)
        WHERE fact.origin = 'manual'
    )
THEN 1 ELSE 0 END;

INSERT INTO result_model_v33_verification
SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END
FROM pragma_foreign_key_check;

DROP TABLE result_model_v33_verification;
DROP TABLE result_grants;
DROP TABLE result_sources;
DROP TABLE result_facts;
DROP TABLE manual_pb_baselines;

ALTER TABLE result_facts_v33 RENAME TO result_facts;
ALTER TABLE result_sources_v33 RENAME TO result_sources;
ALTER TABLE result_grants_v33 RENAME TO result_grants;

CREATE INDEX source_result_lookup
ON result_sources(result_id, club_id);

CREATE INDEX source_meet_lookup
ON result_sources(club_id, meet_id, source_url);

CREATE INDEX fact_athlete_lookup
ON result_facts(athlete_id, canonical_meet_id);

CREATE INDEX manual_result_lookup
ON result_facts(
    athlete_id, event_course, event_distance, event_stroke, season_id
)
WHERE origin = 'manual';

CREATE UNIQUE INDEX club_manual_result_key
ON result_sources(club_id, swimmer_id, result_id)
WHERE meet_id IS NULL AND source_url IS NULL;

CREATE TRIGGER result_source_origin_guard_insert
BEFORE INSERT ON result_sources
BEGIN
    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1 FROM result_facts WHERE result_id = NEW.result_id
        )
        THEN RAISE(ABORT, 'Unknown result fact')
        WHEN (
            SELECT origin = 'manual' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND (
            NEW.meet_id IS NOT NULL
            OR NEW.source_url IS NOT NULL
            OR NEW.result_url IS NOT NULL
        )
        THEN RAISE(ABORT, 'Manual results cannot have a meet or source')
        WHEN (
            SELECT origin = 'official' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND (NEW.meet_id IS NULL OR NEW.source_url IS NULL)
        THEN RAISE(ABORT, 'Official results require a meet and source')
        WHEN (
            SELECT origin = 'manual' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND EXISTS (
            SELECT 1 FROM result_sources WHERE result_id = NEW.result_id
        )
        THEN RAISE(ABORT, 'Manual results have exactly one club owner')
    END;
END;

CREATE TRIGGER result_source_origin_guard_update
BEFORE UPDATE ON result_sources
BEGIN
    SELECT CASE
        WHEN NOT EXISTS (
            SELECT 1 FROM result_facts WHERE result_id = NEW.result_id
        )
        THEN RAISE(ABORT, 'Unknown result fact')
        WHEN (
            SELECT origin = 'manual' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND (
            NEW.meet_id IS NOT NULL
            OR NEW.source_url IS NOT NULL
            OR NEW.result_url IS NOT NULL
        )
        THEN RAISE(ABORT, 'Manual results cannot have a meet or source')
        WHEN (
            SELECT origin = 'official' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND (NEW.meet_id IS NULL OR NEW.source_url IS NULL)
        THEN RAISE(ABORT, 'Official results require a meet and source')
        WHEN (
            SELECT origin = 'manual' FROM result_facts
            WHERE result_id = NEW.result_id
        ) AND EXISTS (
            SELECT 1 FROM result_sources
            WHERE result_id = NEW.result_id AND rowid != OLD.rowid
        )
        THEN RAISE(ABORT, 'Manual results have exactly one club owner')
    END;
END;

CREATE TRIGGER manual_result_cleanup_after_source_delete
AFTER DELETE ON result_sources
WHEN EXISTS (
    SELECT 1 FROM result_facts
    WHERE result_id = OLD.result_id AND origin = 'manual'
)
BEGIN
    DELETE FROM result_facts
    WHERE result_id = OLD.result_id
      AND origin = 'manual'
      AND NOT EXISTS (
          SELECT 1 FROM result_sources WHERE result_id = OLD.result_id
      )
      AND NOT EXISTS (
          SELECT 1 FROM result_grants WHERE result_id = OLD.result_id
      );
END;

CREATE TRIGGER manual_result_grant_guard_insert
BEFORE INSERT ON result_grants
WHEN EXISTS (
    SELECT 1 FROM result_facts
    WHERE result_id = NEW.result_id AND origin = 'manual'
)
BEGIN
    SELECT RAISE(ABORT, 'Manual results cannot be transferred');
END;

CREATE TRIGGER manual_result_grant_guard_update
BEFORE UPDATE OF result_id ON result_grants
WHEN EXISTS (
    SELECT 1 FROM result_facts
    WHERE result_id = NEW.result_id AND origin = 'manual'
)
BEGIN
    SELECT RAISE(ABORT, 'Manual results cannot be transferred');
END;

CREATE TABLE result_model_v33_final_verification (
    valid INTEGER NOT NULL CHECK (valid = 1)
);

INSERT INTO result_model_v33_final_verification
SELECT CASE WHEN COUNT(*) = 0 THEN 1 ELSE 0 END
FROM pragma_foreign_key_check;

DROP TABLE result_model_v33_final_verification;
