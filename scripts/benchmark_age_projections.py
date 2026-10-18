"""Rehearse age migration or measure authorized handlers on a private snapshot."""

from __future__ import annotations

import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import sqlite3
import statistics
import tempfile
import time
from types import SimpleNamespace

from benchmark_individual_times import application, fingerprint


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, default=lambda v: v.hex()).encode()
    ).hexdigest()


def table_fingerprint(connection, table, columns="*"):
    rows = sorted(
        json.dumps(list(row), default=lambda v: v.hex())
        for row in connection.execute(f'SELECT {columns} FROM "{table}"')
    )
    return {"rows": len(rows), "sha256": digest(rows)}


def preflight(connection):
    from swimresults.platform.database import configure_sqlite_runtime
    from swimresults.platform.schema import migrate_database
    from swimresults.shared.ages import SeasonAgeAssignment
    from swimresults.shared.season import CourseSeason

    configure_sqlite_runtime(connection)
    tables = [
        r[0]
        for r in connection.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'"
        )
    ]
    before = {
        table: table_fingerprint(connection, table)
        for table in tables
        if table not in {"schema_version", "club_athletes"}
    }
    columns = ",".join(
        '"' + row[1] + '"'
        for row in connection.execute("PRAGMA table_info(club_athletes)")
        if row[1] != "swimmer_age"
    )
    athletes = table_fingerprint(connection, "club_athletes", columns)
    migrate_database(connection)
    assert before == {table: table_fingerprint(connection, table) for table in before}
    assert athletes == table_fingerprint(connection, "club_athletes", columns)
    assert not connection.execute("PRAGMA foreign_key_check").fetchall()
    checked = 0
    for row in connection.execute("""SELECT a.assignment_json,r.season_id,r.course_type,p.birth_date,m.eligibility_age
        FROM roster_age_assignments a JOIN rosters r USING(club_id,team_roster_id)
        JOIN roster_members m USING(club_id,team_roster_id,swimmer_id)
        LEFT JOIN athlete_profiles p USING(club_id,swimmer_id)"""):
        assert SeasonAgeAssignment.from_json(row[0]) == SeasonAgeAssignment.resolve(
            CourseSeason(row[1], row[2]), row[3], row[4]
        )
        checked += 1
    count = connection.execute(
        "SELECT COUNT(*) FROM roster_members JOIN rosters USING(club_id,team_roster_id) WHERE roster_kind='seasonal'"
    ).fetchone()[0]
    assert checked == count
    return {
        "untouched_tables": before,
        "athlete_identity_fields": athletes,
        "checked_assignments": checked,
        "new_assignment_rows": connection.execute(
            "SELECT COUNT(*) FROM roster_age_assignments"
        ).fetchone()[0],
        "new_daily_markers": connection.execute(
            "SELECT COUNT(*) FROM club_age_refresh_state"
        ).fetchone()[0],
        "foreign_key_errors": 0,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--database", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--preflight", action="store_true")
    parser.add_argument("--daily-batch", action="store_true")
    parser.add_argument("--club", default="fmc")
    parser.add_argument("--account-id", type=int, default=6)
    parser.add_argument("--athlete", type=int, default=1)
    parser.add_argument("--roster", default="30:short")
    parser.add_argument("--runs", type=int, default=20)
    args = parser.parse_args()
    report = {"runs": args.runs, "source_sha256": fingerprint()}
    with tempfile.TemporaryDirectory(prefix="swimresults-age-rehearsal-") as temporary:
        snapshot = Path(temporary) / "snapshot.sqlite"
        with closing(
            sqlite3.connect(args.database.resolve().as_uri() + "?mode=ro", uri=True)
        ) as original:
            with closing(sqlite3.connect(snapshot)) as connection:
                original.backup(connection)
                if args.preflight:
                    report["migration"] = preflight(connection)
        snapshot.chmod(0o600)
        if args.daily_batch:
            from datetime import UTC, date, datetime
            from swimresults.athletes.profiles.ages.service import refresh_due_ages
            from swimresults.platform.database import connect_results_db
            from swimresults.shared.ages import CurrentAge

            with closing(connect_results_db(snapshot)) as connection:
                rows = connection.execute("""SELECT s.club_id,s.swimmer_id,p.birth_date,s.imported_age
                    FROM club_athletes s LEFT JOIN athlete_profiles p USING(club_id,swimmer_id)""").fetchall()
                prepared = []
                for row in rows:
                    value = CurrentAge.calculate(
                        row["birth_date"], row["imported_age"], date(2026, 10, 16)
                    )
                    prepared.append(
                        (
                            value.age,
                            str(value.calculated_on) if value.calculated_on else None,
                            str(value.next_refresh_on)
                            if value.next_refresh_on
                            else None,
                            value.source,
                            row["club_id"],
                            row["swimmer_id"],
                        )
                    )
            samples, counts = [], []
            for _ in range(args.runs):
                with closing(connect_results_db(snapshot)) as connection:
                    connection.executemany(
                        """UPDATE club_athletes SET age_revision=age_revision+1,
                        swimmer_age=?,age_calculated_on=?,next_age_refresh_on=?,age_source=?
                        WHERE club_id=? AND swimmer_id=?""",
                        prepared,
                    )
                    connection.execute(
                        "UPDATE club_age_refresh_state SET completed_on='2026-10-16'"
                    )
                    connection.commit()
                started = time.perf_counter()
                counts.append(
                    refresh_due_ages(
                        snapshot, instant=datetime(2026, 10, 17, 5, tzinfo=UTC)
                    )
                )
                samples.append((time.perf_counter() - started) * 1000)
            assert len(set(counts)) == 1
            report["daily_batch"] = {
                "club_athletes": len(rows),
                "due_rows": counts[0],
                "median_ms": statistics.median(samples),
                "min_ms": min(samples),
                "max_ms": max(samples),
            }
        elif not args.preflight:
            _, client = application(
                SimpleNamespace(
                    database=str(snapshot), club=args.club, account_id=args.account_id
                )
            )
            urls = {
                "roster": f"/club/{args.club}/api/v1/athletes?roster_key={args.roster}",
                "detail": f"/club/{args.club}/api/v1/athletes/{args.athlete}?roster_key={args.roster}",
                "group": f"/club/{args.club}/api/v1/reports/group-times?season_id=29&gender=M&age_group=15-16&course=Y",
            }
            report["handlers"] = {}
            for name, url in urls.items():
                samples = []
                expected = client.get(url).json["data"]
                for _ in range(args.runs):
                    started = time.perf_counter()
                    response = client.get(url)
                    samples.append((time.perf_counter() - started) * 1000)
                    assert (
                        response.status_code == 200
                        and response.json["data"] == expected
                    )
                if name == "roster":
                    facts = sorted(
                        (
                            row["swimmer_id"],
                            row["result_count"],
                            row["event_count"],
                            row["meet_count"],
                        )
                        for row in expected["swimmers"]
                    )
                elif name == "detail":
                    fields = (
                        "meet_id",
                        "season_id",
                        "event_id",
                        "event_name",
                        "event_course",
                        "event_distance",
                        "event_stroke",
                        "round_name",
                        "time_text",
                        "time_seconds",
                        "flags",
                        "swimmer_age",
                        "meet_name",
                        "meet_date",
                    )
                    facts = sorted(
                        (
                            tuple(row.get(key) for key in fields)
                            for row in expected["results"]
                        ),
                        key=str,
                    )
                else:
                    facts = [
                        (row["swimmer_id"], row["previous_best"], row["meets"])
                        for row in expected["athletes"]
                    ]
                report["handlers"][name] = {
                    "median_ms": statistics.median(samples),
                    "min_ms": min(samples),
                    "max_ms": max(samples),
                    "authorized_rows": len(facts),
                    "facts_sha256": digest(facts),
                    "complete_payload_sha256": digest(expected),
                }
    assert report["source_sha256"] == fingerprint(), "Source changed during measurement"
    args.output.write_text(json.dumps(report, indent=2) + "\n")


if __name__ == "__main__":
    main()
