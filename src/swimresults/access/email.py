from __future__ import annotations

import logging
import os
from html import escape
from typing import Any

logger = logging.getLogger(__name__)


def _resend_module() -> Any | None:
    try:
        import resend
    except ImportError:
        logger.warning("resend package not installed; email send is a no-op")
        return None
    return resend


def from_address() -> str:
    return (os.getenv("SWIMRESULTS_FROM_EMAIL") or "").strip()


def is_configured() -> bool:
    return bool((os.getenv("RESEND_API_KEY") or "").strip() and from_address())


def send_email(*, to: str, subject: str, html: str, text: str | None = None) -> bool:
    api_key = (os.getenv("RESEND_API_KEY") or "").strip()
    if not api_key:
        logger.warning("RESEND_API_KEY not set; skipping email to %s", to)
        return False
    sender = from_address()
    if not sender:
        logger.warning("SWIMRESULTS_FROM_EMAIL not set; skipping transactional email")
        return False
    resend = _resend_module()
    if resend is None:
        return False
    resend.api_key = api_key
    payload: dict[str, Any] = {
        "from": sender,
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


def _email_document(
    *,
    eyebrow: str,
    title: str,
    intro: str,
    action_label: str,
    action_url: str,
    detail: str,
) -> str:
    safe_eyebrow = escape(eyebrow)
    safe_title = escape(title)
    safe_intro = escape(intro)
    safe_action_label = escape(action_label)
    safe_action_url = escape(action_url, quote=True)
    safe_detail = escape(detail)
    return f"""<!doctype html>
<html lang="en">
  <body style="margin:0;background:#f3f0e9;color:#27241f;font-family:Arial,Helvetica,sans-serif;">
    <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="background:#f3f0e9;padding:32px 16px;">
      <tr>
        <td align="center">
          <table role="presentation" width="100%" cellspacing="0" cellpadding="0" style="max-width:560px;background:#fffdfa;border:1px solid #d6d0c5;border-radius:8px;overflow:hidden;">
            <tr>
              <td style="border-top:4px solid #ad4728;padding:30px 32px 12px;">
                <div style="font-size:11px;font-weight:700;letter-spacing:.12em;text-transform:uppercase;color:#ad4728;">{safe_eyebrow}</div>
                <h1 style="margin:10px 0 0;font-family:Georgia,'Times New Roman',serif;font-size:30px;line-height:1.12;font-weight:400;color:#27241f;">{safe_title}</h1>
              </td>
            </tr>
            <tr>
              <td style="padding:12px 32px 32px;">
                <p style="margin:0 0 22px;font-size:16px;line-height:1.55;color:#4f4a42;">{safe_intro}</p>
                <table role="presentation" cellspacing="0" cellpadding="0">
                  <tr>
                    <td style="border-radius:4px;background:#ad4728;">
                      <a href="{safe_action_url}" style="display:inline-block;padding:12px 18px;font-size:14px;font-weight:700;color:#fffdfa;text-decoration:none;">{safe_action_label}</a>
                    </td>
                  </tr>
                </table>
                <p style="margin:24px 0 0;font-size:13px;line-height:1.5;color:#746d63;">{safe_detail}</p>
                <p style="margin:18px 0 0;padding-top:18px;border-top:1px solid #e3ded5;font-size:12px;line-height:1.5;color:#8a8277;">If the button does not work, copy this address into your browser:<br><a href="{safe_action_url}" style="color:#8f351c;word-break:break-all;">{safe_action_url}</a></p>
              </td>
            </tr>
          </table>
          <p style="margin:14px 0 0;font-size:11px;color:#8a8277;">Swim Results · Secure club access</p>
        </td>
      </tr>
    </table>
  </body>
</html>"""


def send_verification_email(*, to: str, club_name: str, verify_url: str) -> bool:
    subject = f"Verify your email for {club_name}"
    html = _email_document(
        eyebrow=club_name,
        title="Confirm your email",
        intro="Finish setting up your coach account by confirming this email address.",
        action_label="Verify email",
        action_url=verify_url,
        detail=(
            "The link expires in 24 hours. After verification, you can sign in with read-only "
            "access while a club administrator reviews your request. If you did not sign up, "
            "you can safely ignore this message."
        ),
    )
    text = (
        f"You signed up for a coach account at {club_name}.\n\n"
        f"Verify this email by visiting: {verify_url}\n\n"
        f"After verifying, you'll have read-only access until an administrator "
        f"grants full access. If you didn't request this, ignore this email."
    )
    return send_email(to=to, subject=subject, html=html, text=text)


def send_password_reset_email(*, to: str, club_name: str, reset_url: str) -> bool:
    subject = f"Reset your {club_name} password"
    html = _email_document(
        eyebrow=club_name,
        title="Reset your password",
        intro="We received a request to choose a new password for your coach account.",
        action_label="Choose a new password",
        action_url=reset_url,
        detail=(
            "This one-time link expires in 1 hour. If you did not request a password reset, "
            "you can ignore this message and your password will stay the same."
        ),
    )
    text = (
        f"A password reset was requested for your coach account at {club_name}.\n\n"
        f"Choose a new password: {reset_url}\n\n"
        "This one-time link expires in 1 hour. If you did not request this, ignore this "
        "message and your password will stay the same."
    )
    return send_email(to=to, subject=subject, html=html, text=text)


def send_invitation_email(*, to: str, club_name: str, invite_url: str) -> bool:
    detail = "This one-time invitation expires in seven days and creates a coach account with full club access. It is only valid for this email address. If you did not expect it, ignore this message."
    return send_email(
        to=to,
        subject=f"You’re invited to {club_name}",
        html=_email_document(eyebrow=club_name, title="Join your club", intro=f"An administrator invited you to {club_name}. Choose a password to create your coach account.", action_label="Create account", action_url=invite_url, detail=detail),
        text=f"An administrator invited you to {club_name}.\n\nCreate your account: {invite_url}\n\n{detail}",
    )


def send_email_change_email(*, to: str, club_name: str, confirm_url: str) -> bool:
    html = _email_document(
        eyebrow=club_name, title="Confirm your new email",
        intro="Confirm this address to update the email used to sign in to your account.",
        action_label="Confirm new email", action_url=confirm_url,
        detail="This link expires in 24 hours. Your current email keeps working until you confirm. If you did not request this change, ignore this message.",
    )
    return send_email(to=to, subject=f"Confirm your new email for {club_name}", html=html,
                      text=f"Confirm your new sign-in email: {confirm_url}\n\nThis link expires in 24 hours. If you did not request this change, ignore this message.")
