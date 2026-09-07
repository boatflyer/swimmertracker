-- Tenant event-eligibility tables are materialized and backfilled by infra.schema.
DROP VIEW IF EXISTS temp.imported_meet_event_eligibility;
DROP TABLE IF EXISTS main.imported_meet_event_eligibility;
SELECT 1;
