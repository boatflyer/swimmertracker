from swimresults.platform.schema import initialize_control_schema, MIGRATIONS_DIR
from swimresults.platform.migrations import run_migrations
from swimresults.platform.legacy_namespace import provision_club_namespace


def legacy_database(connection, version=26):
    initialize_control_schema(connection)
    run_migrations(connection,MIGRATIONS_DIR,through_version=version)
    for slug in ('fmc','rise'):
        connection.execute("""INSERT INTO clubs(slug,namespace_slug,display_name,team_codes,created_at,updated_at,created_by)
            VALUES (?,?,?,?,'2026-01-01','2026-01-01','test')""",(slug,slug,slug,slug.upper()))
        connection.commit()
        provision_club_namespace(connection,slug,include_results_tables=True,include_hy3_tables=True)
    return connection
