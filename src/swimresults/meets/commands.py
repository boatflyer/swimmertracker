from datetime import UTC, datetime
from hashlib import sha256
import json

from swimresults.platform.transactions import transaction
from swimresults.shared.commands import CommandError
from swimresults.meets.repository import (
    create_planned_meet,
    update_planned_meet,
    fetch_planned_meet,
    meet_page,
)
from swimresults.meets.service import validate_meet_form

FIELDS = {
    "name",
    "start_date",
    "end_date",
    "venue",
    "course",
    "entry_deadline",
    "notes",
    "status",
}


def meet_view(row):
    values = {key: row.get(key) for key in sorted(FIELDS)}
    revision = sha256(
        json.dumps(
            [row["planned_meet_id"], values, row["updated_at"]], sort_keys=True
        ).encode()
    ).hexdigest()
    return {
        "id": row["planned_meet_id"],
        "public_id": row["public_id"],
        **values,
        "revision": revision,
    }


def get_meet(connection, meet_id):
    row = fetch_planned_meet(connection, meet_id)
    if row is None:
        raise CommandError("not_found", "Meet not found.", 404)
    return meet_view(row)


def list_meets(connection, *, cursor, limit):
    rows = meet_page(connection, cursor, limit + 1)
    return {
        "meets": [meet_view(row) for row in rows[:limit]],
        "next_cursor": rows[limit - 1]["planned_meet_id"]
        if len(rows) > limit
        else None,
    }


def save_meet(connection, payload, *, actor, meet_id=None, revision=None):
    if set(payload) - FIELDS or any(
        value is not None and not isinstance(value, str) for value in payload.values()
    ):
        raise CommandError(
            "invalid_meet", "Use the documented meet fields with text or null values."
        )
    with transaction(connection):
        current = get_meet(connection, meet_id) if meet_id is not None else None
        if current:
            if not revision:
                raise CommandError(
                    "revision_required", "Send the meet revision in If-Match.", 428
                )
            if revision != current["revision"]:
                raise CommandError(
                    "stale_meet",
                    "This meet changed. Reload its details before saving.",
                    412,
                )
        merged = {**({k: current[k] for k in FIELDS} if current else {}), **payload}
        try:
            values = validate_meet_form(
                {k: v or "" for k, v in merged.items()},
                timestamp=datetime.now(UTC).isoformat(),
                actor=actor,
            )
        except ValueError as error:
            raise CommandError("invalid_meet", str(error), 422) from error
        if current:
            update_planned_meet(connection, meet_id, values)
        else:
            meet_id = create_planned_meet(connection, values)
        return get_meet(connection, meet_id)
