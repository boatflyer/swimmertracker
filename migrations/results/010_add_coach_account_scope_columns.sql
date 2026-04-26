ALTER TABLE coach_accounts
ADD COLUMN scope_can_view INTEGER NOT NULL DEFAULT 1;

ALTER TABLE coach_accounts
ADD COLUMN scope_can_share INTEGER NOT NULL DEFAULT 1;

ALTER TABLE coach_accounts
ADD COLUMN scope_can_upload INTEGER NOT NULL DEFAULT 1;

ALTER TABLE coach_accounts
ADD COLUMN scope_gender TEXT NOT NULL DEFAULT '';

ALTER TABLE coach_accounts
ADD COLUMN scope_age_group TEXT NOT NULL DEFAULT '';

UPDATE coach_accounts
SET
    scope_can_view = COALESCE(scope_can_view, 1),
    scope_can_share = COALESCE(scope_can_share, 1),
    scope_can_upload = COALESCE(scope_can_upload, 1),
    scope_gender = COALESCE(scope_gender, ''),
    scope_age_group = COALESCE(scope_age_group, '');
