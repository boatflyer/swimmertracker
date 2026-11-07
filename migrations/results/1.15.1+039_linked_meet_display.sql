CREATE INDEX IF NOT EXISTS idx_meet_source_display
    ON meet_source_links (club_id, imported_meet_id, source_file);

UPDATE club_meets
SET name = '2026 FMC Red, White, Blue Intersquad',
    updated_at = strftime('%Y-%m-%dT%H:%M:%f+00:00', 'now')
WHERE club_id = (SELECT club_id FROM clubs WHERE namespace_slug = 'fmc')
  AND planned_meet_id = 11
  AND name = 'FMC Time Trial'
  AND start_date = '2026-10-02'
  AND EXISTS (
      SELECT 1 FROM meet_source_links l
      JOIN meet_participants p
        ON p.club_id = l.club_id AND p.meet_id = l.imported_meet_id
       AND p.source_url = l.source_file
      WHERE l.club_id = club_meets.club_id
        AND l.planned_meet_id = club_meets.planned_meet_id
        AND l.imported_meet_id = 4135973059
        AND p.meet_name = '2026 FMC Red, White, Blue Intersquad'
        AND p.meet_date = '2026-10-02'
  );
