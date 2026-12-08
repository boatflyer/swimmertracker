import json
import re
from contextlib import closing
from datetime import UTC, datetime

import pytest

from swimresults.access.repository import revoke_share_link
from swimresults.platform import request_limits
from swimresults.platform.database import connect_results_db
from tests.test_admin_activity import owner_client
from tests.test_cleanup_workflows import populated


@pytest.mark.parametrize(("path", "category"), [
    ("/config/%2eENV1", "environment"),
    ("/src/.env.development.example", "environment"),
    ("/aws.env.json", "environment"),
    ("/folder%5c.GIT%5cHEAD", "version_control"),
    ("/.docker/config.json", "container"),
    ("/build/.Dockerfile.prod", "container"),
    ("/gcp-credentials.json", "credentials"),
    ("/" + "sample-credentials-" * 500 + "notes.txtx", None),
    ("/.ssh/id_dsa", "keys"),
    ("/terraform.tfvars.json", "keys"),
    ("/backups/database.sql.zip", "backup"),
    ("/wp-includes/css/buttons.css", "platform"),
    ("/wp-config.txt", "platform"),
    ("/wp-config.php.save", "backup"),
    ("/media/system/js/core.js", "platform"),
    ("/xmlrpc.php", "platform"),
    ("/robots.txt", None),
    ("/static/lib.js", None),
    ("/demo/assets/01234567890123456789/results/faqs.json", None),
    ("/club/fmc/upload/review/meet.zip", None),
    ("/club/fmc/upload/review/wp-meet.hy3", None),
    ("/club/fmc/branding/logo", None),
])
def test_scanner_categories(path, category):
    assert request_limits.scanner_category(path) == category


def test_scanner_cooldown_escalates_without_blocking_normal_requests(populated, monkeypatch):
    fixture, app, _ = populated
    now = 1000
    monkeypatch.setattr(request_limits, "monotonic", lambda: now)
    client = app.test_client()
    ip = {"REMOTE_ADDR": "198.51.100.41"}
    alternate_ip = {"REMOTE_ADDR": "198.51.100.42"}
    paths = ("/config/.env1", "/static/.git/HEAD", "/.docker/config.json")

    def breach(seconds):
        for attempt in range(30):
            assert client.get(paths[attempt % len(paths)], environ_overrides=ip).status_code == 404
        response = client.get("/private-dump.sql", environ_overrides=ip)
        assert response.status_code == 429
        assert response.headers["Retry-After"] == str(seconds)
        assert "no-store" in response.headers["Cache-Control"]

    for duration in (300, 1800, 7200, 7200):
        breach(duration)
        assert client.get("/", environ_overrides=ip).status_code == 200
        assert client.get("/login", environ_overrides=ip).status_code == 200
        assert client.get("/.env1", environ_overrides=alternate_ip).status_code == 404
        now += duration - 1
        blocked = client.get("/static/.git/HEAD", environ_overrides=ip)
        assert blocked.status_code == 429
        assert blocked.headers["Retry-After"] == "1"
        now += 1
    now += 86400 - 7200
    breach(300)

    with closing(connect_results_db(fixture.db_path)) as connection:
        rows = connection.execute(
            """SELECT action, status_code, path, metadata_json FROM audit_logs
               WHERE ip_address=? AND category='request_security' ORDER BY audit_log_id""",
            (ip["REMOTE_ADDR"],),
        ).fetchall()
    assert len(rows) == 5 * 31
    assert all(row["path"] is None for row in rows)
    assert [json.loads(row["metadata_json"]) for row in rows if row["status_code"] == 429] == [
        {"probe_category": "backup"}
    ] * 5


def test_scan_window_drops_old_probes_at_five_minutes(populated, monkeypatch):
    _, app, _ = populated
    now = 1000
    monkeypatch.setattr(request_limits, "monotonic", lambda: now)
    client = app.test_client()

    assert client.get("/.env1").status_code == 404
    now += 299
    for _ in range(29):
        assert client.get("/.env1").status_code == 404
    now += 1
    assert client.get("/.ENV.dev").status_code == 404
    assert client.get("/.dockerfile").headers["Retry-After"] == "300"


def test_public_files_and_account_entry_stay_available_after_page_limit(populated, monkeypatch):
    fixture, app, _ = populated
    monkeypatch.setitem(request_limits._PAGE_LIMITS, "anonymous", 2)
    monkeypatch.setitem(request_limits._PAGE_LIMITS, "asset", 2)
    client = app.test_client()
    public_ip = {"REMOTE_ADDR": "198.51.100.43"}

    assert client.get("/", environ_overrides=public_ip).status_code == 200
    assert client.get("/missing-route", environ_overrides=public_ip).status_code == 404
    limited = client.get("/club/fmc/api/v1/unknown", environ_overrides=public_ip)
    assert limited.status_code == 429
    assert limited.json["error"]["code"] == "rate_limited"
    assert limited.json["meta"]["request_id"] == limited.headers["X-Request-ID"]
    assert 1 <= int(limited.headers["Retry-After"]) <= 60
    assert client.get("/health", environ_overrides=public_ip).status_code == 429
    for _ in range(3):
        assert client.get("/health").status_code == 200

    assert client.get("/static/lib.js", environ_overrides=public_ip).status_code == 200
    assert client.get("/robots.txt", environ_overrides=public_ip).status_code == 200
    assert client.head("/static/lib.js", environ_overrides=public_ip).status_code == 429
    for path in ("/login", "/admin/login", "/signup", "/forgot-password"):
        assert client.get(path, environ_overrides=public_ip).status_code == 200
    assert client.head("/login", environ_overrides=public_ip).status_code == 200
    for _ in range(10):
        assert client.post("/login", environ_overrides=public_ip).status_code != 429
    assert client.post("/login", environ_overrides=public_ip).status_code == 429
    with closing(connect_results_db(fixture.db_path)) as connection:
        rows = connection.execute(
            """SELECT path FROM audit_logs WHERE action='security.rate_limited' AND ip_address=?
               ORDER BY audit_log_id""",
            (public_ip["REMOTE_ADDR"],),
        ).fetchall()
    assert [row["path"] for row in rows] == [None, "/static/<path:filename>", "/login"]


def test_verified_accounts_and_family_links_use_their_own_budgets(populated, monkeypatch):
    fixture, app, coach = populated
    owner = owner_client(fixture, app)
    csrf = fixture._csrf_token(coach, "/club/fmc/share-links")
    created = coach.post("/club/fmc/share-links", data={
        "csrf_token": csrf, "label": "Quota test", "expires_hours": "24",
        "share_scope": "spreadsheet_all", "allowed_season_id": "29",
    }, follow_redirects=True)
    path = re.search(r"/club/fmc/share/access/[A-Za-z0-9_-]+", created.text).group(0)
    parent = app.test_client()
    assert parent.get(path).status_code == 302
    with parent.session_transaction() as parent_session:
        share_link_id = parent_session["share_link_id"]
    (limiter,) = app.extensions["limiter"]
    limiter.reset()

    first_ip = {"REMOTE_ADDR": "198.51.100.44"}
    second_ip = {"REMOTE_ADDR": "198.51.100.45"}
    monkeypatch.setitem(request_limits._PAGE_LIMITS, "anonymous", 1)
    monkeypatch.setitem(request_limits._PAGE_LIMITS, "account", 2)
    monkeypatch.setitem(request_limits._PAGE_LIMITS, "family", 2)

    anonymous = app.test_client()
    assert anonymous.get("/", environ_overrides=first_ip).status_code == 200
    assert anonymous.get("/", environ_overrides=first_ip).status_code == 429
    assert owner.get("/admin/diagnostics/metrics", environ_overrides=first_ip).status_code == 200
    assert owner.get("/admin/diagnostics/metrics", environ_overrides=second_ip).status_code == 200
    assert owner.get("/admin/diagnostics/metrics", environ_overrides=first_ip).status_code == 429
    assert coach.get("/club/fmc/share-links", environ_overrides=first_ip).status_code == 200

    group_sheet = "/club/fmc/team-results/group-sheet"
    for _ in range(2):
        assert parent.get(group_sheet, environ_overrides=first_ip).status_code == 200
    assert parent.get(group_sheet, environ_overrides=first_ip).status_code == 429
    assert parent.get(group_sheet, environ_overrides=second_ip).status_code == 200
    with closing(connect_results_db(fixture.db_path, club_slug="fmc")) as connection:
        revoke_share_link(connection, share_link_id, revoked_at=datetime.now(UTC).isoformat())
    assert parent.get(group_sheet, environ_overrides=second_ip).status_code == 302
    assert parent.get(group_sheet, environ_overrides=second_ip).status_code == 429
