from __future__ import annotations

from ipaddress import ip_address
import re

from werkzeug.wrappers import Response

from swimresults.shared.web_security import HSTS_POLICY


LOOPBACK_ADDRESSES = {"127.0.0.1", "::1"}


class CloudflareOrigin:
    def __init__(self, app, canonical_host: str):
        canonical_host = canonical_host.lower()
        if not re.fullmatch(r"[a-z0-9-]+(?:\.[a-z0-9-]+)+", canonical_host):
            raise ValueError("SWIMRESULTS_CLOUDFLARE_HOST must be a hostname without a port.")
        self.app = app
        self.canonical_host = canonical_host
        self.apex_host = canonical_host.removeprefix("www.")

    def __call__(self, environ, start_response):
        if environ["REMOTE_ADDR"] not in LOOPBACK_ADDRESSES:
            return Response("Forbidden", status=403)(environ, start_response)

        hostname = environ.get("HTTP_HOST", "").lower()
        host, _, port = hostname.rpartition(":")
        if port.isdecimal() and host:
            hostname = host
        if (
            hostname in {"localhost", "127.0.0.1", "[::1]"}
            and environ["PATH_INFO"] == "/health"
            and environ["REQUEST_METHOD"] in {"GET", "HEAD"}
        ):
            return self.app(environ, start_response)
        if hostname not in {self.canonical_host, self.apex_host}:
            return Response("Unexpected host", status=421)(environ, start_response)

        connecting_ip = environ.get("HTTP_CF_CONNECTING_IP", "")
        try:
            visitor_ip = ip_address(connecting_ip)
            if "%" in connecting_ip:
                raise ValueError
        except ValueError:
            return Response("Forbidden", status=403)(environ, start_response)

        if hostname != self.canonical_host:
            target = environ["REQUEST_URI"]
            if not target.startswith("/"):
                return Response("Invalid request target", status=400)(environ, start_response)
            return Response(status=308, headers={
                "Location": f"https://{self.canonical_host}{target}",
                "Strict-Transport-Security": HSTS_POLICY,
            })(environ, start_response)

        environ["HTTP_HOST"] = self.canonical_host
        environ["REMOTE_ADDR"] = str(visitor_ip)
        environ["wsgi.url_scheme"] = "https"
        return self.app(environ, start_response)
