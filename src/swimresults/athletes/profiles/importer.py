from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass

from swimresults.athletes.rosters.file import RosterMember
from swimresults.athletes.profiles.ages.repository import save_imported_age
from swimresults.imports.repository import upsert_identity_profile
from swimresults.imports.service import normalized_name
from swimresults.athletes.rosters.repository import (
    fetch_season_roster,
    fetch_swimmer_archive_status,
    upsert_roster_member,
)
from swimresults.athletes.rosters.service import current_course_type, current_season_id


@dataclass(frozen=True)
class RosterProfileImportSummary:
    parsed_rows: int
    swimmer_rows: int
    created_profiles: int
    existing_profiles: int
    updated_existing_profiles: int
    skipped_non_swimmers: int

    def to_dict(self) -> dict[str, int]:
        return asdict(self)


def import_roster_profiles(
    connection: sqlite3.Connection,
    members: list[RosterMember],
    *,
    imported_at: str,
    source_label: str,
) -> RosterProfileImportSummary:
    created = 0
    existing = 0
    updated = 0
    skipped_non_swimmers = 0
    swimmer_rows = 0
    seen_ids: set[str] = set()
    current_roster = fetch_season_roster(
        connection, current_season_id(), current_course_type()
    )

    for member in members:
        if not member.is_swimmer:
            skipped_non_swimmers += 1
            continue
        if not member.birthday or not member.id_card_number:
            raise ValueError(
                f"Roster row {member.source_row} requires a date of birth and USA Swimming ID."
            )
        swimmer_rows += 1
        usaswimming_id = "".join(member.id_card_number.split()).upper()
        if usaswimming_id in seen_ids:
            raise ValueError(
                f"USA Swimming ID {usaswimming_id} appears more than once in the roster."
            )
        seen_ids.add(usaswimming_id)
        existing_by_id = (
            connection.execute(
                """
            SELECT s.swimmer_id, s.name, s.gender, p.first_name, p.last_name, p.birth_date
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.usaswimming_id = ?
            """,
                (usaswimming_id,),
            ).fetchone()
            if usaswimming_id
            else None
        )
        if existing_by_id is not None:
            existing_id = int(existing_by_id["swimmer_id"])
            if fetch_swimmer_archive_status(connection, existing_id):
                raise ValueError(
                    "An archived swimmer must be restored by an owner from Archive before re-adding them."
                )
            if existing_by_id["gender"] not in {None, member.gender} or (
                existing_by_id["birth_date"]
                and str(existing_by_id["birth_date"]) != member.birthday
            ):
                raise ValueError(
                    f"USA Swimming ID {usaswimming_id} conflicts with the existing swimmer identity."
                )
            existing_name = normalized_name(
                f"{existing_by_id['first_name'] or ''} {existing_by_id['last_name'] or ''}"
            ) or normalized_name(str(existing_by_id["name"] or ""))
            identity_changed = (
                existing_name != normalized_name(member.full_name)
                or str(existing_by_id["first_name"] or "") != member.first_name
                or str(existing_by_id["last_name"] or "") != member.last_name
                or str(existing_by_id["birth_date"] or "") != member.birthday
                or str(existing_by_id["gender"] or "") != member.gender
            )
            connection.execute(
                """
                UPDATE swimmers
                SET name = ?,
                    gender = ?,
                    last_seen_at = ?,
                    last_synced_at = ?,
                    last_error = NULL
                WHERE swimmer_id = ?
                """,
                (
                    member.full_name,
                    member.gender,
                    imported_at,
                    imported_at,
                    existing_id,
                ),
            )
            save_imported_age(connection, existing_id, member.age)
            upsert_identity_profile(
                connection,
                existing_id,
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
            )
            if current_roster is not None:
                upsert_roster_member(
                    connection,
                    team_roster_id=int(current_roster["team_roster_id"]),
                    swimmer_id=existing_id,
                    timestamp=imported_at,
                    actor=source_label,
                )
            if identity_changed:
                updated += 1
            else:
                existing += 1
            continue

        possible_rows = connection.execute(
            """
            SELECT s.swimmer_id, s.name, s.usaswimming_id, p.birth_date
            FROM swimmers s
            LEFT JOIN swimmer_identity_profiles p ON p.swimmer_id = s.swimmer_id
            WHERE s.gender = ?
            ORDER BY s.swimmer_id
            """,
            (member.gender,),
        ).fetchall()
        name_key = normalized_name(member.full_name)
        name_rows = [
            row
            for row in possible_rows
            if normalized_name(str(row["name"] or "")) == name_key
        ]
        archived_name_rows = [
            row
            for row in name_rows
            if fetch_swimmer_archive_status(connection, int(row["swimmer_id"]))
        ]
        if archived_name_rows:
            raise ValueError(
                "An archived swimmer must be restored by an owner from Archive before re-adding them."
            )
        matching_rows = [
            row
            for row in name_rows
            if not (
                member.birthday
                and row["birth_date"]
                and str(row["birth_date"]) != member.birthday
            )
        ]
        if name_rows and not matching_rows:
            raise ValueError(
                f"The roster identity for {member.full_name} conflicts with an existing swimmer."
            )
        if len(matching_rows) > 1:
            raise ValueError(
                f"The roster identity for {member.full_name} is ambiguous; add the correct USA Swimming ID."
            )
        existing_by_name = matching_rows[0] if matching_rows else None
        if existing_by_name is not None:
            current_id = (
                str(existing_by_name["usaswimming_id"] or "")
                if hasattr(existing_by_name, "keys")
                else str(existing_by_name[1] or "")
            )
            swimmer_id = int(
                existing_by_name["swimmer_id"]
                if hasattr(existing_by_name, "keys")
                else existing_by_name[0]
            )
            if not current_id and usaswimming_id:
                connection.execute(
                    """
                    UPDATE swimmers
                    SET usaswimming_id = ?,
                        last_seen_at = ?,
                        last_synced_at = ?,
                        last_error = NULL
                    WHERE swimmer_id = ?
                    """,
                    (usaswimming_id, imported_at, imported_at, swimmer_id),
                )
                updated += 1
            else:
                existing += 1
            save_imported_age(connection, swimmer_id, member.age)
            upsert_identity_profile(
                connection,
                swimmer_id,
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
            )
            if current_roster is not None:
                upsert_roster_member(
                    connection,
                    team_roster_id=int(current_roster["team_roster_id"]),
                    swimmer_id=swimmer_id,
                    timestamp=imported_at,
                    actor=source_label,
                )
            continue

        connection.execute(
            """
            INSERT INTO swimmers (
                name, gender, hometown, swimmer_age,
                roster_page, roster_url, swimmer_url,
                last_seen_at, last_synced_at, last_error, usaswimming_id
            ) VALUES (?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL, ?)
            """,
            (
                member.full_name,
                member.gender,
                member.age,
                f"roster-import://{source_label}",
                f"roster-import://{source_label}/{member.source_row}",
                imported_at,
                imported_at,
                usaswimming_id or None,
            ),
        )
        created_row = connection.execute(
            """
            SELECT swimmer_id FROM swimmers
            WHERE swimmer_url = ? ORDER BY swimmer_id DESC LIMIT 1
            """,
            (f"roster-import://{source_label}/{member.source_row}",),
        ).fetchone()
        if created_row is not None:
            created_swimmer_id = int(created_row["swimmer_id"])
            upsert_identity_profile(
                connection,
                created_swimmer_id,
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
            )
            if current_roster is not None:
                upsert_roster_member(
                    connection,
                    team_roster_id=int(current_roster["team_roster_id"]),
                    swimmer_id=created_swimmer_id,
                    timestamp=imported_at,
                    actor=source_label,
                )
        created += 1

    connection.commit()
    return RosterProfileImportSummary(
        parsed_rows=len(members),
        swimmer_rows=swimmer_rows,
        created_profiles=created,
        existing_profiles=existing,
        updated_existing_profiles=updated,
        skipped_non_swimmers=skipped_non_swimmers,
    )
