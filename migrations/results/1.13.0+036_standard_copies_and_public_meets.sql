ALTER TABLE club_standard_sets ADD COLUMN replaces_standard_set_id TEXT;
ALTER TABLE club_meets ADD COLUMN public_id TEXT NOT NULL DEFAULT '';
UPDATE club_meets SET public_id=lower(hex(randomblob(16)));
CREATE UNIQUE INDEX club_meet_public_id ON club_meets(public_id);
CREATE TRIGGER assign_meet_public_id AFTER INSERT ON club_meets WHEN NEW.public_id='' BEGIN
    UPDATE club_meets SET public_id=lower(hex(randomblob(16)))
    WHERE club_id=NEW.club_id AND planned_meet_id=NEW.planned_meet_id;
END;
CREATE TRIGGER immutable_meet_public_id BEFORE UPDATE OF public_id ON club_meets
WHEN OLD.public_id!='' AND NEW.public_id IS NOT OLD.public_id BEGIN
    SELECT RAISE(ABORT, 'Meet page ID is immutable.');
END;

CREATE TEMP TABLE reference_groups AS
SELECT source, CASE WHEN family='illinois' AND meet_level IN ('regional','age_group_champs')
    THEN 'illinois_age_group:' || source_season ELSE source END AS reference_key
FROM time_standards GROUP BY source;
CREATE TEMP TABLE merged_reference_settings AS
SELECT settings.club_id, stable_public_id('standard', groups.reference_key) AS standard_set_id,
    CASE WHEN groups.reference_key LIKE 'illinois_age_group:%'
         THEN 'Illinois Age Groups and Regionals' ELSE MAX(settings.name) END AS name,
    groups.reference_key AS reference_source,
    MAX(COALESCE(preference.enabled, 1)) AS enabled,
    MIN(COALESCE(preference.removed, 0)) AS removed,
    MAX(settings.revision)+1 AS revision
FROM club_standard_sets settings
JOIN reference_groups selected ON selected.source=settings.reference_source
JOIN reference_groups groups ON groups.reference_key=selected.reference_key
LEFT JOIN club_standard_sets preference ON preference.club_id=settings.club_id AND preference.reference_source=groups.source
GROUP BY settings.club_id, groups.reference_key;
DELETE FROM club_standard_sets WHERE reference_source IN (SELECT source FROM reference_groups);
INSERT INTO club_standard_sets(club_id,standard_set_id,name,reference_source,enabled,removed,revision)
SELECT club_id,standard_set_id,name,reference_source,enabled,removed,revision FROM merged_reference_settings;
DROP TABLE merged_reference_settings;
DROP TABLE reference_groups;
