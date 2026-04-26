-- Consolidate coach account privilege flags into a single role column.
-- Roles:
--   coach: normal coach account
--   admin: admin console access
--   owner: full admin rights including owner management

CREATE TABLE coach_accounts_new (
    coach_account_id INTEGER PRIMARY KEY AUTOINCREMENT,
    email TEXT NOT NULL,
    club_slug TEXT NOT NULL,
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved_at TEXT,
    is_active INTEGER NOT NULL DEFAULT 0,
    role TEXT NOT NULL DEFAULT 'coach',
    UNIQUE(email, club_slug)
);

INSERT INTO coach_accounts_new (
    coach_account_id,
    email,
    club_slug,
    password_hash,
    created_at,
    approved_at,
    is_active,
    role
)
SELECT
    coach_account_id,
    email,
    club_slug,
    password_hash,
    created_at,
    approved_at,
    is_active,
    CASE
        WHEN COALESCE(is_owner, 0) = 1 THEN 'owner'
        WHEN COALESCE(is_admin, 0) = 1 THEN 'admin'
        ELSE 'coach'
    END AS role
FROM coach_accounts;

DROP TABLE coach_accounts;
ALTER TABLE coach_accounts_new RENAME TO coach_accounts;

CREATE INDEX IF NOT EXISTS idx_coach_accounts_club_email
ON coach_accounts (club_slug, email);

CREATE INDEX IF NOT EXISTS idx_coach_accounts_role
ON coach_accounts (role);
