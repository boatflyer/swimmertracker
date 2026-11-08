from datetime import UTC, datetime, timedelta
from io import BytesIO
import sqlite3
import re
from urllib.parse import urlsplit
from unittest.mock import patch

from bs4 import BeautifulSoup
from PIL import Image
import pytest
from werkzeug.security import check_password_hash

from tests import test_webapp as webapp_fixture
from tests._test_data import connect_test_db


from tests._query_helpers import response_data
from swimresults.runtime.factory import create_app
from swimresults.access.invitations.service import create_invitation, valid_invitation, accept_invitation
from swimresults.access.repository import create_coach_account
from swimresults.shared.invitations import invitation_status, InvitationStatus
from swimresults.shared.branding import ClubBranding, THEMES

def settings_connection(path):
    connection = connect_test_db(path)
    connection.row_factory = sqlite3.Row
    return connection


@pytest.fixture
def settings_app():
    fixture = webapp_fixture.WebAppTests(methodName="runTest")
    fixture.setUp()
    connection = settings_connection(fixture.db_path)
    connection.execute("UPDATE coach_accounts SET role = 'admin' WHERE club_slug = 'fmc'")
    connection.commit()
    connection.close()
    app = create_app(fixture.db_path)
    app.config["TESTING"] = True
    client = app.test_client()
    fixture._coach_login(client)
    yield fixture, app, client
    fixture.tearDown()


def csrf(client, path="/club/fmc/manage"):
    soup = BeautifulSoup(client.get(path).data, "html.parser")
    return soup.select_one('meta[name="swimresults-csrf-token"]')["content"]


def send_invite(client, email="outside@example.test", *, sent=True):
    token = csrf(client)
    with patch("swimresults.access.invitations.web.send_invitation_email", return_value=sent) as mail:
        response = client.post("/club/fmc/manage/invitations", data={"csrf_token": token, "email": email})
    assert response.status_code == 302
    return urlsplit(mail.call_args.kwargs["invite_url"]).path


def test_invited_signup_bypasses_domain_only_through_email_bound_link(settings_app):
    fixture, app, client = settings_app
    path = send_invite(client)
    outsider = app.test_client()
    assert outsider.get(path.replace("/fmc/", "/rise/")).status_code == 403
    normal = outsider.post("/club/fmc/signup", data={"csrf_token": csrf(outsider, "/club/fmc/signup"), "email": "outside@example.test", "password": "new password", "confirm_password": "new password"})
    assert b"domain" in normal.data.lower()
    assert outsider.post(path, data={"password": "new password", "confirm_password": "new password"}).status_code == 400
    token = csrf(outsider, path)
    forged = outsider.post(path, data={"csrf_token": token, "email": "other@example.test", "password": "new password", "confirm_password": "new password"})
    assert forged.status_code == 400
    response = outsider.post(path, data={"csrf_token": token, "email": "outside@example.test", "password": "new password", "confirm_password": "new password"})
    assert response.status_code == 302
    assert outsider.get(path).status_code == 403
    connection = settings_connection(fixture.db_path)
    account = connection.execute("SELECT * FROM coach_accounts WHERE email = 'outside@example.test'").fetchone()
    assert account["club_slug"] == "fmc"
    assert account["role"] == "coach"
    assert tuple(account[key] for key in ("is_active", "scope_can_view", "scope_can_share", "scope_can_upload", "scope_can_manage_meets")) == (1, 1, 1, 1, 1)
    assert account["email_verified_at"] == account["approved_at"] == account["created_at"]
    assert account["scope_gender"] == account["scope_age_group"] == ""
    assert check_password_hash(account["password_hash"], "new password")
    invitation = dict(connection.execute("SELECT * FROM coach_invitations").fetchone())
    assert invitation["accepted_at"] == account["approved_at"]
    assert invitation["token_hash"] != path.rsplit("/", 1)[-1]
    connection.close()
    with outsider.session_transaction() as session:
        assert session["auth_role"] == "coach" and session["tenant_slug"] == "fmc"
    assert outsider.get("/club/fmc/upload/").status_code == 200
    assert outsider.get("/club/fmc/manage").status_code == 403


def test_cancel_delivery_failure_and_duplicate_invitation(settings_app):
    fixture, app, client = settings_app
    path = send_invite(client)
    with patch("swimresults.access.invitations.web.send_invitation_email") as mail:
        client.post("/club/fmc/manage/invitations", data={"csrf_token": csrf(client), "email": "outside@example.test"})
        mail.assert_not_called()
    connection = settings_connection(fixture.db_path)
    invitation_id = connection.execute("SELECT invitation_id FROM coach_invitations").fetchone()[0]
    connection.close()
    cancel = f"/club/fmc/manage/invitations/{invitation_id}/cancel"
    assert client.post(cancel).status_code == 400
    assert client.post(cancel.replace("/fmc/", "/rise/"), data={"csrf_token": csrf(client)}).status_code == 403
    assert client.post(cancel, data={"csrf_token": csrf(client)}).status_code == 302
    assert app.test_client().get(path).status_code == 403
    failed = send_invite(client, "failed@example.test", sent=False)
    assert app.test_client().get(failed).status_code == 403
    connection = settings_connection(fixture.db_path)
    rows = [dict(row) for row in connection.execute("SELECT * FROM coach_invitations ORDER BY email")]
    assert {invitation_status(row) for row in rows} == {InvitationStatus.CANCELLED, InvitationStatus.FAILED}
    assert connection.execute("SELECT COUNT(*) FROM coach_accounts WHERE email LIKE '%@example.test'").fetchone()[0] == 0
    connection.close()


def test_invite_permissions_and_bare_paths_fail_closed(settings_app):
    fixture, app, client = settings_app
    assert client.post("/manage/invitations", data={"email": "outside@example.test"}).status_code == 404
    connection = settings_connection(fixture.db_path)
    connection.execute("UPDATE coach_accounts SET role = 'coach' WHERE club_slug = 'fmc'")
    connection.commit()
    connection.close()
    with patch("swimresults.access.invitations.web.send_invitation_email") as mail:
        assert client.post("/club/fmc/manage/invitations", data={"csrf_token": csrf(client, "/club/fmc/")}).status_code == 403
        mail.assert_not_called()


@pytest.mark.parametrize("offset,valid", [(-1, True), (0, False), (1, False)])
def test_invitation_exact_expiry_boundary(settings_app, offset, valid):
    fixture, _, _ = settings_app
    connection = settings_connection(fixture.db_path)
    start = datetime(2026, 10, 11, tzinfo=UTC)
    row, token = create_invitation(connection, email="boundary@example.test", created_by="admin", now=start)
    instant = start + timedelta(days=7, microseconds=offset)
    if valid:
        assert valid_invitation(connection, token, now=instant)["invitation_id"] == row["invitation_id"]
    else:
        with pytest.raises(ValueError):
            accept_invitation(connection, token, password="password123", confirm_password="password123", now=instant)
        assert connection.execute("SELECT COUNT(*) FROM coach_accounts WHERE email = 'boundary@example.test'").fetchone()[0] == 0
    connection.close()


def test_invite_cannot_promote_an_account_created_by_ordinary_signup(settings_app):
    fixture, _, _ = settings_app
    connection = settings_connection(fixture.db_path)
    _, token = create_invitation(connection, email="existing@example.test", created_by="admin")
    create_coach_account(connection, email="existing@example.test", club_slug="fmc", password_hash="original", created_at=datetime.now(UTC).isoformat())
    with pytest.raises(ValueError, match="already has an account"):
        accept_invitation(connection, token, password="password123", confirm_password="password123")
    account = connection.execute("SELECT is_active, password_hash, email_verified_at FROM coach_accounts WHERE email = 'existing@example.test'").fetchone()
    assert tuple(account) == (0, "original", None)
    assert valid_invitation(connection, token)
    connection.close()


def brand_form(client, **values):
    return {"csrf_token": csrf(client), "revision": "0", "display_name": "Club Renamed", "short_name": "Club", "theme_key": "ocean", **values}


@pytest.mark.parametrize("image_format", ["PNG", "JPEG", "WEBP"])
def test_branding_logo_theme_tenant_isolation_revision_and_reset(settings_app, image_format):
    fixture, _, client = settings_app
    image = BytesIO()
    Image.new("RGB", (512, 200), "blue").save(image, format=image_format)
    image.seek(0)
    assert client.post("/club/fmc/manage/branding", data=brand_form(client, logo=(image, f"logo.{image_format.lower()}"))).status_code == 302
    page = client.get("/club/fmc/manage?section=branding")
    assert b'content="Club Renamed"' in page.data and b'content="Club"' in page.data
    assert b'/club/fmc/branding/logo?v=1' in page.data
    logo = client.get("/club/fmc/branding/logo")
    assert logo.mimetype == "image/png"
    with Image.open(BytesIO(logo.data)) as normalized:
        assert normalized.format == "PNG"
        assert normalized.mode == "RGBA"
        assert normalized.size == (256, 100)
        assert normalized.getpixel((128, 50))[3] == 255
        assert not normalized.getexif()
    assert client.get("/club/rise/branding/logo").status_code == 404
    assert client.get("/club/fmc/branding/logo", headers={"If-None-Match": logo.headers["ETag"]}).status_code == 304
    client.post("/club/fmc/manage/branding", data=brand_form(client, display_name="Stale"))
    connection = settings_connection(fixture.db_path)
    assert connection.execute("SELECT display_name FROM clubs WHERE slug = 'fmc'").fetchone()[0] == "Club Renamed"
    assert connection.execute("SELECT COUNT(*) FROM club_branding").fetchone()[0] == 1
    connection.close()
    client.post("/club/fmc/manage/branding/reset", data={"csrf_token": csrf(client), "revision": "1"})
    page = client.get("/club/fmc/manage?section=branding")
    assert b'content="FMC"' in page.data and b'content="Club Renamed"' in page.data
    assert client.get("/club/fmc/branding/logo").status_code == 404


def test_branding_rejects_forged_color_invalid_upload_and_missing_csrf(settings_app):
    fixture, _, client = settings_app
    assert client.post("/club/fmc/manage/branding", data={}).status_code == 400
    for values in ({"theme_key": "#fff;display:none"}, {"logo": (BytesIO(b"not an image"), "fake.png")}, {"logo": (BytesIO(b"x" * (1024 * 1024 + 1)), "large.png")}):
        client.post("/club/fmc/manage/branding", data=brand_form(client, **values))
    connection = settings_connection(fixture.db_path)
    assert connection.execute("SELECT COUNT(*) FROM branding_settings").fetchone()[0] == 0
    connection.close()


@pytest.mark.parametrize("image_format,size,pixel_limit", [
    ("GIF", (16, 16), None),
    ("PNG", (2049, 1), None),
    ("PNG", (16, 16), 200),
    ("PNG", (16, 16), 100),
])
def test_branding_rejects_unsupported_dimensions_and_decompression_bombs(settings_app, monkeypatch, image_format, size, pixel_limit):
    _, _, client = settings_app
    image = BytesIO()
    Image.new("RGB", size, "blue").save(image, format=image_format)
    image.seek(0)
    if pixel_limit is not None:
        monkeypatch.setattr(Image, "MAX_IMAGE_PIXELS", pixel_limit)
    response = client.post("/club/fmc/manage/branding", data=brand_form(client, logo=(image, "logo.png")))
    assert response.status_code == 302
    assert client.get("/club/fmc/branding/logo").status_code == 404
    page = client.get("/club/fmc/manage?section=branding")
    assert b'content="Club Renamed"' not in page.data


def test_preset_themes_remain_readable_on_all_surfaces():
    def relative_luminance(rgb):
        linear = [channel / 255 / 12.92 if channel / 255 <= .04045 else ((channel / 255 + .055) / 1.055) ** 2.4 for channel in rgb]
        return sum(value * weight for value, weight in zip(linear, (.2126, .7152, .0722)))

    for theme in THEMES:
        colors = (theme.accent, "#16140f", "#3d3a32", "#6b675c")
        for surface in (theme.paper, theme.raised, theme.surface, theme.soft):
            rgb = lambda color: [int(color[i:i + 2], 16) for i in (1, 3, 5)]
            for color in colors:
                assert (relative_luminance(rgb(surface)) + .05) / (relative_luminance(rgb(color)) + .05) >= 4.5, (theme.key, surface, color)
        assert theme.css_variables() == ClubBranding("Club", "Club", theme.key).css_variables()


def test_family_preview_enforces_live_scope_readonly_and_return_preserves_identity(settings_app):
    fixture, _, client = settings_app
    response = client.post("/club/fmc/share-links", data={"csrf_token": csrf(client, "/club/fmc/share-links"), "label": "Girls", "share_scope": "results_page", "allowed_gender": "F"}, follow_redirects=True)
    path = re.search(rb"/club/fmc/share/access/[A-Za-z0-9_-]+", response.data)[0].decode()
    with client.session_transaction() as session:
        coach_id = session["coach_account_id"]
    preview = client.get(path, follow_redirects=True)
    assert b'Return to coach' in preview.data
    assert b'>Log out<' not in preview.data and b'>End Session<' not in preview.data
    data = response_data(client.get("/club/fmc/api/v1/athletes?gender=M"))
    assert {item["name"] for item in data["swimmers"]} == {"Alice Example"}
    assert client.get("/club/fmc/api/v1/reports/dashboard").status_code == 403
    assert client.get("/club/fmc/manage").status_code == 403
    assert client.post("/club/fmc/manage/invitations", data={"csrf_token": csrf(client, "/club/fmc/")}).status_code == 403
    assert client.get("/club/rise/api/v1/athletes").status_code == 403
    assert client.post("/club/fmc/share/preview/return").status_code == 400
    connection = settings_connection(fixture.db_path)
    row = connection.execute("SELECT share_link_id, last_used_at FROM share_links").fetchone()
    assert row["last_used_at"] is None
    connection.execute("UPDATE share_links SET revoked_at = ? WHERE share_link_id = ?", (datetime.now(UTC).isoformat(), row["share_link_id"]))
    connection.commit()
    connection.close()
    dead = client.get("/club/fmc/")
    assert dead.status_code == 403 and b'Return to coach' in dead.data
    assert client.post("/club/fmc/share/preview/return", data={"csrf_token": csrf(client, "/club/fmc/")}).status_code == 302
    with client.session_transaction() as session:
        assert session["auth_role"] == "coach" and session["coach_account_id"] == coach_id
        assert "family_preview" not in session
    assert client.get("/club/fmc/manage").status_code == 200


def test_family_group_preview_matches_family_effective_options(settings_app):
    _, app, client = settings_app
    response = client.post("/club/fmc/share-links", data={"csrf_token": csrf(client, "/club/fmc/share-links"), "label": "Boys", "share_scope": "spreadsheet_group", "allowed_season_id": "29", "allowed_gender": "M", "allowed_age_group": "11-12"}, follow_redirects=True)
    path = re.search(rb"/club/fmc/share/access/[A-Za-z0-9_-]+", response.data)[0].decode()
    preview = client.get(path, follow_redirects=True)
    assert preview.status_code == 200 and b'Return to coach' in preview.data
    soup = BeautifulSoup(preview.data, "html.parser")
    assert soup.select_one(".sheet-root")["data-can-edit-previous-bests"] == "false"
    assert soup.select_one('[aria-label="Edit PBs"]') is None
    assert soup.select_one('[aria-label="Edit entries"]') is None
    options = response_data(client.get("/club/fmc/api/v1/reports/group-times/options"))
    assert options["genders"] == [{"value": "M", "label": "Male"}]
    assert options["age_groups"] == ["11-12"]
    forced = response_data(client.get("/club/fmc/api/v1/reports/group-times?season_id=30&gender=F&age_group=15-16"))
    assert forced["filters"]["season_id"] == 29
    assert forced["filters"]["gender"] == "M" and forced["filters"]["age_group"] == "11-12"
    parent = app.test_client()
    parent.get(path)
    assert response_data(parent.get("/club/fmc/api/v1/reports/group-times/options")) == options


def test_branding_invitation_migration_preserves_every_existing_table(settings_app):
    from swimresults.platform.database import configure_sqlite_runtime
    from swimresults.platform.schema import migrate_database

    fixture, _, _ = settings_app
    connection = sqlite3.connect(fixture.db_path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    from tests._test_data import restore_pre_settings_schema
    from swimresults.platform.schema import LATEST_SCHEMA_VERSION
    restore_pre_settings_schema(connection)
    connection.executescript("DROP TABLE club_branding; DROP TABLE club_invitations; DELETE FROM schema_version WHERE version > 36;")
    names = [row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT IN ('schema_version', 'sqlite_sequence')")]
    columns = {name: ",".join(row[1] for row in connection.execute(f'PRAGMA table_info("{name}")')) for name in names}
    before = {name: [tuple(row) for row in connection.execute(f'SELECT {columns[name]} FROM "{name}"')] for name in names}
    assert migrate_database(connection) == LATEST_SCHEMA_VERSION - 36
    assert connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == LATEST_SCHEMA_VERSION
    for name, rows in before.items():
        assert [tuple(row) for row in connection.execute(f'SELECT {columns[name]} FROM "{name}"')] == rows, name
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert connection.execute("SELECT COUNT(*) FROM club_branding").fetchone()[0] == 0
    assert connection.execute("SELECT COUNT(*) FROM club_invitations").fetchone()[0] == 0
    assert migrate_database(connection) == 0
    connection.close()
