CREATE INDEX IF NOT EXISTS idx_planned_meets_season_course
ON planned_meets (season_id, course, status, start_date);
