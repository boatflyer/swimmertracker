ALTER TABLE share_links ADD COLUMN share_scope TEXT NOT NULL DEFAULT 'results_page';
ALTER TABLE share_links ADD COLUMN allowed_season_id INTEGER;
ALTER TABLE share_links ADD COLUMN allowed_gender TEXT;
ALTER TABLE share_links ADD COLUMN allowed_age_group TEXT;
