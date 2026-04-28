from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass

from intake.roster_file import RosterMember


@dataclass(frozen=True)
class RosterProfileImportSummary:
    parsed_rows: int
    swimmer_rows: int
    created_profiles: int
    existing_profiles: int
    updated_existing_profiles: int
    skipped_non_swimmers: int
    skipped_missing_id: int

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
    skipped_missing_id = 0
    swimmer_rows = 0

    for member in members:
        if not member.is_swimmer:
            skipped_non_swimmers += 1
            continue
        swimmer_rows += 1
        usaswimming_id = member.id_card_number.strip()
        if not usaswimming_id:
            skipped_missing_id += 1
            continue

        existing_by_id = connection.execute(
            "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
            (usaswimming_id,),
        ).fetchone()
        if existing_by_id is not None:
            existing += 1
            continue

        existing_by_name = connection.execute(
            """
            SELECT swimmer_id, usaswimming_id
            FROM swimmers
            WHERE lower(name) = lower(?) AND gender = ?
            ORDER BY swimmer_id
            LIMIT 1
            """,
            (member.full_name, member.gender),
        ).fetchone()
        if existing_by_name is not None:
            current_id = str(existing_by_name["usaswimming_id"] or "") if hasattr(existing_by_name, "keys") else str(existing_by_name[1] or "")
            swimmer_id = int(existing_by_name["swimmer_id"] if hasattr(existing_by_name, "keys") else existing_by_name[0])
            if not current_id:
                connection.execute(
                    """
                    UPDATE swimmers
                    SET usaswimming_id = ?,
                        swimmer_age = COALESCE(?, swimmer_age),
                        last_seen_at = ?,
                        last_synced_at = ?,
                        last_error = NULL
                    WHERE swimmer_id = ?
                    """,
                    (usaswimming_id, member.age, imported_at, imported_at, swimmer_id),
                )
                updated += 1
            else:
                existing += 1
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
                f"roster-import://{usaswimming_id}",
                imported_at,
                imported_at,
                usaswimming_id,
            ),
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
        skipped_missing_id=skipped_missing_id,
    )
