from __future__ import annotations
from tests._submission_helpers import confirm_review, upload_review

from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

import pytest
from werkzeug.datastructures import FileStorage
from werkzeug.security import generate_password_hash

from swimresults.runtime.factory import create_app
from swimresults.imports.service import file_sha256
from swimresults.imports.upload import save_uploaded_meet_files
from swimresults.imports.formats.meet_manager import meet_manager_version_from_filename, parse_meet_manager_file
from tests._test_auth_helpers import insert_coach_account
from tests._test_data import connect_test_db


BACKUP_FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "resources"
    / "coaches-swmm8bkup2025-isi-11-14-age-group-championships-03102025-08_086874.zip"
)


def _upload(name: str, contents: bytes) -> FileStorage:
    return FileStorage(stream=BytesIO(contents), filename=name)


def _zip_upload(entries: dict[str, bytes]) -> FileStorage:
    output = BytesIO()
    with ZipFile(output, "w", compression=ZIP_DEFLATED) as archive:
        for name, contents in entries.items():
            archive.writestr(name, contents)
    return _upload("backup.zip", output.getvalue())


@pytest.mark.skipif(not BACKUP_FIXTURE.exists(), reason="Meet Manager fixture not present")
def test_real_meet_manager_backup_parses_hy3_equivalent_results() -> None:
    with TemporaryDirectory() as directory:
        with ZipFile(BACKUP_FIXTURE) as archive:
            member = next(name for name in archive.namelist() if name.lower().endswith(".mdb"))
            archive.extract(member, directory)
        swimmers, meet, results = parse_meet_manager_file(Path(directory) / member)

    assert len(swimmers) == 835
    assert len(results) == 3789
    assert sum(result.flags == ("DQ",) for result in results) == 15
    assert meet.name == "2025 ISI Winter 11-14 Age Group Championships"
    assert meet.start_date == "2025-03-13"
    assert meet.end_date == "2025-03-16"
    assert meet.canonical_course == "Y"
    assert sum(swimmer.team_code == "FMC" for swimmer in swimmers) == 62
    assert sum(result.team_code == "FMC" for result in results) == 342
    assert sum(result.team_code == "FMC" and result.flags == ("DQ",) for result in results) == 2
    assert all(result.time_seconds > 0 for result in results)
    assert {result.round_letter for result in results} == {"P", "F"}
    assert {result.event_age for result in results} == {"11-12", "13-14"}


@pytest.mark.skipif(not BACKUP_FIXTURE.exists(), reason="Meet Manager fixture not present")
def test_backup_zip_and_direct_mdb_store_the_same_database_hash(tmp_path: Path) -> None:
    with ZipFile(BACKUP_FIXTURE) as archive:
        member = next(name for name in archive.namelist() if name.lower().endswith(".mdb"))
        mdb_bytes = archive.read(member)
    direct = save_uploaded_meet_files(tmp_path / "direct", [_upload(Path(member).name, mdb_bytes)])
    backup = save_uploaded_meet_files(tmp_path / "backup", [_upload(BACKUP_FIXTURE.name, BACKUP_FIXTURE.read_bytes())])

    assert direct[0].suffix == ".mdb"
    assert backup[0].suffix == ".mdb"
    assert "-mm8-" in backup[0].name.lower()
    assert file_sha256(direct[0]) == file_sha256(backup[0])


@pytest.mark.skipif(not BACKUP_FIXTURE.exists(), reason="Meet Manager fixture not present")
def test_backup_zip_upload_requires_no_external_reader(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("PATH", "")
    saved = save_uploaded_meet_files(
        tmp_path / "uploads",
        [_upload(BACKUP_FIXTURE.name, BACKUP_FIXTURE.read_bytes())],
    )
    assert saved[0].suffix == ".mdb"


def test_backup_security_rejects_mixed_multiple_nested_and_unsafe_archives(tmp_path: Path) -> None:
    upload_dir = tmp_path / "uploads"
    with pytest.raises(ValueError, match="cannot mix"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"one.hy3": b"1", "meet.mdb": b"Standard Jet DB"})])
    with pytest.raises(ValueError, match="exactly one"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"one.mdb": b"1", "two.mdb": b"2"})])
    with pytest.raises(ValueError, match="another ZIP"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"nested.zip": b"zip"})])
    with pytest.raises(ValueError, match="unsafe paths"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"../meet.mdb": b"Standard Jet DB"})])


def test_parser_rejects_malformed_mdb(tmp_path: Path) -> None:
    path = tmp_path / "meet.mdb"
    path.write_bytes(b"Standard Jet DB".ljust(32, b"\0"))

    with pytest.raises(ValueError, match="not a supported"):
        parse_meet_manager_file(path)


@pytest.mark.parametrize("version", ("6", "7", "8"))
def test_backup_metadata_filename_reports_supported_meet_manager_versions(version: str) -> None:
    assert meet_manager_version_from_filename(Path(f"saved-mm{version}-meet.mdb")) == f"Meet Manager {version}"


@pytest.mark.skipif(not BACKUP_FIXTURE.exists(), reason="Meet Manager fixture not present")
def test_web_upload_previews_and_imports_real_meet_manager_backup(tmp_path: Path) -> None:
    database = tmp_path / "swimresults.sqlite"
    connect_test_db(database).close()
    insert_coach_account(
        database,
        email="coach@example.com",
        password_hash=generate_password_hash("password"),
        club_slug="fmc",
        is_active=1,
    )
    app = create_app(database)
    app.config.update(TESTING=True)
    client = app.test_client()
    login_page = client.get("/login")
    token = login_page.data.decode().split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    login = client.post(
        "/login",
        data={"csrf_token": token, "email": "coach@example.com", "password": "password"},
    )
    assert login.status_code == 302

    upload_page = client.get("/club/fmc/upload/")
    token = upload_page.data.decode().split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    preview_response = upload_review(client,
        data={
            "csrf_token": token,
            "hy3_files": (BytesIO(BACKUP_FIXTURE.read_bytes()), BACKUP_FIXTURE.name),
        },
        content_type="multipart/form-data",
    )
    assert preview_response.status_code == 200
    html = preview_response.data.decode()
    assert "Meet Manager 8" in html
    assert "3789 results found" in html
    saved = next((tmp_path / "hy3_uploads" / "fmc").glob("*.mdb"))

    token = html.split('name="csrf_token" value="', 1)[1].split('"', 1)[0]
    confirm = confirm_review(client,
        data={"csrf_token": token, "filenames": saved.name, "mode_0": "club"},
        follow_redirects=False,
    )
    assert confirm.status_code == 302
    connection = connect_test_db(database)
    try:
        import_run = connection.execute(
            "SELECT source_kind, results_written FROM import_runs ORDER BY import_run_id DESC LIMIT 1"
        ).fetchone()
        rows = connection.execute(
            "SELECT place_text, flags, result_url, event_age FROM results WHERE source_url = ?",
            (str(saved.resolve()),),
        ).fetchall()
        eligibility = connection.execute(
            """
            SELECT gender, low_age, high_age
            FROM imported_meet_event_eligibility
            ORDER BY gender, low_age, high_age
            """
        ).fetchall()
    finally:
        connection.close()
    assert import_run[0] == "meet_manager"
    assert import_run[1] == 342
    assert len(rows) == 342
    assert sum(row[1] == "DQ" for row in rows) == 2
    assert all(row[0] is None for row in rows)
    assert all(str(row[2]).startswith("meet_manager://") for row in rows)
    assert {row[3] for row in rows} == {"11-12", "13-14"}
    assert [tuple(row) for row in eligibility] == [
        ("F", 11, 12),
        ("F", 13, 14),
        ("M", 11, 12),
        ("M", 13, 14),
    ]
