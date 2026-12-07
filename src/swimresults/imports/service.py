from __future__ import annotations

import csv
from datetime import UTC, datetime
from swimresults.imports.repository import (
    archived_identity_rows,
    find_import_swimmer,
    create_import_swimmer,
    replace_source_swimmers,
    _fetch_swimmer_ids_by_member_number,
    fetch_swimmer_rows,
)
import hashlib
import re
import sqlite3
from swimresults.platform.transactions import transaction
import unicodedata
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, Callable, Iterable

from swimresults.imports.models import ParsedAthlete
from swimresults.imports.normalization import (
    CSV_HEADERS,
    UNAFFILIATED_TEAM_CODE,
    build_member_key,
    derive_season_id,
    normalize_team_code,
    swimmer_display_name,
)
from swimresults.imports.formats.hy3 import parse_hy3_file_full
from swimresults.imports.repository import write_meet_results
from swimresults.imports.formats.meet_manager import (
    meet_manager_version_from_filename,
    parse_meet_manager_file,
)

from swimresults.imports.repository import (
    fetch_identity_alias,
    list_identity_swimmers,
    save_identity_alias,
    upsert_identity_profile,
)
from swimresults.athletes.rosters.repository import fetch_swimmer_archive_status


@dataclass(frozen=True)
class IdentityResolution:
    swimmer_id: int | None
    status: str


def normalized_name(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value or "")
    ascii_text = decomposed.encode("ascii", "ignore").decode("ascii").casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", ascii_text).split())


def source_names(swimmer: ParsedAthlete) -> set[str]:
    return {
        normalized_name(f"{first} {swimmer.last_name}")
        for first in (swimmer.first_name, swimmer.preferred_name)
        if first and swimmer.last_name
    }


def file_sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _candidate_names(row: dict[str, Any]) -> set[str]:
    names = {normalized_name(str(row.get("name") or ""))}
    last_name = str(row.get("last_name") or "")
    for first in (row.get("first_name"), row.get("preferred_name")):
        if first and last_name:
            names.add(normalized_name(f"{first} {last_name}"))
    return {name for name in names if name}


def _birth_date_conflicts(swimmer: ParsedAthlete, row: dict[str, Any]) -> bool:
    birth_date = row.get("birth_date")
    return bool(swimmer.dob and birth_date and swimmer.dob != birth_date)


def candidate_matches(
    swimmer: ParsedAthlete,
    roster: list[dict[str, Any]],
    *,
    limit: int = 3,
    prepared_names=None,
    allow_conflicting_birth_date: bool = False,
) -> list[dict[str, Any]]:
    incoming_names = source_names(swimmer)
    candidates: list[dict[str, Any]] = []
    for row in roster:
        if swimmer.gender and row.get("gender") and swimmer.gender != row.get("gender"):
            continue
        if not allow_conflicting_birth_date and _birth_date_conflicts(swimmer, row):
            continue
        existing_names = (
            prepared_names[int(row["swimmer_id"])]
            if prepared_names is not None
            else _candidate_names(row)
        )
        if not incoming_names or not existing_names:
            continue
        exact = bool(incoming_names & existing_names)
        score = 1.0 if exact else 0.0
        if not exact:
            for incoming in incoming_names:
                for existing in existing_names:
                    matcher = SequenceMatcher(None, incoming, existing)
                    if (
                        matcher.real_quick_ratio() >= 0.72
                        and matcher.quick_ratio() >= 0.72
                    ):
                        score = max(score, matcher.ratio())
        if score < 0.72:
            continue
        candidate = dict(row)
        candidate["score"] = round(score, 3)
        candidate["exact"] = exact
        candidates.append(candidate)
    candidates.sort(
        key=lambda item: (-float(item["score"]), str(item["name"]).casefold())
    )
    return candidates[:limit]


def _archived_identity_match(
    connection: sqlite3.Connection, swimmer: ParsedAthlete
) -> bool:
    incoming_names = source_names(swimmer)
    rows = archived_identity_rows(connection)
    for row in rows:
        if swimmer.gender and row["gender"] and swimmer.gender != row["gender"]:
            continue
        if swimmer.dob and row["birth_date"] and str(row["birth_date"]) != swimmer.dob:
            continue
        names = _candidate_names(dict(row))
        if incoming_names & names:
            return True
    return False


def source_kind_for_path(path: Path) -> str:
    return "meet_manager" if path.suffix.lower() == ".mdb" else "hy3"


def import_mode(team_codes, allowed_team_codes):
    allowed = {
        normalize_team_code(code)
        for code in allowed_team_codes
        if normalize_team_code(code)
    }
    return (
        "club"
        if any(normalize_team_code(code) in allowed for code in team_codes)
        else "external"
    )


def parse_meet_file(path: Path) -> tuple[list[ParsedAthlete], Any, list[Any]]:
    if source_kind_for_path(path) == "meet_manager":
        return parse_meet_manager_file(path)
    return parse_hy3_file_full(path)


def preview_meet_file(
    path: Path,
    connection: sqlite3.Connection,
    *,
    allowed_team_codes: set[str],
    parsed=None,
    source_hash: str | None = None,
) -> dict[str, Any]:
    source_kind = source_kind_for_path(path)
    swimmers, meet, results = parsed if parsed is not None else parse_meet_file(path)
    allowed = {
        normalize_team_code(code)
        for code in allowed_team_codes
        if normalize_team_code(code)
    }
    team_counts: dict[str, int] = {}
    for swimmer in swimmers:
        code = normalize_team_code(swimmer.team_code)
        team_counts[code] = team_counts.get(code, 0) + 1
    mode = import_mode(team_counts, allowed)
    roster = list_identity_swimmers(connection)
    prepared_names = {int(row["swimmer_id"]): _candidate_names(row) for row in roster}
    roster_by_id = {int(row["swimmer_id"]): row for row in roster}
    roster_by_name: dict[str, set[int]] = {}
    for swimmer_id, names in prepared_names.items():
        for name in names:
            roster_by_name.setdefault(name, set()).add(swimmer_id)
    roster_by_usas_id = {
        str(row["usaswimming_id"]): row for row in roster if row.get("usaswimming_id")
    }
    review_rows: list[dict[str, Any]] = []
    seen: set[str] = set()
    ignored_other_team_keys: set[tuple[str, str]] = set()
    ordered_swimmers = sorted(
        swimmers,
        key=lambda swimmer: (
            normalize_team_code(swimmer.team_code) != UNAFFILIATED_TEAM_CODE
        ),
    )
    for swimmer in ordered_swimmers:
        key = build_member_key(swimmer)
        team_code = normalize_team_code(swimmer.team_code)
        is_unaffiliated = team_code == UNAFFILIATED_TEAM_CODE
        if mode == "club" and team_code not in allowed and not is_unaffiliated:
            ignored_other_team_keys.add((key, team_code))
            continue
        if key in seen:
            continue
        seen.add(key)
        alias = fetch_identity_alias(connection, source_kind, key)
        candidates: list[dict[str, Any]] = []
        default_decision = ""
        match_reason = ""
        matched_swimmer: dict[str, Any] | None = None
        conflicting_names = False
        if (
            alias
            and alias["decision"] == "match"
            and alias.get("swimmer_id") is not None
        ):
            alias_swimmer_id = int(alias["swimmer_id"])
            matched_swimmer = roster_by_id.get(alias_swimmer_id)
            if matched_swimmer is None and not fetch_swimmer_archive_status(
                connection, alias_swimmer_id
            ):
                matched_swimmer = find_import_swimmer(
                    connection, swimmer_id=alias_swimmer_id, healthy=True
                )
            if matched_swimmer:
                default_decision = f"match:{matched_swimmer['swimmer_id']}"
                match_reason = "previously confirmed"
        elif alias and alias["decision"] == "ignore":
            default_decision = "ignore"
        elif swimmer.usaswimming_id and swimmer.usaswimming_id in roster_by_usas_id:
            matched_swimmer = roster_by_usas_id[swimmer.usaswimming_id]
            match_reason = "USA Swimming ID"
            if not is_unaffiliated:
                default_decision = f"match:{matched_swimmer['swimmer_id']}"
        else:
            exact_ids = set().union(
                *(roster_by_name.get(name, set()) for name in source_names(swimmer))
            )
            exact_rows = [roster_by_id[swimmer_id] for swimmer_id in sorted(exact_ids)]
            candidates = candidate_matches(
                swimmer, exact_rows, prepared_names=prepared_names,
            )
            if len(candidates) == 1:
                matched_swimmer = candidates[0]
                match_reason = "exact roster name"
                if not is_unaffiliated:
                    default_decision = f"match:{matched_swimmer['swimmer_id']}"
            elif not candidates and exact_rows:
                candidates = candidate_matches(
                    swimmer, exact_rows, prepared_names=prepared_names,
                    allow_conflicting_birth_date=True,
                )
                conflicting_names = bool(candidates)
        if not default_decision and matched_swimmer is None and not conflicting_names:
            candidates = candidate_matches(
                swimmer, roster, prepared_names=prepared_names
            )
        if (
            mode == "external"
            and not is_unaffiliated
            and not default_decision.startswith("match:")
        ):
            ignored_other_team_keys.add((key, team_code))
            continue
        birthdate_conflict = conflicting_names or (
            matched_swimmer is not None and _birth_date_conflicts(swimmer, matched_swimmer)
        )
        if birthdate_conflict:
            default_decision = ""
        elif not default_decision and team_code in allowed and not matched_swimmer:
            default_decision = "create"
        review_rows.append(
            {
                "source_key": key,
                "name": swimmer_display_name(swimmer),
                "gender": swimmer.gender,
                "age": swimmer.age,
                "birth_date": swimmer.dob,
                "birthdate_conflict": birthdate_conflict,
                "team_code": swimmer.team_code,
                "usaswimming_id": swimmer.usaswimming_id,
                "alias": alias,
                "candidates": candidates,
                "default_decision": default_decision,
                "matched_swimmer": matched_swimmer,
                "match_reason": match_reason,
                "can_create": not (
                    swimmer.usaswimming_id
                    and swimmer.usaswimming_id in roster_by_usas_id
                ),
                "likely": bool(candidates or alias or swimmer.usaswimming_id),
                "is_unaffiliated": is_unaffiliated,
            }
        )
    review_rows.sort(
        key=lambda row: (
            0
            if str(row["default_decision"]).startswith("match:")
            else 3
            if row["default_decision"] == "ignore"
            else 1
            if row["candidates"]
            else 2,
            str(row["name"]).casefold(),
        )
    )
    attention_rows = [row for row in review_rows if not row["default_decision"]]
    automatic_rows = [row for row in review_rows if row["default_decision"]]
    recognized_count = sum(
        str(row["default_decision"]).startswith("match:") for row in automatic_rows
    )
    return {
        "path": path,
        "filename": path.name,
        "source_hash": source_hash or file_sha256(path),
        "source_kind": source_kind,
        "source_label": "Meet Manager database"
        if source_kind == "meet_manager"
        else "HY3 file",
        "source_version": meet_manager_version_from_filename(path)
        if source_kind == "meet_manager"
        else None,
        "mode": mode,
        "meet": meet,
        "swimmer_count": len(swimmers),
        "result_count": len(results),
        "id_count": sum(bool(swimmer.usaswimming_id) for swimmer in swimmers),
        "team_counts": sorted(
            team_counts.items(), key=lambda item: (-item[1], item[0])
        ),
        "review_rows": review_rows,
        "attention_rows": attention_rows,
        "automatic_rows": automatic_rows,
        "attention_count": len(attention_rows),
        "automatic_count": len(automatic_rows),
        "matched_count": recognized_count,
        "recognized_count": recognized_count,
        "club_attention_count": sum(
            not row["is_unaffiliated"] for row in attention_rows
        ),
        "unaffiliated_count": sum(row["is_unaffiliated"] for row in review_rows),
        "unaffiliated_attention_count": sum(
            row["is_unaffiliated"] for row in attention_rows
        ),
        "other_team_ignored_count": len(ignored_other_team_keys),
        "remembered_exclusion_count": sum(
            row["default_decision"] == "ignore" for row in automatic_rows
        ),
    }


def resolve_import_athlete(
    connection: sqlite3.Connection,
    swimmer: ParsedAthlete,
    *,
    mode: str,
    decision: str | None,
    imported_at: str,
    actor: str,
    source_kind: str = "hy3",
) -> IdentityResolution:
    source_key = build_member_key(swimmer)
    display_name = swimmer_display_name(swimmer)
    alias = fetch_identity_alias(connection, source_kind, source_key)
    if decision == "create" and swimmer.usaswimming_id:
        existing = find_import_swimmer(connection, usa_id=swimmer.usaswimming_id)
        if existing is not None:
            if fetch_swimmer_archive_status(connection, int(existing["swimmer_id"])):
                return IdentityResolution(None, "archived")
            decision = f"match:{int(existing['swimmer_id'])}"
    if decision == "ignore":
        save_identity_alias(
            connection,
            source_kind=source_kind,
            source_key=source_key,
            decision="ignore",
            swimmer_id=None,
            source_name=display_name,
            source_gender=swimmer.gender,
            source_birth_date=swimmer.dob,
            source_team_code=swimmer.team_code,
            created_at=imported_at,
            created_by=actor,
        )
        return IdentityResolution(None, "ignored")
    if decision and decision.startswith("match:") and decision[6:].isdigit():
        swimmer_id = int(decision[6:])
        exists = find_import_swimmer(connection, swimmer_id=swimmer_id)
        if exists is None:
            return IdentityResolution(None, "unresolved")
        if fetch_swimmer_archive_status(connection, swimmer_id):
            return IdentityResolution(None, "archived")
        save_identity_alias(
            connection,
            source_kind=source_kind,
            source_key=source_key,
            decision="match",
            swimmer_id=swimmer_id,
            source_name=display_name,
            source_gender=swimmer.gender,
            source_birth_date=swimmer.dob,
            source_team_code=swimmer.team_code,
            created_at=imported_at,
            created_by=actor,
        )
        upsert_identity_profile(
            connection,
            swimmer_id,
            first_name=swimmer.first_name,
            last_name=swimmer.last_name,
            preferred_name=swimmer.preferred_name,
            birth_date=exists["birth_date"] or swimmer.dob,
            updated_at=imported_at,
        )
        return IdentityResolution(swimmer_id, "matched")

    if not decision and alias:
        if alias["decision"] == "ignore":
            return IdentityResolution(None, "ignored")
        if alias.get("swimmer_id") is not None:
            alias_swimmer_id = int(alias["swimmer_id"])
            if fetch_swimmer_archive_status(connection, alias_swimmer_id):
                return IdentityResolution(None, "archived")
            row = find_import_swimmer(connection, swimmer_id=alias_swimmer_id)
            if row and _birth_date_conflicts(swimmer, row):
                return IdentityResolution(None, "unresolved")
            return IdentityResolution(alias_swimmer_id, "matched")

    if (
        normalize_team_code(swimmer.team_code) == UNAFFILIATED_TEAM_CODE
        and not decision
    ):
        return IdentityResolution(None, "unresolved")

    if not decision and swimmer.usaswimming_id:
        row = find_import_swimmer(connection, usa_id=swimmer.usaswimming_id)
        if row is not None:
            swimmer_id = int(row["swimmer_id"])
            if fetch_swimmer_archive_status(connection, swimmer_id):
                return IdentityResolution(None, "archived")
            if _birth_date_conflicts(swimmer, row):
                return IdentityResolution(None, "unresolved")
            upsert_identity_profile(
                connection,
                swimmer_id,
                first_name=swimmer.first_name,
                last_name=swimmer.last_name,
                preferred_name=swimmer.preferred_name,
                birth_date=swimmer.dob,
                updated_at=imported_at,
            )
            return IdentityResolution(swimmer_id, "matched")

    roster = list_identity_swimmers(connection)
    candidates = candidate_matches(swimmer, roster)
    if not decision and len(candidates) == 1 and candidates[0]["exact"]:
        swimmer_id = int(candidates[0]["swimmer_id"])
        return IdentityResolution(swimmer_id, "matched")

    if not decision:
        incoming_names = source_names(swimmer)
        if any(
            _birth_date_conflicts(swimmer, row)
            and (not swimmer.gender or not row.get("gender") or swimmer.gender == row["gender"])
            and incoming_names & _candidate_names(row)
            for row in roster
        ):
            return IdentityResolution(None, "unresolved")

    if mode == "external" and decision != "create":
        return IdentityResolution(None, "unresolved" if candidates else "excluded")

    if mode == "club" and len(candidates) > 1 and decision != "create":
        return IdentityResolution(None, "unresolved")

    if decision == "create" or mode == "club":
        if _archived_identity_match(connection, swimmer):
            return IdentityResolution(None, "archived")
        source_url = f"identity://{source_kind}/{source_key}"
        row = create_import_swimmer(
            connection, swimmer, source_url=source_url, imported_at=imported_at
        )
        if row is None:
            return IdentityResolution(None, "unresolved")
        swimmer_id = int(row["swimmer_id"])
        upsert_identity_profile(
            connection,
            swimmer_id,
            first_name=swimmer.first_name,
            last_name=swimmer.last_name,
            preferred_name=swimmer.preferred_name,
            birth_date=swimmer.dob,
            updated_at=imported_at,
        )
        save_identity_alias(
            connection,
            source_kind=source_kind,
            source_key=source_key,
            decision="match",
            swimmer_id=swimmer_id,
            source_name=display_name,
            source_gender=swimmer.gender,
            source_birth_date=swimmer.dob,
            source_team_code=swimmer.team_code,
            created_at=imported_at,
            created_by=actor,
        )
        return IdentityResolution(swimmer_id, "created")
    return IdentityResolution(None, "unresolved")


def import_source_paths(
    connection: sqlite3.Connection,
    input_paths: Iterable[Path],
    *,
    imported_at: str | None = None,
    roster_connection: sqlite3.Connection | None = None,
    allowed_team_codes: Iterable[str] | None = None,
    include_all_teams: bool = False,
    identity_resolver_fn: Callable[
        [sqlite3.Connection, ParsedAthlete], tuple[int | None, str]
    ]
    | None = None,
    parsed=None,
    source_hash: str | None = None,
) -> list[dict[str, object]]:
    timestamp = imported_at or datetime.now(UTC).isoformat()
    roster = roster_connection or connection
    results: list[dict[str, object]] = []
    for input_path in input_paths:
        resolved_input = Path(input_path)
        swimmers, meet, parsed_results = (
            parsed if parsed is not None else parse_meet_file(resolved_input)
        )
        with transaction(connection):
            source_file = str(resolved_input.resolve())
            source_count = len(swimmers)
            resolution_counts: dict[str, int] = {}
            imported_count = replace_source_swimmers(
                connection,
                source_file=source_file,
                swimmers=swimmers,
                imported_at=timestamp,
                roster_connection=roster_connection,
                allowed_team_codes=allowed_team_codes,
                include_all_teams=include_all_teams,
                identity_resolver_fn=identity_resolver_fn,
                resolution_counts=resolution_counts,
            )

            results_written = 0
            roster_members_added: dict[str, int] = {}
            if meet is not None and imported_count > 0:
                swimmer_ids_by_member = _fetch_swimmer_ids_by_member_number(
                    connection, source_file=source_file
                )
                results_written = write_meet_results(
                    roster,
                    source_file=source_file,
                    meet=meet,
                    swimmer_ids_by_member=swimmer_ids_by_member,
                    parsed_results=parsed_results,
                    source_kind=source_kind_for_path(resolved_input),
                    source_hash=source_hash,
                )
                season_id = derive_season_id(meet.start_date)
                if season_id is not None:
                    from swimresults.athletes.rosters.service import (
                        add_meet_roster_members,
                    )
                    from swimresults.shared.season import (
                        course_type,
                        meet_course_type_for_date_value,
                    )

                    course_types = {
                        selected
                        for result in parsed_results
                        if (selected := course_type(result.course)) is not None
                    }
                    selected_course_type = meet_course_type_for_date_value(
                        meet.start_date
                    )
                    date_scoped_swimmer_ids: set[int] = set()
                    if (
                        len(course_types) == 1
                        and source_kind_for_path(resolved_input) == "hy3"
                    ):
                        date_scoped_swimmer_ids.update(swimmer_ids_by_member.values())
                    else:
                        for result in parsed_results:
                            swimmer_id = swimmer_ids_by_member.get(
                                (
                                    normalize_team_code(result.team_code),
                                    result.member_number,
                                )
                            )
                            if swimmer_id is not None:
                                date_scoped_swimmer_ids.add(swimmer_id)
                    swimmer_ids_by_course_type = (
                        {selected_course_type: date_scoped_swimmer_ids}
                        if selected_course_type is not None and date_scoped_swimmer_ids
                        else {}
                    )
                    roster_members_added = add_meet_roster_members(
                        roster,
                        season_id=season_id,
                        swimmer_ids_by_course_type=swimmer_ids_by_course_type,
                        actor=f"{source_kind_for_path(resolved_input)}:{resolved_input.name}",
                        timestamp=timestamp,
                    )

            results.append(
                {
                    "input_path": str(resolved_input),
                    "source_file": source_file,
                    "source_count": source_count,
                    "imported_count": imported_count,
                    "excluded_count": source_count - imported_count,
                    "matched_count": resolution_counts.get("matched", 0),
                    "created_profiles": resolution_counts.get("created", 0),
                    "unresolved_count": resolution_counts.get("unresolved", 0),
                    "identity_excluded_count": resolution_counts.get("excluded", 0)
                    + resolution_counts.get("ignored", 0),
                    "results_written": results_written,
                    "roster_members_added": roster_members_added,
                    "meet_name": meet.name if meet else "",
                }
            )
    return results


def export_csv(
    connection: sqlite3.Connection,
    output_path: Path,
    *,
    source_files: Iterable[str] | None = None,
) -> int:
    rows = fetch_swimmer_rows(connection, source_files=source_files)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(CSV_HEADERS)
        for row in rows:
            writer.writerow([row[column] for column in CSV_HEADERS])
    return len(rows)
