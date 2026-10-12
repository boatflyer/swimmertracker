from datetime import UTC, datetime
import secrets

from werkzeug.security import generate_password_hash

from swimresults.access.admin_login import verify_password_with_optional_pepper
from swimresults.access.profile import repository
from swimresults.access.repository import fetch_coach_account_by_id, fetch_coach_account_by_email
from swimresults.access.service import hash_share_token, is_valid_auth_email, is_bounded_auth_password
from swimresults.platform.transactions import transaction
from swimresults.shared.account_settings import EmailChange, EMAIL_CHANGE_LIFETIME

INVALID_EMAIL_CHANGE = "This email change link is invalid, expired, or no longer available."


def own_account(connection, account_id, club_slug, expected_revision=None):
    account = fetch_coach_account_by_id(connection, account_id)
    if not account or account["club_slug"] != club_slug or (not account["is_active"] and not account["email_verified_at"]):
        raise PermissionError("Account unavailable.")
    if expected_revision is not None and account["auth_revision"] != expected_revision:
        raise PermissionError("Your account changed. Sign in again.")
    return account


def verify_current_password(account, password):
    if not is_bounded_auth_password(password) or not verify_password_with_optional_pepper(account["password_hash"], password):
        raise ValueError("Your current password is incorrect.")


def update_name(connection, *, account_id, club_slug, name, expected_revision=None):
    name = " ".join(str(name).split())
    if len(name) > 80:
        raise ValueError("Use a name of 80 characters or fewer.")
    with transaction(connection):
        own_account(connection, account_id, club_slug, expected_revision)
        repository.save_name(connection, account_id, name)


def update_password(connection, *, account_id, club_slug, current_password, password, confirmation, expected_revision=None):
    if not 8 <= len(password) <= 128:
        raise ValueError("Use a new password of 8–128 characters.")
    if password != confirmation:
        raise ValueError("The new passwords do not match.")
    password_hash = generate_password_hash(password)
    with transaction(connection):
        account = own_account(connection, account_id, club_slug, expected_revision)
        verify_current_password(account, current_password)
        repository.save_password(connection, account_id, password_hash)
        repository.invalidate_credentials_tokens(connection, account_id, datetime.now(UTC).isoformat())
    return own_account(connection, account_id, club_slug)


def request_email_change(connection, *, account_id, club_slug, email, current_password, now=None, bootstrap_email=None, expected_revision=None):
    email = str(email).strip().lower()
    if not is_valid_auth_email(email):
        raise ValueError("Enter a valid email address.")
    now = now or datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    with transaction(connection):
        account = own_account(connection, account_id, club_slug, expected_revision)
        verify_current_password(account, current_password)
        if email == account["email"]:
            raise ValueError("Enter a different email address.")
        if fetch_coach_account_by_email(connection, email=email, club_slug=club_slug):
            raise ValueError("That email already has an account in this club.")
        if bootstrap_email:
            repository.bind_bootstrap_identity(connection, account_id, bootstrap_email)
        repository.cancel_email_changes(connection, account_id)
        repository.insert_email_change(connection, token_hash=hash_share_token(token), account_id=account_id,
                                      new_email=email, revision=account["auth_revision"], created_at=now.isoformat(),
                                      expires_at=(now + EMAIL_CHANGE_LIFETIME).isoformat())
    return token, email


def valid_email_change(connection, *, token, club_slug, now=None):
    return EmailChange.from_row(repository.email_change(connection, token_hash=hash_share_token(token), club_slug=club_slug), now=now)


def confirm_email_change(connection, *, token, club_slug, now=None):
    now = now or datetime.now(UTC)
    with transaction(connection):
        change = valid_email_change(connection, token=token, club_slug=club_slug, now=now)
        if not change:
            raise ValueError(INVALID_EMAIL_CHANGE)
        if fetch_coach_account_by_email(connection, email=change.new_email, club_slug=club_slug):
            raise ValueError("That email already has an account in this club. Request another address.")
        repository.save_email(connection, change.account_id, change.new_email, now.isoformat())
        repository.invalidate_credentials_tokens(connection, change.account_id, now.isoformat())
    return own_account(connection, change.account_id, club_slug)
