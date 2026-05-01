from __future__ import annotations

import logging
import os
from typing import Any

logger = logging.getLogger(__name__)


def _resend_module() -> Any | None:
    try:
        import resend  # type: ignore
    except ImportError:
        logger.warning("resend package not installed; email send is a no-op")
        return None
    return resend


def from_address() -> str:
    return (os.getenv("SWIMRESULTS_FROM_EMAIL") or "noreply@example.invalid").strip()


def is_configured() -> bool:
    return bool((os.getenv("RESEND_API_KEY") or "").strip())


def send_email(*, to: str, subject: str, html: str, text: str | None = None) -> bool:
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not api_key:
        logger.warning("RESEND_API_KEY not set; skipping email to %s", to)
        return False
    resend = _resend_module()
    if resend is None:
        return False
    resend.api_key = api_key
    payload: dict[str, Any] = {
        "from": from_address(),
        "to": [to],
        "subject": subject,
        "html": html,
    }
    if text:
        payload["text"] = text
    try:
        resend.Emails.send(payload)
    except Exception:
        logger.exception("resend send failed for %s", to)
        return False
    return True


def send_verification_email(*, to: str, club_name: str, verify_url: str) -> bool:
    subject = f"Verify your email for {club_name}"
    html = (
        f"<p>Hi,</p>"
        f"<p>You signed up for a coach account at <strong>{club_name}</strong>. "
        f"Click the link below to verify this email address:</p>"
        f'<p><a href="{verify_url}">{verify_url}</a></p>'
        f"<p>After verifying, you'll have read-only access to the club's data. "
        f"An administrator will review your account and grant full access.</p>"
        f"<p>If you didn't request this, ignore this email.</p>"
    )
    text = (
        f"You signed up for a coach account at {club_name}.\n\n"
        f"Verify this email by visiting: {verify_url}\n\n"
        f"After verifying, you'll have read-only access until an administrator "
        f"grants full access. If you didn't request this, ignore this email."
    )
    return send_email(to=to, subject=subject, html=html, text=text)
