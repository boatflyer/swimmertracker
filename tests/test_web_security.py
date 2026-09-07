from __future__ import annotations

import os
from unittest.mock import patch

from flask import Flask

from swimresults.admin.audit.service import configure_audit_defaults
from swimresults.shared.web_security import get_or_create_csrf_token, is_valid_csrf_request, request_client_ip, safe_request_path


def _app() -> Flask:
    app = Flask(__name__)
    app.secret_key = "test-secret"

    @app.get("/token")
    def token() -> str:
        return get_or_create_csrf_token()

    @app.post("/check")
    def check() -> tuple[str, int]:
        return ("ok", 200) if is_valid_csrf_request() else ("invalid", 400)

    @app.get("/ip")
    def ip() -> str:
        return request_client_ip()

    @app.get("/share/access/<token>")
    def share_access(token: str) -> str:
        return safe_request_path()

    @app.errorhandler(404)
    def not_found(_error: object) -> tuple[str, int]:
        return safe_request_path(), 404

    return app


def test_csrf_accepts_form_header_and_json_tokens() -> None:
    client = _app().test_client()
    token = client.get("/token").data.decode()
    assert client.post("/check", data={"csrf_token": token}).status_code == 200
    assert client.post("/check", headers={"X-CSRF-Token": token}).status_code == 200
    assert client.post("/check", json={"csrf_token": token}).status_code == 200
    assert client.post("/check").status_code == 400
    assert client.post("/check", json=["unexpected"]).status_code == 400
    assert client.post("/check", json="unexpected").status_code == 400


def test_client_ip_only_trusts_forwarded_header_when_enabled() -> None:
    app = _app()
    client = app.test_client()
    headers = {"X-Forwarded-For": "203.0.113.9, 198.51.100.10"}
    assert client.get("/ip", headers=headers).data == b"127.0.0.1"
    app.config["TRUST_PROXY_HEADERS"] = "1"
    assert client.get("/ip", headers=headers).data == b"198.51.100.10"


def test_proxy_environment_overrides_a_stale_flask_setting() -> None:
    app = _app()
    app.config["TRUST_PROXY_HEADERS"] = "0"
    with patch.dict(os.environ, {"SWIMRESULTS_TRUST_PROXY_HEADERS": "1"}):
        configure_audit_defaults(app)
        response = app.test_client().get(
            "/ip",
            headers={"X-Forwarded-For": "203.0.113.9, 198.51.100.25"},
        )

    assert app.config["TRUST_PROXY_HEADERS"] == "1"
    assert response.data == b"198.51.100.25"


def test_safe_request_path_redacts_bearer_tokens() -> None:
    raw_token = "secret-parent-token"
    client = _app().test_client()
    response = client.get(f"/share/access/{raw_token}")
    unmatched = client.get(f"/share/access/{raw_token}/unexpected")

    assert response.data == b"/share/access/<token>"
    assert raw_token.encode() not in response.data
    assert unmatched.data == b"/share/access/<token>/unexpected"
    assert raw_token.encode() not in unmatched.data
