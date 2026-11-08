import json
import re
from datetime import UTC, datetime

from swimresults.platform.table_specs import (
    STANDARDS_STATE,
    _AGE_TABLES,
    _RESULTS_TABLES,
    _ROSTER_TABLES,
    _HY3_TABLES,
)
from swimresults.platform.transactions import transaction

GLOBAL_SPECS = (STANDARDS_STATE,)
SPECS = (*_RESULTS_TABLES, *_ROSTER_TABLES, *_HY3_TABLES, *_AGE_TABLES)
STORAGE = {
    "branding_settings": "club_branding",
    "coach_invitations": "club_invitations",
    "standard_sets": "club_standard_sets",
    "standard_tables": "club_standard_tables",
    "standard_revisions": "club_standard_revisions",
    "swimmers": "club_athletes",
    "swimmer_meets": "meet_participants",
    "results": "result_sources",
    "swimmer_identity_profiles": "athlete_profiles",
    "swimmer_identity_aliases": "identity_decisions",
    "import_runs": "imports",
    "import_result_evidence": "source_evidence",
    "planned_meets": "club_meets",
    "planned_meet_entries": "meet_entries",
    "planned_meet_result_links": "meet_source_links",
    "imported_meet_event_eligibility": "event_eligibility",
    "share_links": "family_links",
    "season_age_assignments": "roster_age_assignments",
    "age_refresh_state": "club_age_refresh_state",
    "team_rosters": "rosters",
    "team_roster_members": "roster_members",
    "source_summaries": "import_source_summaries",
    "import_identities": "club_import_identities",
    "identity_evidence": "import_identity_evidence",
}
FACT_COLUMNS = tuple(
    c
    for s in SPECS
    if s.base_name == "results"
    for c in s.columns
    if c not in {"swimmer_id", "meet_id", "source_url", "result_url"}
)


def quote(value):
    return '"' + value.replace('"', '""') + '"'


def _table_sql(spec):
    sql = spec.create_sql.format(table=quote(STORAGE[spec.base_name]))
    # Cutover creates ledger 29 storage; subsequent migrations add these fields.
    sql = sql.replace("theme_key TEXT NOT NULL DEFAULT 'warm'", "accent_color TEXT")
    sql = sql.replace("            replaces_standard_set_id TEXT,\n", "")
    if spec.base_name == "standard_sets":
        sql = "\n".join(line for line in sql.split("\n") if "applies_from_season" not in line and "applies_through_season" not in line)
    sql = sql.replace("                public_id TEXT NOT NULL DEFAULT '',\n", "")
    if spec.base_name == "swimmers":
        sql = "\n".join(line for line in sql.split("\n") if not any(
            column in line for column in ("age_source", "age_calculated_on", "next_age_refresh_on", "imported_age", "age_revision")))
    sql = (
        sql.replace(
            "(\n", "(\n club_id INTEGER NOT NULL REFERENCES clubs(club_id),\n", 1
        )
        if "(\n" in sql
        else sql.replace(
            "(", "(club_id INTEGER NOT NULL REFERENCES clubs(club_id), ", 1
        )
    )
    sql = re.sub(r"INTEGER PRIMARY KEY(?: AUTOINCREMENT)?", "INTEGER NOT NULL", sql)
    sql = re.sub(r"TEXT PRIMARY KEY", "TEXT NOT NULL", sql)
    sql = re.sub(r"PRIMARY KEY\s*\([^)]*\),?", "", sql)
    sql = sql.replace("UNIQUE (", "UNIQUE (club_id, ")
    # Token hashes remain globally unique bearer secrets.
    index = sql.rfind(")")
    body = sql[:index].rstrip().rstrip(",")
    extra = (
        ", athlete_id INTEGER REFERENCES athletes(athlete_id)"
        if spec.base_name == "swimmers"
        else ""
    )
    references = {
        "standard_tables": [
            ("standard_set_id", "club_standard_sets", "standard_set_id", "CASCADE")
        ],
        "swimmer_identity_profiles": [
            ("swimmer_id", "club_athletes", "swimmer_id", "RESTRICT")
        ],
        "planned_meet_entries": [
            ("planned_meet_id", "club_meets", "planned_meet_id", "CASCADE"),
            ("swimmer_id", "club_athletes", "swimmer_id", "RESTRICT"),
        ],
        "planned_meet_result_links": [
            ("planned_meet_id", "club_meets", "planned_meet_id", "CASCADE")
        ],
        "season_age_assignments": [
            ("team_roster_id", "rosters", "team_roster_id", "CASCADE"),
            ("swimmer_id", "club_athletes", "swimmer_id", "RESTRICT"),
        ],
        "team_roster_members": [
            ("team_roster_id", "rosters", "team_roster_id", "CASCADE"),
            ("swimmer_id", "club_athletes", "swimmer_id", "RESTRICT"),
        ],
    }
    extra += "".join(
        f", FOREIGN KEY(club_id,{col}) REFERENCES {table}(club_id,{parent}) ON DELETE {action}"
        for col, table, parent, action in references.get(spec.base_name, ())
    )
    return (
        body
        + extra
        + ", PRIMARY KEY (club_id, "
        + ", ".join(map(quote, spec.pk_columns))
        + "))"
    )


def create_shared_schema(connection):
    statements = [
        """CREATE TABLE athletes (athlete_id INTEGER PRIMARY KEY, identity_key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, gender TEXT NOT NULL, birth_date TEXT)""",
        """CREATE TABLE athlete_identifiers (athlete_id INTEGER NOT NULL REFERENCES athletes,
            kind TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY(athlete_id,kind,value))""",
        "CREATE INDEX athlete_identifier_lookup ON athlete_identifiers(kind,value)",
        """CREATE TABLE canonical_meets (canonical_meet_id INTEGER PRIMARY KEY, identity_key TEXT NOT NULL UNIQUE,
            name TEXT NOT NULL, start_date TEXT, end_date TEXT, venue TEXT, course TEXT)""",
        """CREATE TABLE meet_keys (club_id INTEGER NOT NULL REFERENCES clubs, meet_id INTEGER NOT NULL,
            canonical_meet_id INTEGER NOT NULL REFERENCES canonical_meets, PRIMARY KEY(club_id,meet_id))""",
        """CREATE TABLE migration_inventory (table_name TEXT PRIMARY KEY, original_rows INTEGER NOT NULL,
            original_columns TEXT NOT NULL, destination TEXT NOT NULL)""",
        """CREATE TABLE legacy_archive (table_name TEXT NOT NULL, row_number INTEGER NOT NULL, row_json TEXT NOT NULL,
            PRIMARY KEY(table_name,row_number))""",
        """CREATE TABLE identity_conflicts (conflict_id INTEGER PRIMARY KEY, club_id INTEGER REFERENCES clubs,
            swimmer_id INTEGER, identifier TEXT NOT NULL, reason TEXT NOT NULL)""",
        """CREATE TABLE athlete_transfers (transfer_id INTEGER PRIMARY KEY, athlete_id INTEGER NOT NULL REFERENCES athletes,
            source_club_id INTEGER NOT NULL REFERENCES clubs, destination_club_id INTEGER NOT NULL REFERENCES clubs,
            effective_date TEXT NOT NULL, history_policy TEXT NOT NULL CHECK(history_policy IN ('none','existing')),
            actor TEXT NOT NULL, created_at TEXT NOT NULL, CHECK(source_club_id != destination_club_id))""",
        """CREATE TABLE membership_periods (membership_id INTEGER PRIMARY KEY, athlete_id INTEGER NOT NULL REFERENCES athletes,
            club_id INTEGER NOT NULL REFERENCES clubs, started_on TEXT NOT NULL, ended_on TEXT,
            transfer_id INTEGER REFERENCES athlete_transfers, CHECK(ended_on IS NULL OR ended_on >= started_on))""",
    ]
    for statement in statements:
        connection.execute(statement)
    for spec in SPECS:
        if spec.base_name not in {"results", "standard_revisions"}:
            connection.execute(_table_sql(spec))
    result_spec = next(s for s in SPECS if s.base_name == "results")
    definitions = []
    for col in FACT_COLUMNS:
        match = re.search(r"^\s*" + col + r"\s+([^,\n]+)", result_spec.create_sql, re.M)
        definitions.append(quote(col) + " " + match[1])
    connection.execute(
        """CREATE TABLE result_facts (result_id INTEGER PRIMARY KEY,
        athlete_id INTEGER NOT NULL REFERENCES athletes, canonical_meet_id INTEGER NOT NULL REFERENCES canonical_meets,
        fact_key TEXT NOT NULL UNIQUE, """
        + ", ".join(definitions)
        + ")"
    )
    connection.execute("""CREATE TABLE result_sources (club_id INTEGER NOT NULL REFERENCES clubs,
        swimmer_id INTEGER NOT NULL, meet_id INTEGER NOT NULL, result_id INTEGER NOT NULL REFERENCES result_facts,
        source_url TEXT NOT NULL, result_url TEXT, source_key TEXT NOT NULL,
        PRIMARY KEY(club_id,source_key), FOREIGN KEY(club_id,swimmer_id) REFERENCES club_athletes(club_id,swimmer_id),
        FOREIGN KEY(club_id,meet_id) REFERENCES meet_keys(club_id,meet_id))""")
    connection.execute("""CREATE TABLE result_grants (club_id INTEGER NOT NULL REFERENCES clubs,
        result_id INTEGER NOT NULL REFERENCES result_facts, transfer_id INTEGER NOT NULL REFERENCES athlete_transfers,
        PRIMARY KEY(club_id,result_id))""")
    for statement in (
        "CREATE INDEX source_result_lookup ON result_sources(result_id,club_id)",
        "CREATE INDEX source_meet_lookup ON result_sources(club_id,meet_id,source_url)",
        "CREATE INDEX fact_athlete_lookup ON result_facts(athlete_id,canonical_meet_id)",
        "CREATE UNIQUE INDEX club_athlete_usa ON club_athletes(club_id,usaswimming_id) WHERE usaswimming_id IS NOT NULL",
        "CREATE UNIQUE INDEX import_identity_usa ON club_import_identities(club_id,usaswimming_id) WHERE usaswimming_id IS NOT NULL",
        "CREATE INDEX club_athlete_canonical ON club_athletes(athlete_id,club_id)",
        "CREATE UNIQUE INDEX roster_season ON rosters(club_id,season_id,course_type) WHERE roster_kind='seasonal'",
        "CREATE UNIQUE INDEX roster_archive ON rosters(club_id,roster_kind) WHERE roster_kind='archive'",
        "CREATE INDEX roster_athlete_lookup ON roster_members(club_id,swimmer_id,team_roster_id)",
        "CREATE INDEX entries_meet_lookup ON meet_entries(club_id,planned_meet_id,swimmer_id)",
    ):
        connection.execute(statement)
    connection.execute("""CREATE TRIGGER attach_canonical_athlete AFTER INSERT ON club_athletes WHEN NEW.athlete_id IS NULL BEGIN
        INSERT OR IGNORE INTO athletes(identity_key,name,gender)
        VALUES ('club:' || NEW.club_id || ':' || NEW.swimmer_id, NEW.name, NEW.gender);
        UPDATE club_athletes SET athlete_id=(SELECT athlete_id FROM athletes
            WHERE identity_key='club:' || NEW.club_id || ':' || NEW.swimmer_id)
        WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
        INSERT OR IGNORE INTO athlete_identifiers(athlete_id,kind,value)
        SELECT athlete_id, 'usa_swimming', NEW.usaswimming_id FROM club_athletes
        WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id AND length(NEW.usaswimming_id)=14 AND instr(NEW.usaswimming_id,'*')=0;
        INSERT INTO membership_periods(athlete_id,club_id,started_on)
        SELECT athlete_id, club_id, substr(NEW.last_seen_at,1,10) FROM club_athletes
        WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id;
    END""")
    connection.execute("""CREATE TRIGGER record_athlete_identifier AFTER UPDATE OF usaswimming_id ON club_athletes
        WHEN NEW.usaswimming_id IS NOT OLD.usaswimming_id BEGIN
        INSERT OR IGNORE INTO athlete_identifiers(athlete_id,kind,value)
        SELECT NEW.athlete_id,'usa_swimming',NEW.usaswimming_id
        WHERE length(NEW.usaswimming_id)=14 AND instr(NEW.usaswimming_id,'*')=0;
    END""")
    connection.execute("""CREATE TRIGGER canonical_birth_date AFTER INSERT ON athlete_profiles BEGIN
        UPDATE athletes SET birth_date=COALESCE(birth_date,NEW.birth_date)
        WHERE athlete_id=(SELECT athlete_id FROM club_athletes WHERE club_id=NEW.club_id AND swimmer_id=NEW.swimmer_id);
    END""")


def cutover(connection, standards_path):
    from swimresults.platform.club_namespace import install_club_namespace

    with transaction(connection):
        create_shared_schema(connection)
        from swimresults.results.standards.repository import (
            create_schema,
            copy_reference,
        )

        create_schema(connection, include_applicability=False)
        copy_reference(connection, standards_path)
        connection.execute("ALTER TABLE clubs ADD COLUMN retired_at TEXT")
        clubs = list(
            connection.execute(
                "SELECT club_id, namespace_slug FROM clubs ORDER BY club_id"
            )
        )
        known = set()
        for club_id, namespace in clubs:
            for spec in SPECS:
                legacy_name = {
                    "import_identities": "hy3_members",
                    "identity_evidence": "hy3_swimmer_records",
                    "source_summaries": "hy3_imports",
                }.get(spec.base_name, spec.base_name)
                table = f"club_{namespace}__{legacy_name}"
                if not connection.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",
                    (table,),
                ).fetchone():
                    continue
                columns = [
                    r[1]
                    for r in connection.execute(f"PRAGMA table_info({quote(table)})")
                ]
                count = connection.execute(
                    f"SELECT count(*) FROM {quote(table)}"
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO migration_inventory VALUES (?,?,?,?)",
                    (table, count, json.dumps(columns), STORAGE[spec.base_name]),
                )
                if set(columns) - set(spec.columns):
                    _archive(connection, table)
                known.add(table)
            _copy_meet_keys(connection, club_id, namespace)
            # Install scoped views over the new empty storage; import through the exact runtime constraints.
            install_club_namespace(
                connection,
                namespace,
                include_results_tables=True,
                include_hy3_tables=True,
            )
            for spec in SPECS:
                legacy_name = {
                    "import_identities": "hy3_members",
                    "identity_evidence": "hy3_swimmer_records",
                    "source_summaries": "hy3_imports",
                }.get(spec.base_name, spec.base_name)
                table = f"club_{namespace}__{legacy_name}"
                if table not in known:
                    continue
                available = {
                    row[1]
                    for row in connection.execute(
                        f"PRAGMA temp.table_info({quote(spec.base_name)})"
                    )
                }
                copy_columns = tuple(
                    column for column in spec.columns if column in available
                )
                columns = ",".join(map(quote, copy_columns))
                legacy_columns = ",".join(
                    quote(
                        {
                            "club_swimmer_id": "fmc_swimmer_id",
                            "athlete_name": "fmc_name",
                            "source_member_number": "hy3_member_number",
                        }.get(c, c)
                    )
                    for c in copy_columns
                )
                if spec.base_name == "swimmers":
                    _copy_athletes(connection, club_id, namespace, spec, table)
                else:
                    connection.execute(
                        f"INSERT INTO temp.{quote(spec.base_name)} ({columns}) SELECT {legacy_columns} FROM main.{quote(table)}"
                    )
                count = connection.execute(
                    f"SELECT count(*) FROM temp.{quote(spec.base_name)}"
                ).fetchone()[0]
                expected = connection.execute(
                    "SELECT original_rows FROM migration_inventory WHERE table_name=?",
                    (table,),
                ).fetchone()[0]
                if count != expected:
                    raise RuntimeError(
                        f"Cutover row reconciliation failed for {spec.base_name}."
                    )
        extras = [
            r[0]
            for r in connection.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name GLOB 'club_*__*'"
            )
            if r[0] not in known
        ]
        for table in extras:
            _archive(connection, table)
            columns = [
                r[1] for r in connection.execute(f"PRAGMA table_info({quote(table)})")
            ]
            count = connection.execute(
                f"SELECT count(*) FROM {quote(table)}"
            ).fetchone()[0]
            connection.execute(
                "INSERT INTO migration_inventory VALUES (?,?,?,?)",
                (table, count, json.dumps(columns), "legacy_archive"),
            )
        for table in (*known, *extras):
            connection.execute(f"DROP TABLE {quote(table)}")
        from swimresults.platform.club_namespace import clear_club_namespace

        clear_club_namespace(connection)
        connection.execute(
            "INSERT INTO schema_version VALUES (29,?)", (datetime.now(UTC).isoformat(),)
        )
        if connection.execute("PRAGMA foreign_key_check").fetchone():
            raise RuntimeError("Cutover foreign-key reconciliation failed.")


def _archive(connection, table):
    cursor = connection.execute(f"SELECT * FROM {quote(table)}")
    names = [d[0] for d in cursor.description]
    connection.executemany(
        "INSERT INTO legacy_archive VALUES (?,?,?)",
        [
            (table, i, json.dumps(dict(zip(names, row))))
            for i, row in enumerate(cursor, 1)
        ],
    )


def _copy_athletes(connection, club_id, namespace, spec, table):
    profile_table = quote(f"club_{namespace}__swimmer_identity_profiles")
    cursor = connection.execute(f"SELECT * FROM {quote(table)}")
    names = [d[0] for d in cursor.description]
    for values in cursor.fetchall():
        row = dict(zip(names, values))
        profile = connection.execute(
            f"SELECT birth_date FROM {profile_table} WHERE swimmer_id=?",
            (row["swimmer_id"],),
        ).fetchone()
        dob = profile[0] if profile else None
        identifier = str(row.get("usaswimming_id") or "")
        candidates = (
            connection.execute(
                """SELECT a.athlete_id,a.name,a.gender,a.birth_date FROM athletes a
            JOIN athlete_identifiers i USING(athlete_id) WHERE i.kind='usa_swimming' AND i.value=?""",
                (identifier,),
            ).fetchall()
            if len(identifier) == 14 and "*" not in identifier
            else []
        )
        match = (
            candidates[0]
            if len(candidates) == 1
            and candidates[0][1].strip().casefold() == row["name"].strip().casefold()
            and candidates[0][2] == row["gender"]
            and (not dob or not candidates[0][3] or dob == candidates[0][3])
            else None
        )
        if match:
            athlete_id = match[0]
            if dob:
                connection.execute(
                    "UPDATE athletes SET birth_date=COALESCE(birth_date,?) WHERE athlete_id=?",
                    (dob, athlete_id),
                )
        else:
            athlete_id = connection.execute(
                "INSERT INTO athletes(identity_key,name,gender,birth_date) VALUES (?,?,?,?)",
                (
                    f"club:{club_id}:{row['swimmer_id']}",
                    row["name"],
                    row["gender"],
                    dob,
                ),
            ).lastrowid
            if candidates:
                connection.execute(
                    "INSERT INTO identity_conflicts(club_id,swimmer_id,identifier,reason) VALUES (?,?,?,?)",
                    (
                        club_id,
                        row["swimmer_id"],
                        identifier,
                        "Conflicting identity profiles retained separately.",
                    ),
                )
        if len(identifier) == 14 and "*" not in identifier:
            connection.execute(
                "INSERT OR IGNORE INTO athlete_identifiers VALUES (?,'usa_swimming',?)",
                (athlete_id, identifier),
            )
        source_columns = tuple(c for c in spec.columns if c in row.keys())
        columns = ("club_id", "athlete_id", *source_columns)
        connection.execute(
            f"INSERT INTO club_athletes ({','.join(map(quote, columns))}) VALUES ({','.join('?' for _ in columns)})",
            (club_id, athlete_id, *(row[c] for c in source_columns)),
        )
        connection.execute(
            "INSERT INTO membership_periods(athlete_id,club_id,started_on) VALUES (?,?,?)",
            (athlete_id, club_id, str(row["last_seen_at"])[:10]),
        )


def _copy_meet_keys(connection, club_id, namespace):
    participants = quote(f"club_{namespace}__swimmer_meets")
    runs = quote(f"club_{namespace}__import_runs")
    for meet_id, name, start, source in connection.execute(
        f"SELECT DISTINCT meet_id,meet_name,meet_date,source_url FROM {participants}"
    ):
        from pathlib import Path

        hashes = [
            r[0]
            for r in connection.execute(
                f"SELECT DISTINCT source_hash FROM {runs} WHERE source_file=? AND length(source_hash)=64",
                (Path(source).name,),
            )
        ]
        key = (
            json.dumps(["source", hashes[0], meet_id], separators=(",", ":"))
            if len(hashes) == 1
            else f"club:{club_id}:meet:{meet_id}"
        )
        connection.execute(
            "INSERT OR IGNORE INTO canonical_meets(identity_key,name,start_date) VALUES (?,?,?)",
            (key, name, start),
        )
        canonical_id = connection.execute(
            "SELECT canonical_meet_id FROM canonical_meets WHERE identity_key=?", (key,)
        ).fetchone()[0]
        connection.execute(
            "INSERT OR IGNORE INTO meet_keys VALUES (?,?,?)",
            (club_id, meet_id, canonical_id),
        )
