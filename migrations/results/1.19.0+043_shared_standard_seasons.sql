ALTER TABLE time_standards ADD COLUMN applies_from_season INTEGER
    CHECK(applies_from_season IS NULL OR (typeof(applies_from_season)='integer' AND applies_from_season BETWEEN -96 AND 203));
ALTER TABLE time_standards ADD COLUMN applies_through_season INTEGER
    CHECK(applies_through_season IS NULL OR (typeof(applies_through_season)='integer' AND applies_through_season BETWEEN -96 AND 203));
CREATE TEMP TABLE standard_season_seed (source TEXT PRIMARY KEY, first_season INTEGER, last_season INTEGER);
INSERT INTO standard_season_seed VALUES
    ('national_2012_2016_traditional',16,19),
    ('national_2016_2020',20,23),
    ('national_2020_2024',24,27),
    ('illinois_2024_2025_age_group',28,28),
    ('illinois_2024_2025_regional',28,28),
    ('illinois_2024_2025_winter',28,28),
    ('illinois_2024_2025_summer',28,28),
    ('illinois_2025_2026_age_group',29,29),
    ('illinois_2025_2026_regional',29,29),
    ('illinois_2025_2026_winter',29,29),
    ('illinois_2025_2026_summer',29,29),
    ('illinois_2023_2024_youth',27,27),
    ('usa_motivational_standards_2024_2028',28,31),
    ('illinois_regional_standards_2026_2027',30,30),
    ('illinois_age_group_champs_standards_2026_2027',30,30),
    ('illinois_winter_senior_standards_2026_2027',30,30),
    ('illinois_summer_senior_standards_2026_2027',30,30);
UPDATE time_standards SET
    applies_from_season=(SELECT first_season FROM standard_season_seed WHERE source=time_standards.source),
    applies_through_season=(SELECT last_season FROM standard_season_seed WHERE source=time_standards.source);
DROP TABLE standard_season_seed;
CREATE TRIGGER reference_standard_range_insert BEFORE INSERT ON time_standards BEGIN
    SELECT CASE WHEN NEW.applies_from_season>NEW.applies_through_season
        THEN RAISE(ABORT,'Invalid standards season range.') END;
END;
CREATE TRIGGER reference_standard_range_update BEFORE UPDATE ON time_standards BEGIN
    SELECT CASE WHEN NEW.applies_from_season>NEW.applies_through_season
        THEN RAISE(ABORT,'Invalid standards season range.') END;
END;
