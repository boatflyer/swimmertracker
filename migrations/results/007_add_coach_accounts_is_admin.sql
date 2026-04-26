-- Add is_admin column for app-level admin promotions.
-- Admins can manage any club, approve coach signups, and promote other coaches.
ALTER TABLE coach_accounts ADD COLUMN is_admin INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_coach_accounts_is_admin ON coach_accounts (is_admin);
