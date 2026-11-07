import re
import sqlite3
import pytest
from uuid import uuid4

from bs4 import BeautifulSoup

from swimresults.platform.database import connect_results_db
from swimresults.meets.repository import create_planned_meet, meet_page_key
from swimresults.meets.service import validate_meet_form

pytest_plugins = ["tests.test_cleanup_workflows"]


def test_meet_page_ids_survive_edits_and_enforce_club_ownership(populated):
    fixture, app, client = populated
    token = fixture._csrf_token(client, "/club/fmc/meets")
    response = client.post(
        "/club/fmc/api/v1/meets",
        json={"name": "Opaque meet", "start_date": "2026-10-10", "course": "Y"},
        headers={"X-CSRF-Token": token, "Idempotency-Key": uuid4().hex},
    )
    assert response.status_code == 201
    meet = response.json["data"]
    assert re.fullmatch(r"[a-f0-9]{32}", meet["public_id"])
    canonical_url = "/club/fmc/meets/" + meet["public_id"]
    old_url = f"/club/fmc/meets/{meet['id']}"
    redirect = client.get(old_url + "?edit=1")
    assert redirect.status_code == 302
    assert redirect.location == canonical_url + "?edit=1"
    detail = client.get(canonical_url)
    assert detail.status_code == 200
    soup = BeautifulSoup(detail.data, "html.parser")
    assert soup.select_one('form[action="' + canonical_url + '/delete"]') is not None
    assert client.get("/club/fmc/meets/" + uuid4().hex).status_code == 404
    changed = client.patch(
        f"/club/fmc/api/v1/meets/{meet['id']}",
        json={"name": "Renamed meet"},
        headers={
            "X-CSRF-Token": token,
            "Idempotency-Key": uuid4().hex,
            "If-Match": meet["revision"],
        },
    )
    assert changed.status_code == 200
    assert changed.json["data"]["public_id"] == meet["public_id"]
    assert b"Renamed meet" in client.get(canonical_url).data
    list_soup = BeautifulSoup(client.get("/club/fmc/meets").data, "html.parser")
    assert (
        list_soup.select_one(f'tr[data-meet-row="{meet["id"]}"] a')["href"]
        == canonical_url
    )
    other = app.test_client()
    with client.session_transaction() as session:
        email = session["coach_email"]
    fixture._coach_login_custom(other, club_slug="rise", email=email, password="1234")
    assert other.get("/club/rise/meets/" + meet["public_id"]).status_code == 404
    assert client.post(canonical_url + "/delete").status_code == 400
    deleted = client.post(canonical_url + "/delete", data={"csrf_token": token})
    assert deleted.status_code == 302
    assert client.get(canonical_url).status_code == 404


def test_all_meet_producers_receive_stable_public_ids(populated):
    fixture, _, _ = populated
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    values = validate_meet_form(
        {"name": "Repository meet", "start_date": "2026-10-10", "course": "Y"},
        timestamp="2026-10-10T00:00:00+00:00",
        actor="test",
    )
    meet_id = create_planned_meet(connection, values)
    public_id = meet_page_key(connection, meet_id)
    assert re.fullmatch(r"[a-f0-9]{32}", public_id)
    with pytest.raises(sqlite3.IntegrityError, match="immutable"):
        connection.execute(
            "UPDATE planned_meets SET public_id=? WHERE planned_meet_id=?",
            (uuid4().hex, meet_id),
        )
    connection.rollback()
    connection.close()
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    assert meet_page_key(connection, meet_id) == public_id
    connection.close()


def test_numeric_hex_page_ids_are_distinct_from_legacy_meet_numbers(populated):
    fixture, _, client = populated
    public_id = "12345678901234567890123456789012"
    connection = connect_results_db(fixture.db_path, club_slug="fmc")
    connection.execute(
        """INSERT INTO planned_meets
        (public_id,name,start_date,course,created_at,created_by,updated_at)
        VALUES (?, 'Numeric hex meet', '2026-10-10', 'Y', '2026-10-10', 'test', '2026-10-10')""",
        (public_id,),
    )
    connection.commit()
    connection.close()
    page_url = "/club/fmc/meets/" + public_id
    response = client.get(page_url)
    assert response.status_code == 200
    assert b"Numeric hex meet" in response.data
    assert b'action="' + page_url.encode() + b'/delete"' in response.data
    assert page_url.encode() in client.get("/club/fmc/meets").data
