from __future__ import annotations

import re
from collections import OrderedDict, deque
from dataclasses import dataclass
from math import ceil
from threading import Lock
from time import monotonic, time
from typing import TYPE_CHECKING
from urllib.parse import unquote

from flask import Response, g, request

from swimresults.shared.web_security import request_client_ip

if TYPE_CHECKING:
    from flask_limiter import Limiter


_PAGE_LIMITS = {"anonymous": 90, "family": 240, "account": 360, "asset": 1200}
_ENTRY_PAGES = {
    "admin_login", "entry_recovery", "entry_signup", "forgot_password",
    "legacy_club_login", "login", "reset_password", "signup",
}
_ENTRY_POSTS = {"admin_login", "forgot_password", "login", "reset_password", "signup"}
_PUBLIC_FILES = {"branding_logo", "robots_txt", "static"}
_LOOPBACK = {"127.0.0.1", "::1"}
_SCANNER_LIMIT = 30
_SCANNER_WINDOW = 300
_COOLDOWNS = (300, 1800, 7200)
_STRIKE_RESET = 86400
_MAX_TRACKED_IPS = 16384
_SCANNER_PATH = re.compile(
    r"(?:^|/)(?:"
    r"(?P<environment>\.env[0-9]*(?:[._-][^/]*)?|[^/]+\.env(?:\.[^/]*)?"
    r"|(?:\.envrc|parseable-env-secret|aws\.env\.json))"
    r"|(?P<version_control>\.(?:git(?:ignore|modules|attributes|config)?|svn|hg|bzr))"
    r"|(?P<container>\.docker|\.?dockerfile(?:[._-][^/]*)?"
    r"|(?:docker-)?compose(?:[._-][^/]+)?\.ya?ml|\.dockerignore)"
    r"|(?P<keys>\.(?:aws|ssh|kube|gnupg|terraform)|id_(?:rsa|dsa|ecdsa|ed25519)"
    r"|[^/]+\.(?:pem|key|p12|pfx|tfstate|tfvars)(?:\.(?:json|backup))?)"
    r"|(?P<credentials>\.(?:netrc|npmrc|pypirc|htaccess|htpasswd|vscode|idea|ds_store)"
    r"|_netrc|web\.config|buildspec\.ya?ml|google-services\.json"
    r"|(?=[a-z0-9_.-]+\.(?:json|ya?ml|ini|env|xml|php|txt|ts|inc|bak|properties)(?=/|$))"
    r"(?:[a-z0-9_-]*[-_])?(?:credentials?|secrets?)[a-z0-9_.-]*"
    r"|(?:aws[_-][a-z0-9_-]+|[a-z0-9_-]+[-_]config|config(?:[._-][a-z0-9_.-]+)?"
    r"|configuration|settings)\.(?:json|ya?ml|ini|xml|php|properties|rb|ts|inc)"
    r"|gatsby-config\.js)"
    r"|(?P<backup>[^/]+\.(?:sql(?:ite3?)?|db|dump|bak|backup|old|orig|save|swp)"
    r"(?:\.(?:gz|zip|bz2|xz|zst))?"
    r"|(?:backup|database|db|dump|site|www|wwwroot|public_html)[a-z0-9_-]*"
    r"(?:\.tar)?\.(?:zip|tgz|tar|gz|7z|rar))"
    r"|(?P<platform>wp-(?:admin|content|includes|json|config(?:\.txt)?)"
    r"|phpmyadmin|adminer|server-status|server-info"
    r"|cgi-bin|owa|autodiscover|actuator|trace\.axd"
    r"|[^/]+\.(?:php[0-9]?|phtml|aspx?|jsp)|media/system|administrator))"
    r"(?=/|$)",
    re.ASCII,
)


def scanner_category(path: str) -> str | None:
    normalized = unquote(path).replace("\\", "/").casefold()
    match = _SCANNER_PATH.search(normalized)
    return match.lastgroup if match else None


@dataclass(frozen=True)
class _Strike:
    occurred_at: float
    number: int
    blocked_until: float


class RequestLimits:
    def __init__(self, limiter: Limiter) -> None:
        self._limiter = limiter
        self._scanner_lock = Lock()
        self._windows: OrderedDict[str, deque[float]] = OrderedDict()
        self._strikes: OrderedDict[str, _Strike] = OrderedDict()

    def check_scanner(self) -> Response | None:
        category = scanner_category(request.path)
        if category is None:
            return None
        g.scanner_category = category
        if not self._limiter.enabled:
            return None
        retry_after = self._check_probe(request_client_ip())
        return _rejection(retry_after) if retry_after else None

    def _check_probe(self, ip: str) -> int:
        with self._scanner_lock:
            now = monotonic()
            window_start = now - _SCANNER_WINDOW
            while self._windows and next(iter(self._windows.values()))[-1] <= window_start:
                self._windows.popitem(last=False)
            reset_before = now - _STRIKE_RESET
            while self._strikes and next(iter(self._strikes.values())).occurred_at <= reset_before:
                self._strikes.popitem(last=False)

            strike = self._strikes.get(ip)
            if strike and strike.blocked_until > now:
                g.rate_limit_already_reported = True
                return ceil(strike.blocked_until - now)

            window = self._windows.setdefault(ip, deque())
            while window and window[0] <= window_start:
                window.popleft()
            if len(window) < _SCANNER_LIMIT:
                window.append(now)
                self._windows.move_to_end(ip)
                if len(self._windows) > _MAX_TRACKED_IPS:
                    self._windows.popitem(last=False)
                return 0

            del self._windows[ip]
            level = min(strike.number + 1, len(_COOLDOWNS) - 1) if strike else 0
            cooldown = _COOLDOWNS[level]
            self._strikes[ip] = _Strike(now, level, now + cooldown)
            self._strikes.move_to_end(ip)
            if len(self._strikes) > _MAX_TRACKED_IPS:
                self._strikes.popitem(last=False)
            return cooldown

    def check_request(self) -> Response | None:
        if not self._limiter.enabled or g.get("scanner_category"):
            return None
        endpoint = request.endpoint
        ip = request_client_ip()
        read = request.method in {"GET", "HEAD"}
        if (
            (read and endpoint in _ENTRY_PAGES)
            or (request.method == "POST" and endpoint in _ENTRY_POSTS)
            or (read and endpoint == "health" and request.remote_addr in _LOOPBACK and ip in _LOOPBACK)
        ):
            return None
        demo_asset = endpoint == "demo" and request.path.startswith("/demo/assets/")
        if read and (endpoint in _PUBLIC_FILES or demo_asset):
            bucket, identity = "asset", ip
        elif (link_id := g.get("verified_rate_limit_link")) is not None:
            bucket, identity = "family", f"{link_id}:{ip}"
        elif (account := g.get("verified_rate_limit_account")) is not None:
            bucket, identity = "account", account
        else:
            bucket, identity = "anonymous", ip

        storage = self._limiter.storage
        key = f"swimresults:requests:{bucket}:{identity}"
        limit = _PAGE_LIMITS[bucket]
        count = storage.incr(key, expiry=60)
        if count <= limit:
            return None
        g.rate_limit_already_reported = count > limit + 1
        return _rejection(max(1, ceil(storage.get_expiry(key) - time())))


def _rejection(retry_after: int) -> Response:
    return Response(
        "Too many requests. Wait and try again.",
        status=429,
        mimetype="text/plain",
        headers={"Retry-After": str(retry_after), "Cache-Control": "no-store"},
    )
