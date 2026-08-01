CREATE TABLE IF NOT EXISTS coach_password_resets (
    reset_id INTEGER PRIMARY KEY AUTOINCREMENT,
    coach_account_id INTEGER NOT NULL,
    token_hash TEXT UNIQUE NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    consumed_at TEXT,
    FOREIGN KEY (coach_account_id) REFERENCES coach_accounts(coach_account_id)
);

CREATE INDEX IF NOT EXISTS idx_coach_password_resets_account
ON coach_password_resets (coach_account_id);
