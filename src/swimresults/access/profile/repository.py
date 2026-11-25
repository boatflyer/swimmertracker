def email_change(connection, *, token_hash=None, account_id=None, club_slug):
    row = connection.execute(
        """SELECT change.*, account.auth_revision AS current_revision,
                  account.is_active, account.email_verified_at
           FROM account_email_changes change JOIN coach_accounts account USING(coach_account_id)
           WHERE account.club_slug = ? AND change.consumed_at IS NULL
             AND (? IS NULL OR change.token_hash = ?)
             AND (? IS NULL OR change.coach_account_id = ?)
           ORDER BY change.created_at DESC LIMIT 1""",
        (club_slug, token_hash, token_hash, account_id, account_id),
    ).fetchone()
    return dict(row) if row else None


def cancel_email_changes(connection, account_id):
    return connection.execute("DELETE FROM account_email_changes WHERE coach_account_id = ?", (account_id,)).rowcount


def remove_email_change(connection, token_hash):
    connection.execute("DELETE FROM account_email_changes WHERE token_hash = ?", (token_hash,))


def insert_email_change(connection, *, token_hash, account_id, new_email, revision, created_at, expires_at):
    connection.execute(
        """INSERT INTO account_email_changes
           (token_hash, coach_account_id, new_email, auth_revision, created_at, expires_at)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (token_hash, account_id, new_email, revision, created_at, expires_at),
    )


def save_name(connection, account_id, name):
    connection.execute("UPDATE coach_accounts SET display_name = ? WHERE coach_account_id = ?", (name, account_id))


def invalidate_credentials_tokens(connection, account_id, now):
    for table in ("coach_password_resets", "coach_email_verifications", "account_email_changes"):
        connection.execute(f"UPDATE {table} SET consumed_at = ? WHERE coach_account_id = ? AND consumed_at IS NULL", (now, account_id))


def save_password(connection, account_id, password_hash):
    connection.execute("UPDATE coach_accounts SET password_hash = ?, auth_revision = auth_revision + 1 WHERE coach_account_id = ?", (password_hash, account_id))


def save_email(connection, account_id, email, now):
    connection.execute("UPDATE coach_accounts SET email = ?, email_verified_at = ?, auth_revision = auth_revision + 1 WHERE coach_account_id = ?", (email, now, account_id))


def bind_bootstrap_identity(connection, account_id, email):
    connection.execute("UPDATE coach_accounts SET bootstrap_email = COALESCE(bootstrap_email, ?) WHERE coach_account_id = ?", (email, account_id))
