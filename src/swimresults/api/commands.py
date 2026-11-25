from datetime import UTC, datetime
from hashlib import sha256
import json

from swimresults.platform.transactions import transaction
from swimresults.shared.commands import CommandError
from swimresults.api.repository import saved_command, save_command


def execute_once(connection, *, club_id, principal, command, key, payload, execute, after_commit=None):
    fingerprint = sha256(
        json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    with transaction(connection):
        previous = saved_command(connection, club_id, principal, command, key)
        if previous:
            if previous[0] != fingerprint:
                raise CommandError(
                    "idempotency_conflict",
                    "This request key was already used with different input.",
                    409,
                )
            return previous[1]
        result = execute()
        save_command(
            connection,
            club_id,
            principal,
            command,
            key,
            fingerprint,
            result,
            datetime.now(UTC).isoformat(),
        )
    if after_commit is not None:
        after_commit(result)
    return result
