CREATE INDEX IF NOT EXISTS idx_results_season_swimmer
ON results (season_id, swimmer_id, event_course);

CREATE INDEX IF NOT EXISTS idx_swimmers_gender_age
ON swimmers (gender, swimmer_age, swimmer_id);
