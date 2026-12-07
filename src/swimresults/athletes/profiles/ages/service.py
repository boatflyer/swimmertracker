from __future__ import annotations

from contextlib import closing
from datetime import datetime
from pathlib import Path
import sqlite3

from swimresults.admin.audit.service import record_audit_event
from swimresults.athletes.profiles.ages import repository
from swimresults.platform.database import connect_results_db
from swimresults.shared.ages import CurrentAge, age_day


def refresh_club_ages(
    connection: sqlite3.Connection, club_id: int, *, instant: datetime | None = None
) -> int:
    on_date = age_day(instant)
    connection.execute("BEGIN IMMEDIATE")
    try:
        completed = repository.completed_age_day(connection, club_id)
        if completed is not None and completed >= on_date.isoformat():
            connection.commit()
            return 0
        rows = repository.due_age_rows(connection, club_id, on_date)
        for row in rows:
            value = CurrentAge.calculate(
                row["birth_date"], row["imported_age"], on_date
            )
            repository.save_current_age(connection, club_id, row["swimmer_id"], value)
        repository.complete_age_day(connection, club_id, on_date)
        connection.commit()
        return len(rows)
    except BaseException:
        connection.rollback()
        raise


def refresh_due_ages(db_path: Path, *, instant: datetime | None = None) -> int:
    total = 0
    with closing(connect_results_db(Path(db_path))) as connection:
        for club_id, slug in repository.active_clubs(connection):
            count = refresh_club_ages(connection, club_id, instant=instant)
            if count:
                record_audit_event(
                    "ages.refreshed", "Current swimmer ages refreshed.", category="roster",
                    actor_type="system", club_slug=slug, db_path=Path(db_path),
                    metadata={"updated_count": count},
                )
            total += count
    return total


def recalculate_season_assignments(
    connection: sqlite3.Connection,
    swimmer_id: int,
    *,
    actor: str,
    reason: str,
    roster_id: int | None = None,
    legacy_age: int | None = None,
) -> None:
    from datetime import UTC
    from swimresults.platform.transactions import transaction
    from swimresults.shared.ages import SeasonAgeAssignment
    from swimresults.shared.season import CourseSeason

    if not actor.strip() or not reason.strip():
        raise ValueError("A seasonal age correction requires an actor and reason.")
    with transaction(connection):
        rows = repository.season_assignment_evidence(connection, swimmer_id, roster_id=roster_id)
        if not rows and roster_id is not None:
            raise ValueError("Saved seasonal assignment not found.")
        timestamp = datetime.now(UTC).isoformat()
        for row in rows:
            value = SeasonAgeAssignment.resolve(
                CourseSeason(row["season_id"], row["course_type"]),
                row["birth_date"],
                row["eligibility_age"] if legacy_age is None else legacy_age,
            ).to_json()
            if value != row["assignment_json"]:
                repository.replace_season_assignment(
                    connection, row["team_roster_id"], swimmer_id, value,
                    actor=actor, reason=reason, timestamp=timestamp,
                )
