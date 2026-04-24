ALTER TABLE swimmers ADD COLUMN usaswimming_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_swimmers_usaswimming_id
    ON swimmers (usaswimming_id)
    WHERE usaswimming_id IS NOT NULL;

-- Backfill the same column on known tenant-namespaced tables.
-- The migration runner ignores "duplicate column name" and "no such table" errors,
-- so it is safe to include rows for tenants that may not exist on every install.
ALTER TABLE club_fmc__swimmers ADD COLUMN usaswimming_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_club_fmc_swimmers_usaswimming_id
    ON club_fmc__swimmers (usaswimming_id)
    WHERE usaswimming_id IS NOT NULL;

ALTER TABLE club_rise__swimmers ADD COLUMN usaswimming_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS idx_club_rise_swimmers_usaswimming_id
    ON club_rise__swimmers (usaswimming_id)
    WHERE usaswimming_id IS NOT NULL;
