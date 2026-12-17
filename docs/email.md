# Transactional email

Swimresults sends coach signup verification, password-reset, club invitation, and account email-change messages through Resend. Runtime code lives in `src/swimresults/access/email.py`; auth token creation/consumption lives in `src/swimresults/access/`.

## Configuration

```bash
RESEND_API_KEY=<resend-api-key>
SWIMRESULTS_FROM_EMAIL=noreply@your-domain.example
```

In production these values normally live in `~/.config/swimresults.env`, read by the user systemd service. Verify the sender domain in Resend and publish the provider's SPF/DKIM records.

When `RESEND_API_KEY` is absent, email sending logs a warning and returns `False`; the application does not crash. When the Resend package/API call fails, the exception is logged and the send returns `False`. There is currently no queue, retry worker, webhook processing, or provider delivery webhook table. Invitations record send acceptance/failure; this is not delivery confirmation.

The public action URL is built from the current request host plus the club-specific route. Production must receive the correct HTTPS host/protocol through Caddy and the trusted loopback proxy configuration. A signup/reset initiated through localhost or an SSH-forwarded hostname produces a link for that host.

## Shared message layout

All messages include HTML and plain-text alternatives. The HTML uses inline CSS because email clients do not load the application's stylesheet and often strip modern layout rules. User-supplied club names and URLs are escaped before interpolation.

The layout contains:

- club name eyebrow;
- one clear heading and explanation;
- one primary action button;
- expiry/security guidance;
- a visible fallback URL.

## Verification flow

1. A coach submits `/club/<slug>/signup` with a configured club email domain and valid CSRF token.
2. The app creates an inactive account and a random 32-byte URL-safe token.
3. Only SHA-256 `token_hash` is stored in `coach_email_verifications`; expiry is 24 hours.
4. `send_verification_email()` sends `/club/<slug>/verify-email/<token>`.
5. Opening the link consumes a matching unexpired/unconsumed token bound to the club URL and marks `email_verified_at`.
6. The coach can then sign in read-only; the verified request appears in club management for approval.

Verification GETs are limited to 30/hour per resolved client IP. Invalid, expired, consumed, or wrong-club tokens render the styled failure page with HTTP 403.

Current subject/body intent:

- Subject: `Verify your email for <club>`.
- Explain that verification completes setup.
- Explain the 24-hour expiry.
- Explain that access remains read-only until a club administrator grants more permissions.
- Tell unintended recipients to ignore the message.

## Password-reset flow

1. A user opens Forgot password under the correct club URL.
2. The POST validates CSRF and always returns a generic received state for a syntactically valid email, preventing account enumeration.
3. Only active or email-verified accounts receive a message.
4. The app creates a random token, stores only its SHA-256 hash in `coach_password_resets`, and expires it after one hour. Older unused resets for that account are invalidated.
5. `send_password_reset_email()` sends `/club/<slug>/reset-password/<token>`.
6. GET validates the club-bound token; POST validates CSRF, password length/confirmation, and atomically changes the password while consuming outstanding resets.

Limits are 5 reset requests/hour and 20 reset-token GET/POST requests/hour per resolved client IP.

Current subject/body intent:

- Subject: `Reset your <club> password`.
- Explain that a reset was requested.
- Explain the one-hour, one-time expiry.
- Tell unintended recipients that ignoring the message leaves the password unchanged.

## Troubleshooting

1. Confirm the service received `RESEND_API_KEY` and `SWIMRESULTS_FROM_EMAIL`:

   ```bash
   systemctl --user show swimresults-web.service --property=EnvironmentFiles
   ```

   Do not print the API key into logs or a shared terminal transcript.

2. Inspect application logs:

   ```bash
   journalctl --user -u swimresults-web.service -n 100 --no-pager
   ```

3. Verify the From domain/status in Resend and inspect the provider delivery event.
4. Check spam/quarantine and whether the recipient server rejected SPF/DKIM/DMARC.
5. Verify the generated link uses the public HTTPS hostname and correct `/club/<slug>/...` path.
6. Confirm the account is on the same club as the request and is eligible for the requested flow.
7. Remember that a missing API key is a deliberate no-op: signup can be created even though no message was delivered.

## Testing and future changes

Integration tests patch the send boundary and exercise real token/database behavior; they do not call Resend. When changing email behavior, cover:

- club binding and generic anti-enumeration response;
- expiry and one-time consumption;
- failure/no-key behavior;
- HTML escaping and plain-text fallback where relevant;
- correct external club URL behind the intended proxy configuration.

If reliable delivery becomes required, add an explicit queued/outbox model with idempotency, retries, and observability rather than retrying inside the request handler.

## Club invitations

Manage → Coach accounts → Invite a coach sends `send_invitation_email()` with a **Create account** button and plain-text fallback to `/club/<slug>/invite/<token>`. The message states seven-day expiry, one-time use, the bound email, and full coach access upon signup. Managers can invite addresses outside the normal domain rules and cancel pending invitations. Opening a link does not consume it; CSRF-protected successful signup does. Raw tokens exist only for URL construction/email sending. Missing configuration or send failure marks the invitation Not sent and invalidates it; the administrator sees an error and can invite again.


## Account email changes

Signed-in users verify their current password before requesting a new address, independent of club signup domains. `send_email_change_email()` uses the shared HTML/text layout and Confirm new email button. The existing address stays active until confirmation. The hashed account/club-bound link expires after 24 hours; GET only previews it and CSRF-protected POST confirms. A newer request, cancellation, provider failure, or credential change invalidates older links. Failure leaves the email unchanged and offers retry. Confirmation retains all permissions and requires a new sign-in. Integration tests patch the send boundary and verify exact account rows, expiry, duplicates, failure, revocation, cancellation and reuse.
