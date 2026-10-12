ALTER TABLE club_branding RENAME COLUMN accent_color TO theme_key;
UPDATE club_branding SET theme_key = CASE
  WHEN theme_key IN ('#00ffff','#4a86e8','#0000ff','#d0e0e3','#c9daf8','#cfe2f3','#a2c4c9','#a4c2f4','#9fc5e8','#76a5af','#6d9eeb','#6fa8dc','#45818e','#3c78d8','#3d85c6','#134f5c','#1155cc','#0b5394','#0c343d','#1c4587','#073763') THEN 'ocean'
  WHEN theme_key IN ('#00ff00','#d9ead3','#b6d7a8','#93c47d','#6aa84f','#38761d','#274e13') THEN 'forest'
  WHEN theme_key IN ('#9900ff','#ff00ff','#d9d2e9','#ead1dc','#b4a7d6','#d5a6bd','#8e7cc3','#c27ba0','#674ea7','#a64d79','#351c75','#741b47','#20124d','#4c1130') THEN 'plum'
  WHEN theme_key IN ('#000000','#434343','#666666','#999999','#b7b7b7','#cccccc','#d9d9d9','#efefef','#f3f3f3','#ffffff') THEN 'slate'
  ELSE 'warm' END;
ALTER TABLE coach_accounts ADD COLUMN display_name TEXT NOT NULL DEFAULT '';
ALTER TABLE coach_accounts ADD COLUMN auth_revision INTEGER NOT NULL DEFAULT 0 CHECK(auth_revision >= 0);
ALTER TABLE coach_accounts ADD COLUMN bootstrap_email TEXT;
CREATE UNIQUE INDEX coach_bootstrap_identity ON coach_accounts(club_slug, bootstrap_email) WHERE bootstrap_email IS NOT NULL;
CREATE TABLE account_email_changes (
  token_hash TEXT PRIMARY KEY,
  coach_account_id INTEGER NOT NULL REFERENCES coach_accounts(coach_account_id) ON DELETE CASCADE,
  new_email TEXT NOT NULL,
  auth_revision INTEGER NOT NULL,
  created_at TEXT NOT NULL,
  expires_at TEXT NOT NULL,
  consumed_at TEXT
);
CREATE INDEX account_email_changes_account ON account_email_changes(coach_account_id);
