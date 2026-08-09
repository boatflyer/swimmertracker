from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass

from swimmers.roster_file import RosterMember
from imports.repository import upsert_identity_profile
from imports.service import normalized_name


@dataclass(frozen=True)
class RosterProfileImportSummary:
    parsed_rows: int
    swimmer_rows: int
    created_profiles: int
    existing_profiles: int
    updated_existing_profiles: int
    skipped_non_swimmers: int
    skipped_missing_id: int
    provisional_profiles: int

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
    provisional_profiles = 0
    swimmer_rows = 0

    for member in members:
        if not member.is_swimmer:
            skipped_non_swimmers += 1
            continue
        swimmer_rows += 1
        usaswimming_id = member.id_card_number.strip()
        existing_by_id = connection.execute(
            "SELECT swimmer_id FROM swimmers WHERE usaswimming_id = ?",
            (usaswimming_id,),
        ).fetchone() if usaswimming_id else None
        if existing_by_id is not None:
            upsert_identity_profile(
                connection,
                int(existing_by_id["swimmer_id"]),
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
            )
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
        matching_rows = [
            row
            for row in possible_rows
            if normalized_name(str(row["name"] or "")) == name_key
            and not (
                member.birthday
                and row["birth_date"]
                and str(row["birth_date"]) != member.birthday
            )
        ]
        existing_by_name = matching_rows[0] if len(matching_rows) == 1 else None
        if existing_by_name is not None:
            current_id = str(existing_by_name["usaswimming_id"] or "") if hasattr(existing_by_name, "keys") else str(existing_by_name[1] or "")
            swimmer_id = int(existing_by_name["swimmer_id"] if hasattr(existing_by_name, "keys") else existing_by_name[0])
            if not current_id and usaswimming_id:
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
            upsert_identity_profile(
                connection,
                swimmer_id,
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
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
            upsert_identity_profile(
                connection,
                int(created_row["swimmer_id"]),
                first_name=member.first_name,
                last_name=member.last_name,
                preferred_name="",
                birth_date=member.birthday or None,
                updated_at=imported_at,
            )
        created += 1
        if not usaswimming_id:
            provisional_profiles += 1

    connection.commit()
    return RosterProfileImportSummary(
        parsed_rows=len(members),
        swimmer_rows=swimmer_rows,
        created_profiles=created,
        existing_profiles=existing,
        updated_existing_profiles=updated,
        skipped_non_swimmers=skipped_non_swimmers,
        skipped_missing_id=skipped_missing_id,
        provisional_profiles=provisional_profiles,
    )
