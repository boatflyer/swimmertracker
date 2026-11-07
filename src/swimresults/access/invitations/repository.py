def fetch_invitation(connection, *, token_hash=None, invitation_id=None):
    column, value = ("token_hash", token_hash) if token_hash is not None else ("invitation_id", invitation_id)
    row = connection.execute(f"SELECT * FROM coach_invitations WHERE {column} = ?", (value,)).fetchone()
    return dict(row) if row else None


def list_invitations(connection, *, email=None):
    where = "WHERE email = ?" if email is not None else ""
    return [dict(row) for row in connection.execute(
        f"SELECT invitation_id, email, created_at, expires_at, sent_at, accepted_at, cancelled_at, delivery_failed_at FROM coach_invitations {where} ORDER BY created_at DESC, invitation_id",
        (email,) if email is not None else (),
    )]


def insert_invitation(connection, row):
    connection.execute(
        "INSERT INTO coach_invitations (invitation_id, email, token_hash, created_by, created_at, expires_at) VALUES (?, ?, ?, ?, ?, ?)",
        tuple(row[key] for key in ("invitation_id", "email", "token_hash", "created_by", "created_at", "expires_at")),
    )


def mark_sent(connection, invitation_id, *, now, succeeded):
    if succeeded:
        connection.execute("UPDATE coach_invitations SET sent_at = ? WHERE invitation_id = ?", (now, invitation_id))
    else:
        connection.execute("UPDATE coach_invitations SET delivery_failed_at = ?, cancelled_at = ? WHERE invitation_id = ? AND accepted_at IS NULL", (now, now, invitation_id))


def mark_cancelled(connection, invitation_id, *, now):
    connection.execute("UPDATE coach_invitations SET cancelled_at = ? WHERE invitation_id = ?", (now, invitation_id))


def mark_accepted(connection, invitation_id, *, now):
    connection.execute("UPDATE coach_invitations SET accepted_at = ? WHERE invitation_id = ?", (now, invitation_id))
