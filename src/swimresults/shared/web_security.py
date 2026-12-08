from __future__ import annotations

import ipaddress
import os
import re
import secrets
from collections.abc import Mapping
from typing import Any

from flask import current_app, has_app_context, has_request_context, request, session


_TRUE_VALUES = {"1", "true", "yes"}
HSTS_POLICY = "max-age=31536000; includeSubDomains"
_SENSITIVE_PATH_PATTERN = re.compile(
    r"(/(?:share/access|verify-email|reset-password|confirm-email-change|invite)/)[^/]+"
)


def trust_proxy_headers_enabled(config: Mapping[str, Any] | None = None) -> bool:
    configured = config.get("TRUST_PROXY_HEADERS") if config is not None else None
    if configured is None and has_app_context():
        configured = current_app.config.get("TRUST_PROXY_HEADERS")
    return (
        str(configured or "").lower() in _TRUE_VALUES
        or str(os.getenv("SWIMRESULTS_TRUST_PROXY_HEADERS") or "").lower()
        in _TRUE_VALUES
    )


def get_or_create_csrf_token() -> str:
    token = session.get("csrf_token")
    if isinstance(token, str) and token:
        return token
    token = secrets.token_urlsafe(32)
    session["csrf_token"] = token
    return token


def is_valid_csrf_request(*, enabled: bool = True) -> bool:
    if not enabled:
        return True
    expected = session.get("csrf_token")
    payload = request_json_object() or {}
    provided = (
        request.form.get("csrf_token", "")
        or request.headers.get("X-CSRF-Token", "")
        or str(payload.get("csrf_token", ""))
    )
    return bool(
        isinstance(expected, str)
        and expected
        and provided
        and secrets.compare_digest(expected, provided)
    )


def request_json_object() -> dict[str, Any] | None:
    payload = request.get_json(silent=True)
    if payload is None:
        return None if request.is_json else {}
    return payload if isinstance(payload, dict) else None


def request_client_ip() -> str:
    if not has_request_context():
        return "unknown"
    if trust_proxy_headers_enabled():
        forwarded = request.headers.get("X-Forwarded-For", "")
        client = forwarded.rsplit(",", 1)[-1].strip()
        try:
            return str(ipaddress.ip_address(client))
        except ValueError:
            pass
    return str(request.remote_addr or "unknown")[:64]


def safe_request_path() -> str:
    if not has_request_context():
        return ""
    if request.url_rule is not None:
        route = request.url_rule.rule
        club_slug = request.environ.get("swimresults.club_slug")
        if club_slug:
            route = route.replace("<club_slug>", str(club_slug))
        return f"{request.script_root}{route}"[:1000]
    path = f"{request.script_root}{request.path or ''}"
    return _SENSITIVE_PATH_PATTERN.sub(r"\1<token>", path)[:1000]
