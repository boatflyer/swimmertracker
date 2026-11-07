from datetime import UTC, datetime
import secrets
from uuid import uuid4

from werkzeug.security import generate_password_hash

from swimresults.access.invitations import repository
from swimresults.access.repository import fetch_coach_account_by_email, insert_invited_coach_account
from swimresults.access.service import hash_share_token, is_valid_auth_email
from swimresults.clubs.repository import fetch_current_club
from swimresults.platform.transactions import transaction
from swimresults.shared.invitations import INVITATION_LIFETIME, InvitationStatus, invitation_status

INVALID_INVITATION = "This invitation is invalid, expired, or no longer available. Ask your club administrator for a new invitation."


def invitation_details(connection):
    now = datetime.now(UTC)
    result = []
    for row in repository.list_invitations(connection):
        status = invitation_status(row, now=now)
        result.append({**row, "status": status.value, "can_cancel": status == InvitationStatus.PENDING})
    return result


def create_invitation(connection, *, email, created_by, now=None):
    now = now or datetime.now(UTC)
    email = email.strip().lower()
    if not is_valid_auth_email(email):
        raise ValueError("Enter a valid email address.")
    token = secrets.token_urlsafe(32)
    row = {"invitation_id": uuid4().hex, "email": email, "token_hash": hash_share_token(token),
           "created_by": created_by, "created_at": now.isoformat(), "expires_at": (now + INVITATION_LIFETIME).isoformat()}
    with transaction(connection):
        club = fetch_current_club(connection)
        if fetch_coach_account_by_email(connection, email=email, club_slug=club["slug"]):
            raise ValueError("This email already has an account at this club. Manage that account instead.")
        if any(invitation_status(item, now=now) == InvitationStatus.PENDING
               for item in repository.list_invitations(connection, email=email)):
            raise ValueError("An invitation is already pending for this email. Cancel it before inviting again.")
        repository.insert_invitation(connection, row)
    return row, token


def record_delivery(connection, invitation_id, *, succeeded):
    with transaction(connection):
        repository.mark_sent(connection, invitation_id, now=datetime.now(UTC).isoformat(), succeeded=succeeded)


def cancel_invitation(connection, invitation_id, *, now=None):
    now = now or datetime.now(UTC)
    with transaction(connection):
        row = repository.fetch_invitation(connection, invitation_id=invitation_id)
        if row is None:
            raise LookupError("Invitation not found.")
        if invitation_status(row, now=now) != InvitationStatus.PENDING:
            raise ValueError("Only pending invitations can be cancelled.")
        repository.mark_cancelled(connection, invitation_id, now=now.isoformat())


def valid_invitation(connection, token, *, now=None):
    row = repository.fetch_invitation(connection, token_hash=hash_share_token(token))
    if row is None or invitation_status(row, now=now) != InvitationStatus.PENDING:
        raise ValueError(INVALID_INVITATION)
    return row


def accept_invitation(connection, token, *, password, confirm_password, email=None, now=None):
    if not 8 <= len(password) <= 128:
        raise ValueError("Use a password of 8–128 characters.")
    if password != confirm_password:
        raise ValueError("Passwords must match.")
    password_hash = generate_password_hash(password)
    with transaction(connection):
        now = now or datetime.now(UTC)
        row = valid_invitation(connection, token, now=now)
        if email is not None and email.strip().lower() != row["email"]:
            raise ValueError("This invitation is for a different email address.")
        club = fetch_current_club(connection)
        if fetch_coach_account_by_email(connection, email=row["email"], club_slug=club["slug"]):
            raise ValueError("This email already has an account at this club. Sign in or contact your administrator.")
        insert_invited_coach_account(connection, email=row["email"], club_slug=club["slug"], password_hash=password_hash, now=now.isoformat())
        repository.mark_accepted(connection, row["invitation_id"], now=now.isoformat())
        return fetch_coach_account_by_email(connection, email=row["email"], club_slug=club["slug"])
