CREATE TABLE IF NOT EXISTS club_branding (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    settings_id TEXT NOT NULL DEFAULT 'brand' CHECK(settings_id='brand'),
    short_name TEXT NOT NULL DEFAULT '',
    accent_color TEXT,
    logo_data BLOB,
    revision INTEGER NOT NULL DEFAULT 1 CHECK(revision>0),
    PRIMARY KEY(club_id,settings_id)
);
CREATE TABLE IF NOT EXISTS club_invitations (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    invitation_id TEXT NOT NULL,
    email TEXT NOT NULL,
    token_hash TEXT NOT NULL UNIQUE,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    sent_at TEXT,
    accepted_at TEXT,
    cancelled_at TEXT,
    delivery_failed_at TEXT,
    PRIMARY KEY(club_id,invitation_id),
    CHECK(accepted_at IS NULL OR cancelled_at IS NULL)
);
CREATE INDEX IF NOT EXISTS club_invitation_email ON club_invitations(club_id,email);
