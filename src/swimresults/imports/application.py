from dataclasses import asdict, is_dataclass
from datetime import UTC, datetime
import json
from pathlib import Path
import sqlite3
from time import perf_counter
from typing import Any

from swimresults.imports.normalization import (
    UNAFFILIATED_TEAM_CODE,
    build_meet_id,
    build_member_key,
)
from swimresults.imports.service import import_source_paths
from swimresults.platform.transactions import transaction
from swimresults.meets.repository import (
    create_planned_meet,
    fetch_planned_meet,
    link_imported_meet,
    list_planned_meets,
)
from swimresults.meets.service import validate_meet_form
from swimresults.shared.time_utils import normalize_match_text
from swimresults.imports.repository import create_import_run
from swimresults.imports.commands import ReviewDecision
from swimresults.imports.service import (
    file_sha256,
    parse_meet_file,
    preview_meet_file,
    resolve_import_athlete,
    source_kind_for_path,
    import_mode,
)


def _json_value(value):
    if is_dataclass(value):
        return asdict(value)
    if isinstance(value, Path):
        return value.name
    raise TypeError(type(value).__name__)


def completed_summary(run: dict[str, Any]) -> dict[str, Any]:
    review = json.loads(run.get("review_json") or "{}")
    return {
        "source_file": run["source_file"],
        "matched_count": run["matched_rows"],
        "recognized_count": run["matched_rows"] + run["created_profiles"],
        "created_profiles": run["created_profiles"],
        "unresolved_count": run["excluded_rows"],
        "identity_excluded_count": 0,
        "results_written": run["results_written"],
        "unaffiliated_decided_count": review.get("unaffiliated_count", 0)
        - review.get("unaffiliated_attention_count", 0),
        "unaffiliated_unresolved_count": review.get("unaffiliated_attention_count", 0),
        "other_team_ignored_count": review.get("other_team_ignored_count", 0),
    }


def confirm_import(
    connection: sqlite3.Connection,
    path: Path,
    *,
    team_codes: set[str],
    decision: ReviewDecision,
    actor: str,
    parsed=None,
    source_hash: str | None = None,
    initial_timings=None,
) -> tuple[int, int | None]:
    timestamp = datetime.now(UTC).isoformat()
    timings = dict(initial_timings or {})
    source_kind = source_kind_for_path(path)
    values = {
        "source_kind": source_kind,
        "source_file": path.name,
        "source_hash": "",
        "created_at": timestamp,
        "created_by": actor,
        "mode": "club",
        "status": "failed",
    }
    try:
        start = perf_counter()
        source_hash = source_hash or file_sha256(path)
        values["source_hash"] = source_hash
        timings.setdefault("hash_ms", round((perf_counter() - start) * 1000, 2))
        start = perf_counter()
        parsed = parsed if parsed is not None else parse_meet_file(path)
        timings.setdefault("parse_ms", round((perf_counter() - start) * 1000, 2))
        wait_start = perf_counter()
        with transaction(connection):
            timings.setdefault(
                "db_wait_ms", round((perf_counter() - wait_start) * 1000, 2)
            )
            write_start = perf_counter()
            mode = decision.mode or import_mode(
                (swimmer.team_code for swimmer in parsed[0]), team_codes
            )
            if mode not in {"club", "external"}:
                raise ValueError("Choose a valid import mode.")
            values["mode"] = mode
            meet = parsed[1]
            planned_id = decision.planned_meet_id
            if (
                planned_id is not None
                and fetch_planned_meet(connection, planned_id) is None
            ):
                raise ValueError("That planned meet is no longer available.")
            if decision.create_meet and meet is not None and meet.start_date:
                planned_id = next(
                    (
                        int(row["planned_meet_id"])
                        for row in list_planned_meets(connection)
                        if row["start_date"] == meet.start_date
                        and normalize_match_text(row["name"])
                        == normalize_match_text(meet.name)
                    ),
                    None,
                )
                if planned_id is None:
                    planned_id = create_planned_meet(
                        connection,
                        validate_meet_form(
                            {
                                "name": meet.name or path.stem,
                                "start_date": meet.start_date,
                                "end_date": meet.end_date,
                                "venue": meet.venue,
                                "course": meet.canonical_course or "",
                                "status": "open",
                            },
                            timestamp=timestamp,
                            actor=actor,
                        ),
                    )

            def resolver(db, swimmer):
                resolution = resolve_import_athlete(
                    db,
                    swimmer,
                    mode=mode,
                    decision=decision.decisions.get(build_member_key(swimmer), ""),
                    imported_at=timestamp,
                    actor=actor,
                    source_kind=source_kind,
                )
                return resolution.swimmer_id, resolution.status

            arguments = dict(
                imported_at=timestamp,
                allowed_team_codes=team_codes | {UNAFFILIATED_TEAM_CODE},
                include_all_teams=mode == "external",
                identity_resolver_fn=resolver,
                parsed=parsed,
                source_hash=source_hash,
            )
            imported = import_source_paths(
                connection, [path], roster_connection=connection, **arguments
            )[0]
            if planned_id is not None and meet is not None:
                link_imported_meet(
                    connection,
                    planned_meet_id=planned_id,
                    imported_meet_id=build_meet_id(meet),
                    source_file=str(path.resolve()),
                    linked_at=timestamp,
                    actor=actor,
                )
            snapshot = preview_meet_file(
                path,
                connection,
                allowed_team_codes=team_codes,
                parsed=parsed,
                source_hash=source_hash,
            )
            snapshot.pop("path", None)
            snapshot["snapshot_version"] = 1
            timings["apply_and_review_ms"] = round(
                (perf_counter() - write_start) * 1000, 2
            )
            values.update(
                status="completed",
                planned_meet_id=planned_id,
                meet_name=meet.name if meet else None,
                meet_start_date=meet.start_date if meet else None,
                swimmer_rows=imported["source_count"],
                matched_rows=imported["matched_count"],
                created_profiles=imported["created_profiles"],
                excluded_rows=int(imported["identity_excluded_count"])
                + int(imported["unresolved_count"]),
                results_written=imported["results_written"],
                completed_at=timestamp,
                review=json.loads(json.dumps(snapshot, default=_json_value)),
                timings=timings,
            )
            run_id = create_import_run(connection, values)
        return run_id, planned_id
    except (ValueError, OSError, sqlite3.Error):
        values.update(
            status="failed",
            planned_meet_id=None,
            error_message="The file could not be saved. No changes from this file were kept.",
            timings=timings,
        )
        with transaction(connection):
            create_import_run(connection, values)
        raise
