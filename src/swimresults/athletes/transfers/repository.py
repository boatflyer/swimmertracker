from swimresults.platform.shared_schema import SPECS, quote


def transfer_preview(
    connection, source_club_id, destination_club_id, swimmer_id, roster_id
):
    source = connection.execute(
        "SELECT * FROM main.club_athletes WHERE club_id=? AND swimmer_id=?",
        (source_club_id, swimmer_id),
    ).fetchone()
    clubs = connection.execute(
        "SELECT club_id,display_name,slug FROM main.clubs WHERE club_id IN (?,?) AND retired_at IS NULL",
        (source_club_id, destination_club_id),
    ).fetchall()
    roster = connection.execute(
        "SELECT name FROM main.rosters WHERE club_id=? AND team_roster_id=? AND roster_kind='seasonal'",
        (destination_club_id, roster_id),
    ).fetchone()
    if source is None or len(clubs) != 2 or roster is None:
        raise LookupError(
            "Choose an existing swimmer, two active clubs, and a destination season roster."
        )
    result_ids = [
        r[0]
        for r in connection.execute(
            """SELECT s.result_id FROM main.result_sources s JOIN main.result_facts f USING(result_id)
        WHERE s.club_id=? AND f.athlete_id=? AND f.origin='official'
        UNION SELECT g.result_id FROM main.result_grants g JOIN main.result_facts f USING(result_id)
        WHERE g.club_id=? AND f.athlete_id=? AND f.origin='official'""",
            (
                source_club_id,
                source["athlete_id"],
                source_club_id,
                source["athlete_id"],
            ),
        )
    ]
    return {
        "swimmer": dict(source),
        "clubs": {club["club_id"]: club["display_name"] for club in clubs},
        "club_slugs": {club["club_id"]: club["slug"] for club in clubs},
        "roster_name": roster[0],
        "result_ids": result_ids,
    }


def transfer_membership(
    connection,
    preview,
    *,
    source_club_id,
    destination_club_id,
    roster_id,
    effective_date,
    history_policy,
    actor,
    timestamp,
):
    source = preview["swimmer"]
    athlete_id = source["athlete_id"]
    existing = connection.execute(
        "SELECT swimmer_id FROM main.club_athletes WHERE club_id=? AND athlete_id=?",
        (destination_club_id, athlete_id),
    ).fetchone()
    if connection.execute(
        """SELECT 1 FROM main.athlete_transfers WHERE athlete_id=? AND source_club_id=?
        AND destination_club_id=? AND effective_date=?""",
        (athlete_id, source_club_id, destination_club_id, effective_date),
    ).fetchone():
        raise ValueError(
            "This transfer was already recorded. Review its history instead of submitting it again."
        )
    if connection.execute(
        "SELECT 1 FROM main.membership_periods WHERE club_id=? AND athlete_id=? AND ended_on IS NULL AND started_on>?",
        (source_club_id, athlete_id, effective_date),
    ).fetchone():
        raise ValueError("The transfer date precedes the current origin membership.")
    transfer_id = connection.execute(
        """INSERT INTO main.athlete_transfers(athlete_id,source_club_id,destination_club_id,effective_date,history_policy,actor,created_at)
        VALUES (?,?,?,?,?,?,?)""",
        (
            athlete_id,
            source_club_id,
            destination_club_id,
            effective_date,
            history_policy,
            actor,
            timestamp,
        ),
    ).lastrowid
    if existing:
        destination_swimmer_id = existing[0]
    else:
        destination_swimmer_id = connection.execute(
            "SELECT COALESCE(MAX(swimmer_id),0)+1 FROM main.club_athletes WHERE club_id=?",
            (destination_club_id,),
        ).fetchone()[0]
        spec = next(s for s in SPECS if s.base_name == "swimmers")
        values = {
            **source,
            "club_id": destination_club_id,
            "swimmer_id": destination_swimmer_id,
            "last_error": None,
            "roster_page": 0,
            "roster_url": "",
            "swimmer_url": f"athlete://{athlete_id}",
            "last_seen_at": timestamp,
            "last_synced_at": timestamp,
        }
        columns = ("club_id", "athlete_id", *spec.columns)
        connection.execute(
            f"INSERT INTO main.club_athletes ({','.join(map(quote, columns))}) VALUES ({','.join('?' for _ in columns)})",
            tuple(values[c] for c in columns),
        )
        connection.execute(
            """INSERT INTO main.athlete_profiles(club_id,swimmer_id,first_name,last_name,preferred_name,birth_date,updated_at)
            SELECT ?,?,first_name,last_name,preferred_name,birth_date,? FROM main.athlete_profiles WHERE club_id=? AND swimmer_id=?""",
            (
                destination_club_id,
                destination_swimmer_id,
                timestamp,
                source_club_id,
                source["swimmer_id"],
            ),
        )
    connection.execute(
        """UPDATE main.membership_periods SET ended_on=? WHERE club_id=? AND athlete_id=? AND ended_on IS NULL""",
        (effective_date, source_club_id, athlete_id),
    )
    if not connection.execute(
        "SELECT 1 FROM main.membership_periods WHERE club_id=? AND athlete_id=? AND ended_on IS NULL",
        (destination_club_id, athlete_id),
    ).fetchone():
        connection.execute(
            "INSERT INTO main.membership_periods(athlete_id,club_id,started_on,transfer_id) VALUES (?,?,?,?)",
            (athlete_id, destination_club_id, effective_date, transfer_id),
        )
    connection.execute(
        """INSERT OR IGNORE INTO main.roster_members(club_id,team_roster_id,swimmer_id,eligibility_age,added_at,added_by,updated_at,updated_by)
        VALUES (?,?,?,?,?,?,?,?)""",
        (
            destination_club_id,
            roster_id,
            destination_swimmer_id,
            source["swimmer_age"],
            timestamp,
            actor,
            timestamp,
            actor,
        ),
    )
    if history_policy == "existing":
        for result_id in preview["result_ids"]:
            connection.execute(
                "INSERT OR IGNORE INTO main.result_grants(club_id,result_id,transfer_id) VALUES (?,?,?)",
                (destination_club_id, result_id, transfer_id),
            )
            meet_id = connection.execute(
                "SELECT canonical_meet_id FROM main.result_facts WHERE result_id=?",
                (result_id,),
            ).fetchone()[0]
            if not connection.execute(
                "SELECT 1 FROM main.meet_keys WHERE club_id=? AND canonical_meet_id=?",
                (destination_club_id, meet_id),
            ).fetchone():
                local_id = connection.execute(
                    "SELECT COALESCE(MAX(meet_id),0)+1 FROM main.meet_keys WHERE club_id=?",
                    (destination_club_id,),
                ).fetchone()[0]
                connection.execute(
                    "INSERT INTO main.meet_keys VALUES (?,?,?)",
                    (destination_club_id, local_id, meet_id),
                )
    return {
        "transfer_id": transfer_id,
        "athlete_id": athlete_id,
        "swimmer_id": destination_swimmer_id,
        "source_club": preview["club_slugs"][source_club_id],
        "destination_club": preview["club_slugs"][destination_club_id],
        "granted_results": len(preview["result_ids"])
        if history_policy == "existing"
        else 0,
    }


def transfer_choices(connection):
    return {
        "clubs": [
            dict(r)
            for r in connection.execute(
                "SELECT club_id,display_name FROM main.clubs WHERE retired_at IS NULL ORDER BY display_name"
            )
        ],
        "rosters": [
            dict(r)
            for r in connection.execute(
                "SELECT r.club_id,r.team_roster_id,r.name,c.display_name FROM main.rosters r JOIN main.clubs c USING(club_id) WHERE r.roster_kind='seasonal' AND c.retired_at IS NULL ORDER BY c.display_name,r.season_id DESC"
            )
        ],
        "swimmers": [dict(r) for r in connection.execute(
            "SELECT a.club_id,a.swimmer_id,a.name FROM main.club_athletes a JOIN main.clubs c USING(club_id) WHERE c.retired_at IS NULL AND a.last_error IS NULL ORDER BY a.name COLLATE NOCASE"
        )],
        "history": [
            dict(r)
            for r in connection.execute(
                """SELECT t.*, a.name AS swimmer_name, s.display_name AS source_name, d.display_name AS destination_name
                FROM main.athlete_transfers t
                LEFT JOIN main.club_athletes a ON a.club_id=t.source_club_id AND a.athlete_id=t.athlete_id
                JOIN main.clubs s ON s.club_id=t.source_club_id
                JOIN main.clubs d ON d.club_id=t.destination_club_id
                ORDER BY t.transfer_id DESC LIMIT 50"""
            )
        ],
    }
