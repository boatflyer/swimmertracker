import json


def saved_command(connection, club_id, principal, command, key):
    row = connection.execute(
        "SELECT fingerprint,response_json FROM main.api_commands WHERE club_id=? AND principal=? AND command=? AND idempotency_key=?",
        (club_id, principal, command, key),
    ).fetchone()
    return (row[0], json.loads(row[1])) if row else None


def save_command(
    connection, club_id, principal, command, key, fingerprint, response, timestamp
):
    connection.execute(
        "INSERT INTO main.api_commands VALUES (?,?,?,?,?,?,?)",
        (
            club_id,
            principal,
            command,
            key,
            fingerprint,
            json.dumps(response),
            timestamp,
        ),
    )
