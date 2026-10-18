ALTER TABLE club_athletes ADD COLUMN imported_age INTEGER CHECK(imported_age IS NULL OR imported_age>=0);
ALTER TABLE club_athletes ADD COLUMN age_revision INTEGER NOT NULL DEFAULT 0 CHECK(age_revision>=0);
ALTER TABLE club_athletes ADD COLUMN age_source TEXT NOT NULL DEFAULT 'unknown' CHECK(age_source IN ('dob','imported_age','unknown'));
ALTER TABLE club_athletes ADD COLUMN age_calculated_on TEXT;
ALTER TABLE club_athletes ADD COLUMN next_age_refresh_on TEXT;
CREATE INDEX club_athlete_age_due ON club_athletes(club_id,next_age_refresh_on,swimmer_id);
CREATE TABLE IF NOT EXISTS roster_age_assignments (
 club_id INTEGER NOT NULL REFERENCES clubs(club_id),
 team_roster_id INTEGER NOT NULL, swimmer_id INTEGER NOT NULL,
 assignment_json TEXT NOT NULL CHECK(json_valid(assignment_json) AND json_type(assignment_json)='object'),
 assigned_at TEXT NOT NULL, assigned_by TEXT NOT NULL,
 PRIMARY KEY(club_id,team_roster_id,swimmer_id),
 FOREIGN KEY(club_id,team_roster_id) REFERENCES rosters(club_id,team_roster_id) ON DELETE CASCADE,
 FOREIGN KEY(club_id,swimmer_id) REFERENCES club_athletes(club_id,swimmer_id) ON DELETE RESTRICT);
CREATE INDEX season_assignment_swimmer ON roster_age_assignments(club_id,swimmer_id,team_roster_id);
CREATE TABLE IF NOT EXISTS club_age_refresh_state (
 club_id INTEGER NOT NULL REFERENCES clubs(club_id), singleton INTEGER NOT NULL CHECK(singleton=1),
 completed_on TEXT NOT NULL, PRIMARY KEY(club_id,singleton));
UPDATE club_athletes SET imported_age=CASE WHEN swimmer_age>=0 AND swimmer_url NOT LIKE 'manual://%' AND swimmer_url NOT LIKE 'athlete://%' THEN swimmer_age END;
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection((SELECT p.birth_date FROM athlete_profiles p WHERE p.club_id=club_athletes.club_id AND p.swimmer_id=club_athletes.swimmer_id),imported_age))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE 1=1;
INSERT INTO roster_age_assignments(club_id,team_roster_id,swimmer_id,assignment_json,assigned_at,assigned_by)
 SELECT m.club_id,m.team_roster_id,m.swimmer_id,
 season_age_assignment(r.season_id,r.course_type,p.birth_date,m.eligibility_age),
 strftime('%Y-%m-%dT%H:%M:%fZ','now'),'migration:41'
 FROM roster_members m JOIN rosters r USING(club_id,team_roster_id)
 LEFT JOIN athlete_profiles p ON p.club_id=m.club_id AND p.swimmer_id=m.swimmer_id
 WHERE r.roster_kind='seasonal';
INSERT INTO club_age_refresh_state SELECT club_id,1,date('now','-5 hours') FROM clubs;
CREATE TRIGGER save_season_age_assignment AFTER INSERT ON roster_members
 BEGIN
 INSERT INTO roster_age_assignments(club_id,team_roster_id,swimmer_id,assignment_json,assigned_at,assigned_by)
 SELECT NEW.club_id,NEW.team_roster_id,NEW.swimmer_id,
 season_age_assignment(r.season_id,r.course_type,p.birth_date,
 COALESCE(s.imported_age,NEW.eligibility_age)),NEW.added_at,NEW.added_by
 FROM rosters r JOIN club_athletes s ON s.club_id=r.club_id AND s.swimmer_id=NEW.swimmer_id
 LEFT JOIN athlete_profiles p ON p.club_id=s.club_id AND p.swimmer_id=s.swimmer_id
 WHERE r.club_id=NEW.club_id AND r.team_roster_id=NEW.team_roster_id AND r.roster_kind='seasonal'
 AND NOT EXISTS(SELECT 1 FROM roster_age_assignments a WHERE a.club_id=NEW.club_id AND a.team_roster_id=NEW.team_roster_id AND a.swimmer_id=NEW.swimmer_id);
 END;
CREATE TRIGGER project_age_profile_insert AFTER INSERT ON athlete_profiles BEGIN
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection(NEW.birth_date,(SELECT imported_age FROM club_athletes WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id)))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
END;
CREATE TRIGGER project_age_profile_update AFTER UPDATE OF birth_date ON athlete_profiles WHEN NEW.birth_date IS NOT OLD.birth_date BEGIN
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection(NEW.birth_date,(SELECT imported_age FROM club_athletes WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id)))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
END;
CREATE TRIGGER project_age_swimmer_insert AFTER INSERT ON club_athletes BEGIN
UPDATE club_athletes SET imported_age=CASE WHEN NEW.imported_age>=0 THEN NEW.imported_age WHEN NEW.swimmer_age>=0 AND NEW.swimmer_url NOT LIKE 'manual://%' AND NEW.swimmer_url NOT LIKE 'athlete://%' THEN NEW.swimmer_age END
WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection((SELECT birth_date FROM athlete_profiles WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id),(SELECT imported_age FROM club_athletes WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id)))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
END;
CREATE TRIGGER protect_current_age AFTER UPDATE OF swimmer_age ON club_athletes
 WHEN NEW.swimmer_age IS NOT OLD.swimmer_age AND NEW.age_calculated_on IS OLD.age_calculated_on
 AND NEW.next_age_refresh_on IS OLD.next_age_refresh_on AND NEW.age_revision=OLD.age_revision BEGIN
UPDATE club_athletes SET imported_age=CASE WHEN NEW.swimmer_age>=0 THEN NEW.swimmer_age END
WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection((SELECT birth_date FROM athlete_profiles WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id),(SELECT imported_age FROM club_athletes WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id)))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
END;
CREATE TRIGGER project_imported_age AFTER UPDATE OF imported_age ON club_athletes
 WHEN NEW.imported_age IS NOT OLD.imported_age BEGIN
UPDATE club_athletes SET age_revision=age_revision+1,(swimmer_age,age_calculated_on,next_age_refresh_on,age_source) = (
 WITH projection(value) AS MATERIALIZED (SELECT current_age_projection((SELECT birth_date FROM athlete_profiles WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id),NEW.imported_age))
 SELECT json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]'),json_extract(value,'$[3]') FROM projection)
 WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
END;
