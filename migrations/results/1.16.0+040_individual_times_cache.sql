CREATE TABLE standards_state (
    singleton INTEGER PRIMARY KEY CHECK(singleton=1),
    database_uuid TEXT NOT NULL,
    epoch INTEGER NOT NULL DEFAULT 0 CHECK(epoch>=0)
);
INSERT INTO standards_state(singleton,database_uuid) VALUES (1,lower(hex(randomblob(16))));

CREATE TRIGGER standards_epoch_time_standards_insert
AFTER INSERT ON time_standards BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_time_standards_update
AFTER UPDATE ON time_standards BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_time_standards_delete
AFTER DELETE ON time_standards BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_sets_insert
AFTER INSERT ON club_standard_sets BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_sets_update
AFTER UPDATE ON club_standard_sets BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_sets_delete
AFTER DELETE ON club_standard_sets BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_tables_insert
AFTER INSERT ON club_standard_tables BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_tables_update
AFTER UPDATE ON club_standard_tables BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE TRIGGER standards_epoch_club_standard_tables_delete
AFTER DELETE ON club_standard_tables BEGIN
    UPDATE standards_state SET epoch=epoch+1 WHERE singleton=1;
END;

CREATE INDEX source_swimmer_lookup
    ON result_sources(club_id,swimmer_id,result_id,meet_id);
