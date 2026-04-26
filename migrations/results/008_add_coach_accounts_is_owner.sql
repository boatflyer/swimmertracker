-- Owner role: highest tier above admin. Owners can manage admins (other
-- admins cannot demote/revoke owners). At most a small number of accounts
-- should carry this flag — typically just the project operator.
ALTER TABLE coach_accounts ADD COLUMN is_owner INTEGER NOT NULL DEFAULT 0;
CREATE INDEX IF NOT EXISTS idx_coach_accounts_is_owner ON coach_accounts (is_owner);
