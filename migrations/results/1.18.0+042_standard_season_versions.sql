ALTER TABLE club_standard_sets ADD COLUMN applies_from_season INTEGER
    CHECK(applies_from_season IS NULL OR (typeof(applies_from_season)='integer' AND applies_from_season BETWEEN -96 AND 203));
ALTER TABLE club_standard_sets ADD COLUMN applies_through_season INTEGER
    CHECK(applies_through_season IS NULL OR (typeof(applies_through_season)='integer' AND applies_through_season BETWEEN -96 AND 203));
CREATE TEMP TABLE standard_version_preflight (
    valid INTEGER CONSTRAINT standard_versions_must_not_overlap CHECK(valid=1)
);
INSERT INTO standard_version_preflight
SELECT 0 WHERE EXISTS (
    SELECT 1 FROM club_standard_sets first JOIN club_standard_sets second
        ON first.club_id=second.club_id AND first.standard_set_id<second.standard_set_id
        AND COALESCE(first.replaces_standard_set_id,first.standard_set_id)=COALESCE(second.replaces_standard_set_id,second.standard_set_id)
    WHERE first.reference_source IS NULL AND second.reference_source IS NULL
        AND first.enabled=1 AND second.enabled=1
);
DROP TABLE standard_version_preflight;
CREATE TABLE club_standard_revisions (
    club_id INTEGER NOT NULL REFERENCES clubs(club_id),
    standard_set_id TEXT NOT NULL,
    revision INTEGER NOT NULL CHECK(revision>0),
    action TEXT NOT NULL CHECK(action IN ('baseline','save','apply','delete','split')),
    actor TEXT NOT NULL,
    created_at TEXT NOT NULL,
    snapshot_json TEXT NOT NULL CHECK(json_valid(snapshot_json) AND json_type(snapshot_json)='object'),
    PRIMARY KEY(club_id,standard_set_id,revision)
);
INSERT INTO club_standard_revisions
SELECT s.club_id,s.standard_set_id,s.revision,'baseline','migration-042',strftime('%Y-%m-%dT%H:%M:%fZ','now'),
    json_object('standard_set_id',s.standard_set_id,'name',s.name,'reference_source',s.reference_source,
        'replaces_standard_set_id',s.replaces_standard_set_id,'enabled',s.enabled,'removed',s.removed,'revision',s.revision,
        'applies_from_season',NULL,'applies_through_season',NULL,
        'tables',json(COALESCE((SELECT json_group_array(json_object('age_group',t.age_group,'gender',t.gender,
            'course',t.course,'rows',json(t.rows_json))) FROM club_standard_tables t
            WHERE t.club_id=s.club_id AND t.standard_set_id=s.standard_set_id),'[]')))
FROM club_standard_sets s;
CREATE INDEX standard_version_ranges ON club_standard_sets(club_id,COALESCE(replaces_standard_set_id,standard_set_id),enabled,applies_from_season,applies_through_season);
CREATE TRIGGER standard_revision_immutable_update BEFORE UPDATE ON club_standard_revisions BEGIN
    SELECT RAISE(ABORT,'Standards revision history is immutable.');
END;
CREATE TRIGGER standard_revision_immutable_delete BEFORE DELETE ON club_standard_revisions BEGIN
    SELECT RAISE(ABORT,'Standards revision history is immutable.');
END;
CREATE TRIGGER standard_version_range_insert BEFORE INSERT ON club_standard_sets BEGIN
    SELECT CASE WHEN NEW.applies_from_season IS NOT NULL AND NEW.applies_through_season IS NOT NULL
        AND NEW.applies_from_season>NEW.applies_through_season THEN RAISE(ABORT,'Invalid standards season range.') END;
    SELECT CASE WHEN NEW.reference_source IS NULL AND NEW.enabled=1 AND EXISTS (
        SELECT 1 FROM club_standard_sets other
        WHERE other.club_id=NEW.club_id AND other.standard_set_id!=NEW.standard_set_id
            AND other.reference_source IS NULL AND other.enabled=1
            AND COALESCE(other.replaces_standard_set_id,other.standard_set_id)=COALESCE(NEW.replaces_standard_set_id,NEW.standard_set_id)
            AND (NEW.applies_from_season IS NULL OR other.applies_through_season IS NULL OR NEW.applies_from_season<=other.applies_through_season)
            AND (other.applies_from_season IS NULL OR NEW.applies_through_season IS NULL OR other.applies_from_season<=NEW.applies_through_season)
    ) THEN RAISE(ABORT,'Standards versions cannot overlap.') END;
END;
CREATE TRIGGER standard_version_range_update BEFORE UPDATE ON club_standard_sets BEGIN
    SELECT CASE WHEN NEW.applies_from_season IS NOT NULL AND NEW.applies_through_season IS NOT NULL
        AND NEW.applies_from_season>NEW.applies_through_season THEN RAISE(ABORT,'Invalid standards season range.') END;
    SELECT CASE WHEN NEW.reference_source IS NULL AND NEW.enabled=1 AND EXISTS (
        SELECT 1 FROM club_standard_sets other
        WHERE other.club_id=NEW.club_id AND other.standard_set_id!=NEW.standard_set_id
            AND other.reference_source IS NULL AND other.enabled=1
            AND COALESCE(other.replaces_standard_set_id,other.standard_set_id)=COALESCE(NEW.replaces_standard_set_id,NEW.standard_set_id)
            AND (NEW.applies_from_season IS NULL OR other.applies_through_season IS NULL OR NEW.applies_from_season<=other.applies_through_season)
            AND (other.applies_from_season IS NULL OR NEW.applies_through_season IS NULL OR other.applies_from_season<=NEW.applies_through_season)
    ) THEN RAISE(ABORT,'Standards versions cannot overlap.') END;
END;
