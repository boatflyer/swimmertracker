CREATE TABLE result_link_v34_verification (
    valid INTEGER NOT NULL CHECK (valid = 1)
);

INSERT INTO result_link_v34_verification
SELECT CASE WHEN NOT EXISTS (
    SELECT 1
    FROM result_sources source
    JOIN result_facts fact ON fact.result_id = source.result_id
    JOIN club_athletes athlete
      ON athlete.club_id = source.club_id
     AND athlete.swimmer_id = source.swimmer_id
    LEFT JOIN meet_keys meet
      ON meet.club_id = source.club_id
     AND meet.meet_id = source.meet_id
    WHERE fact.athlete_id != athlete.athlete_id
       OR (source.meet_id IS NULL AND fact.canonical_meet_id IS NOT NULL)
       OR (source.meet_id IS NOT NULL AND meet.canonical_meet_id IS NOT fact.canonical_meet_id)
) THEN 1 ELSE 0 END;

DROP TABLE result_link_v34_verification;

CREATE TRIGGER result_source_fact_guard_insert
BEFORE INSERT ON result_sources
WHEN NOT EXISTS (
    SELECT 1
    FROM result_facts fact
    JOIN club_athletes athlete
      ON athlete.club_id = NEW.club_id
     AND athlete.swimmer_id = NEW.swimmer_id
    LEFT JOIN meet_keys meet
      ON meet.club_id = NEW.club_id
     AND meet.meet_id = NEW.meet_id
    WHERE fact.result_id = NEW.result_id
      AND fact.athlete_id = athlete.athlete_id
      AND (
          (NEW.meet_id IS NULL AND fact.canonical_meet_id IS NULL)
          OR (NEW.meet_id IS NOT NULL AND meet.canonical_meet_id = fact.canonical_meet_id)
      )
)
BEGIN
    SELECT RAISE(ABORT, 'Result source athlete or meet does not match fact');
END;

CREATE TRIGGER result_source_fact_guard_update
BEFORE UPDATE ON result_sources
WHEN NOT EXISTS (
    SELECT 1
    FROM result_facts fact
    JOIN club_athletes athlete
      ON athlete.club_id = NEW.club_id
     AND athlete.swimmer_id = NEW.swimmer_id
    LEFT JOIN meet_keys meet
      ON meet.club_id = NEW.club_id
     AND meet.meet_id = NEW.meet_id
    WHERE fact.result_id = NEW.result_id
      AND fact.athlete_id = athlete.athlete_id
      AND (
          (NEW.meet_id IS NULL AND fact.canonical_meet_id IS NULL)
          OR (NEW.meet_id IS NOT NULL AND meet.canonical_meet_id = fact.canonical_meet_id)
      )
)
BEGIN
    SELECT RAISE(ABORT, 'Result source athlete or meet does not match fact');
END;

CREATE TRIGGER result_fact_link_guard_update
BEFORE UPDATE OF athlete_id, canonical_meet_id, origin ON result_facts
WHEN (
    NEW.athlete_id IS NOT OLD.athlete_id
    OR NEW.canonical_meet_id IS NOT OLD.canonical_meet_id
    OR NEW.origin IS NOT OLD.origin
) AND (
    EXISTS (SELECT 1 FROM result_sources WHERE result_id = OLD.result_id)
    OR EXISTS (SELECT 1 FROM result_grants WHERE result_id = OLD.result_id)
)
BEGIN
    SELECT RAISE(ABORT, 'Linked result identity, meet and origin are immutable');
END;
