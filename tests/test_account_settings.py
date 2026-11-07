import sqlite3
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit
from unittest.mock import patch

from bs4 import BeautifulSoup
import pytest
from werkzeug.security import check_password_hash, generate_password_hash

from tests.test_club_settings import settings_app, settings_connection
from swimresults.access.profile.service import request_email_change, confirm_email_change, valid_email_change, update_password
from swimresults.access.repository import upsert_owner_account
from swimresults.access.service import hash_share_token
from swimresults.platform.schema import LATEST_SCHEMA_VERSION, migrate_database
from tests._test_data import restore_pre_settings_schema


def token(client, path="/club/fmc/account"):
    return BeautifulSoup(client.get(path).data, "html.parser").select_one('meta[name="swimresults-csrf-token"]')["content"]


def account_row(fixture, client):
    with client.session_transaction() as data:
        account_id = data["coach_account_id"]
    connection = settings_connection(fixture.db_path)
    row = dict(connection.execute("SELECT * FROM coach_accounts WHERE coach_account_id = ?", (account_id,)).fetchone())
    connection.close()
    return row


def change_email(client, email="coach@outside.example", *, sent=True):
    with patch("swimresults.access.profile.web.send_email_change_email", return_value=sent) as mail:
        response = client.post("/club/fmc/account/email", data={"csrf_token": token(client), "email": email, "current_password": "1234"})
    assert response.status_code == 302
    return urlsplit(mail.call_args.kwargs["confirm_url"]).path


def test_profile_is_self_scoped_with_csrf_and_normalized_name(settings_app):
    fixture, _, client = settings_app
    before = account_row(fixture, client)
    assert client.post("/club/fmc/account/profile", data={"display_name": "Changed"}).status_code == 400
    assert client.post("/club/rise/account/profile", data={"csrf_token": token(client), "display_name": "Changed"}).status_code == 403
    client.post("/club/fmc/account/profile", data={"csrf_token": token(client), "coach_account_id": "999", "display_name": "  Pat   Coach  "})
    after = account_row(fixture, client)
    assert after == {**before, "display_name": "Pat Coach"}
    assert b"Pat Coach" in client.get("/club/fmc/account").data
    client.post("/club/fmc/account/profile", data={"csrf_token": token(client), "display_name": "x" * 81})
    assert account_row(fixture, client) == after
    connection = settings_connection(fixture.db_path)
    connection.execute("UPDATE coach_accounts SET role = 'coach', scope_can_view = 0, scope_can_share = 0, scope_can_upload = 0, scope_can_manage_meets = 0 WHERE coach_account_id = ?", (after["coach_account_id"],))
    connection.commit(); connection.close()
    assert client.get("/club/fmc/account").status_code == 200
    assert client.post("/club/fmc/manage/club-details", data={"csrf_token": token(client)}).status_code == 403


def test_password_change_preserves_permissions_revokes_other_sessions_and_tokens(settings_app):
    fixture, app, client = settings_app
    other = app.test_client(); fixture._coach_login(other)
    before = account_row(fixture, client)
    path = change_email(client)
    form = {"csrf_token": token(client), "current_password": "wrong", "password": "new password", "confirm_password": "new password"}
    client.post("/club/fmc/account/password", data=form)
    assert account_row(fixture, client) == before
    form["current_password"] = "1234"; form["confirm_password"] = "mismatch"
    client.post("/club/fmc/account/password", data=form)
    assert account_row(fixture, client) == before
    form["confirm_password"] = "new password"
    client.post("/club/fmc/account/password", data=form)
    after = account_row(fixture, client)
    assert check_password_hash(after["password_hash"], "new password")
    assert after == {**before, "password_hash": after["password_hash"], "auth_revision": 1}
    assert client.get("/club/fmc/account").status_code == 200
    assert other.get("/club/fmc/account").status_code == 302
    assert app.test_client().get(path).status_code == 403
    fixture._coach_login_custom(other, club_slug="fmc", email=before["email"], password="new password")
    assert other.get("/club/fmc/account").status_code == 200
    connection = settings_connection(fixture.db_path)
    with pytest.raises(PermissionError):
        update_password(connection, account_id=after["coach_account_id"], club_slug="fmc", current_password="new password", password="third password", confirmation="third password", expected_revision=0)
    connection.close()


def test_email_change_any_domain_requires_confirmation_and_preserves_account(settings_app):
    fixture, app, client = settings_app
    before = account_row(fixture, client)
    other = app.test_client(); fixture._coach_login(other)
    path = change_email(client)
    assert account_row(fixture, client) == before
    anonymous = app.test_client()
    assert anonymous.get(path.replace("/fmc/", "/rise/")).status_code == 403
    assert anonymous.get(path).status_code == 200
    assert account_row(fixture, client) == before
    assert anonymous.post(path, data={}).status_code == 400
    response = anonymous.post(path, data={"csrf_token": token(anonymous, path)})
    assert response.status_code == 302 and "email_changed=1" in response.location
    connection = settings_connection(fixture.db_path)
    after = dict(connection.execute("SELECT * FROM coach_accounts WHERE coach_account_id = ?", (before["coach_account_id"],)).fetchone())
    connection.close()
    assert after == {**before, "email": "coach@outside.example", "auth_revision": 1, "email_verified_at": after["email_verified_at"]}
    assert after["email_verified_at"]
    assert anonymous.get(path).status_code == 403
    assert other.get("/club/fmc/account").status_code == 302
    fixture._coach_login_custom(anonymous, club_slug="fmc", email=after["email"], password="1234")
    assert anonymous.get("/club/fmc/account").status_code == 200


def test_email_change_cancel_resend_and_failed_delivery_invalidate_links(settings_app):
    fixture, app, client = settings_app
    first = change_email(client)
    second = change_email(client, "other@outside.example")
    assert app.test_client().get(first).status_code == 403
    assert app.test_client().get(second).status_code == 200
    client.post("/club/fmc/account/email/cancel", data={"csrf_token": token(client)})
    assert app.test_client().get(second).status_code == 403
    failed = change_email(client, sent=False)
    assert app.test_client().get(failed).status_code == 403
    assert account_row(fixture, client)["auth_revision"] == 0


def test_email_change_password_conflict_expiry_and_concurrent_signup(settings_app):
    fixture, _, client = settings_app
    own = account_row(fixture, client)
    connection = settings_connection(fixture.db_path)
    now = datetime(2026, 10, 11, tzinfo=UTC)
    args = dict(account_id=own["coach_account_id"], club_slug="fmc", email="boundary@outside.example", current_password="1234", now=now)
    with pytest.raises(ValueError, match="password"):
        request_email_change(connection, **{**args, "current_password": "wrong"})
    with pytest.raises(ValueError, match="different"):
        request_email_change(connection, **{**args, "email": own["email"]})
    key, _ = request_email_change(connection, **args)
    expiry = now + timedelta(hours=24)
    for date, expected in ((expiry-timedelta(microseconds=1), True), (expiry, False), (expiry+timedelta(microseconds=1), False)):
        assert bool(valid_email_change(connection, token=key, club_slug="fmc", now=date)) == expected
    with pytest.raises(ValueError, match="expired"):
        confirm_email_change(connection, token=key, club_slug="fmc", now=expiry)
    connection.execute("INSERT INTO coach_accounts(email, club_slug, password_hash, created_at) VALUES(?, 'fmc', ?, ?)", ("boundary@outside.example", generate_password_hash("other password"), now.isoformat()))
    connection.commit()
    with pytest.raises(ValueError, match="already"):
        confirm_email_change(connection, token=key, club_slug="fmc", now=now)
    assert connection.execute("SELECT email, auth_revision FROM coach_accounts WHERE coach_account_id = ?", (own["coach_account_id"],)).fetchone()[:] == (own["email"], 0)
    with pytest.raises(ValueError, match="already"):
        request_email_change(connection, **args)
    connection.close()


def test_bootstrap_owner_keeps_same_identity_and_custom_credentials(settings_app):
    fixture, _, _ = settings_app
    connection = settings_connection(fixture.db_path)
    key = upsert_owner_account(connection, email="bootstrap@outside.example", password_hash=generate_password_hash("bootstrap password"), club_slug="fmc", created_at="2026-10-01", approved_at="2026-10-01")
    new_hash = generate_password_hash("personal password")
    connection.execute("UPDATE coach_accounts SET email = ?, password_hash = ? WHERE coach_account_id = ?", ("personal@outside.example", new_hash, key)); connection.commit()
    assert upsert_owner_account(connection, email="bootstrap@outside.example", password_hash=generate_password_hash("bootstrap password"), club_slug="fmc", created_at="2026-10-02", approved_at="2026-10-02") == key
    row = connection.execute("SELECT email, password_hash, bootstrap_email FROM coach_accounts WHERE coach_account_id = ?", (key,)).fetchone()
    assert tuple(row) == ("personal@outside.example", new_hash, "bootstrap@outside.example")
    connection.close()


def test_club_codes_and_domains_normalize_refresh_and_isolate(settings_app):
    fixture, app, client = settings_app
    def form(**values):
        page = BeautifulSoup(client.get("/club/fmc/manage?section=club-details").data, "html.parser")
        return {"csrf_token": token(client), "updated_at": page.select_one('input[name="updated_at"]')["value"], "team_codes": "wave, ILwave, WAVE", "coach_email_domains": "@Example.COM, example.com", **values}
    assert client.post("/club/fmc/manage/club-details", data={}).status_code == 400
    values = form()
    client.post("/club/fmc/manage/club-details", data=values)
    tenant = app.config["TENANT_REGISTRY"].get("fmc")
    assert tenant.team_codes == frozenset({"WAVE", "ILWAVE"})
    assert tenant.coach_email_domains == frozenset({"example.com"})
    assert app.config["TENANT_REGISTRY"].get("rise").team_codes != tenant.team_codes
    for invalid in (values, form(team_codes="bad!"), form(coach_email_domains="not a domain")):
        client.post("/club/fmc/manage/club-details", data=invalid)
        assert app.config["TENANT_REGISTRY"].get("fmc").team_codes == tenant.team_codes
    client.post("/club/fmc/manage/club-details", data=form(coach_email_domains=""))
    assert app.config["TENANT_REGISTRY"].get("fmc").coach_email_domains == frozenset()
    connection = settings_connection(fixture.db_path)
    assert connection.execute("SELECT team_codes, coach_email_domains FROM clubs WHERE slug='fmc'").fetchone()[:] == ("ILWAVE,WAVE", "")
    connection.close()


@pytest.mark.parametrize("old_accent, expected_theme", [("#cfe2f3", "ocean"), ("#d9d2e9", "plum"), ("#d9ead3", "forest"), ("#cccccc", "slate"), ("#b54323", "warm")])
def test_theme_migration_preserves_records_and_converts_existing_palette(settings_app, old_accent, expected_theme):
    fixture, _, client = settings_app
    from swimresults.platform.database import configure_sqlite_runtime
    connection = sqlite3.connect(fixture.db_path)
    connection.row_factory = sqlite3.Row
    configure_sqlite_runtime(connection)
    restore_pre_settings_schema(connection)
    connection.execute("INSERT INTO club_branding(club_id, settings_id, short_name, accent_color, logo_data, revision) SELECT club_id, 'brand', 'Wave', ?, ?, 7 FROM clubs WHERE slug='fmc'", (old_accent, b"existing logo"))
    connection.commit()
    original_columns = [row[1] for row in connection.execute("PRAGMA table_info(coach_accounts)")]
    before = [tuple(row) for row in connection.execute("SELECT * FROM coach_accounts")]
    assert migrate_database(connection) == LATEST_SCHEMA_VERSION - 37
    assert connection.execute("SELECT short_name, theme_key, logo_data, revision FROM club_branding").fetchone()[:] == ("Wave", expected_theme, b"existing logo", 7)
    assert [tuple(row) for row in connection.execute(f"SELECT {','.join(original_columns)} FROM coach_accounts")] == before
    assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
    assert migrate_database(connection) == 0
    connection.close()


def test_saved_signup_domains_survive_restart_allow_overlap_and_deny_empty(settings_app):
    fixture, app, client = settings_app
    connection = settings_connection(fixture.db_path)
    connection.execute("UPDATE clubs SET coach_email_domains = 'example.com' WHERE slug IN ('fmc', 'rise')")
    connection.commit(); connection.close()
    from swimresults.runtime.factory import create_app
    restarted = create_app(fixture.db_path)
    visitor = restarted.test_client()
    def signup(club, email):
        path = f"/club/{club}/signup"
        with patch("swimresults.access.accounts_web.send_verification_email", return_value=True):
            return visitor.post(path, data={"csrf_token": token(visitor, path), "email": email, "password": "new password", "confirm_password": "new password"})
    assert signup("fmc", "overlap@example.com").status_code == 302
    assert signup("rise", "overlap@example.com").status_code == 302
    connection = settings_connection(fixture.db_path)
    rows = connection.execute("SELECT club_slug, is_active, email_verified_at FROM coach_accounts WHERE email='overlap@example.com' ORDER BY club_slug").fetchall()
    assert [tuple(row) for row in rows] == [("fmc", 0, None), ("rise", 0, None)]
    connection.execute("UPDATE clubs SET coach_email_domains = '' WHERE slug='fmc'"); connection.commit(); connection.close()
    from swimresults.clubs.service import refresh_tenant_configuration
    from swimresults.platform.database import connect_results_db
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    refresh_tenant_configuration(restarted, connection); connection.close()
    response = signup("fmc", "blocked@example.com")
    assert response.status_code == 200 and b"Email domain does not match" in response.data
    connection = settings_connection(fixture.db_path)
    assert connection.execute("SELECT COUNT(*) FROM coach_accounts WHERE email='blocked@example.com'").fetchone()[0] == 0
    connection.close()


def test_verified_readonly_account_can_edit_self_but_family_cannot(settings_app):
    fixture, app, client = settings_app
    own = account_row(fixture, client)
    connection = settings_connection(fixture.db_path)
    connection.execute("UPDATE coach_accounts SET is_active=0, email_verified_at='2026-10-11T00:00:00+00:00' WHERE coach_account_id=?", (own["coach_account_id"],))
    connection.commit(); connection.close()
    assert client.get("/club/fmc/account").status_code == 200
    client.post("/club/fmc/account/profile", data={"csrf_token": token(client), "display_name": "Pending Coach"})
    assert account_row(fixture, client)["display_name"] == "Pending Coach"
    visitor = app.test_client()
    assert visitor.get("/club/fmc/account").status_code == 302
    with visitor.session_transaction() as session:
        session["auth_role"] = "parent"; session["tenant_slug"] = "fmc"
    assert visitor.get("/club/fmc/account").status_code != 200
    assert visitor.post("/club/fmc/account/profile", data={"display_name": "Forged"}).status_code in {302,403}
    assert account_row(fixture, client)["display_name"] == "Pending Coach"
