from __future__ import annotations

import stat
from io import BytesIO
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

import pytest
from werkzeug.datastructures import FileStorage

from swimresults.imports.upload import MAX_FILES_PER_UPLOAD, save_uploaded_meet_files


def _upload(name: str, contents: bytes) -> FileStorage:
    return FileStorage(stream=BytesIO(contents), filename=name)


def _zip_upload(entries: dict[str, bytes], *, name: str = "meets.zip") -> FileStorage:
    payload = BytesIO()
    with ZipFile(payload, "w", compression=ZIP_DEFLATED) as archive:
        for filename, contents in entries.items():
            archive.writestr(filename, contents)
    return _upload(name, payload.getvalue())


def test_uploads_are_private_and_same_names_do_not_collide(tmp_path: Path) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"

    first = save_uploaded_meet_files(upload_dir, [_upload("sample.hy3", b"first")])
    second = save_uploaded_meet_files(upload_dir, [_upload("sample.hy3", b"second")])

    assert first[0] != second[0]
    assert first[0].read_bytes() == b"first"
    assert second[0].read_bytes() == b"second"
    assert stat.S_IMODE(upload_dir.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(upload_dir.stat().st_mode) == 0o700
    assert stat.S_IMODE(first[0].stat().st_mode) == 0o600


def test_upload_rejects_file_count_empty_files_and_quota_overflow(tmp_path: Path) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"

    with pytest.raises(ValueError, match="contains 2 selected files; the limit is 1"):
        save_uploaded_meet_files(
            upload_dir,
            [_upload("one.hy3", b"1"), _upload("two.hy3", b"2")],
            max_files=1,
        )
    with pytest.raises(ValueError, match="is empty"):
        save_uploaded_meet_files(upload_dir, [_upload("empty.hy3", b"")])
    with pytest.raises(ValueError, match="storage limit"):
        save_uploaded_meet_files(
            upload_dir,
            [_upload("one.hy3", b"1234"), _upload("two.hy3", b"5678")],
            storage_limit_bytes=6,
        )
    with pytest.raises(ValueError, match="selected files total .* the limit is 0 MB"):
        save_uploaded_meet_files(
            upload_dir,
            [_upload("one.hy3", b"1234"), _upload("two.hy3", b"5678")],
            max_batch_bytes=6,
        )
    save_uploaded_meet_files(upload_dir, [_upload("retained.hy3", b"1")])
    with pytest.raises(ValueError, match="retained meet-file limit"):
        save_uploaded_meet_files(
            upload_dir,
            [_upload("too-many.hy3", b"2")],
            stored_file_limit=1,
        )

    assert [path.read_bytes() for path in upload_dir.glob("*.hy3")] == [b"1"]


def test_upload_default_accepts_100_files_and_rejects_101(tmp_path: Path) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"
    uploads = [_upload(f"meet-{index:03d}.hy3", b"1") for index in range(100)]

    saved = save_uploaded_meet_files(upload_dir, uploads)

    assert MAX_FILES_PER_UPLOAD == 100
    assert len(saved) == 100
    with pytest.raises(ValueError, match="contains 101 selected files; the limit is 100"):
        save_uploaded_meet_files(
            upload_dir,
            [_upload(f"next-{index:03d}.hy3", b"1") for index in range(101)],
        )


def test_upload_accepts_zip_and_safely_flattens_member_paths(tmp_path: Path) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"

    saved = save_uploaded_meet_files(
        upload_dir,
        [
            _upload("direct.hy3", b"direct"),
            _zip_upload({"school/one.hy3": b"one", "other/two.HY3": b"two", "notes.txt": b"ignored"}),
        ],
    )

    assert [path.read_bytes() for path in saved] == [b"direct", b"one", b"two"]
    assert all(path.parent == upload_dir for path in saved)
    assert not (tmp_path / "two.HY3").exists()


def test_upload_rejects_unsafe_or_unhelpful_zip_archives(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"

    with pytest.raises(ValueError, match="not a readable ZIP"):
        save_uploaded_meet_files(upload_dir, [_upload("broken.zip", b"not a zip")])
    with pytest.raises(ValueError, match="does not contain HY3 files"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"notes.txt": b"nothing"})])
    with pytest.raises(ValueError, match="unsafe paths"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"../../two.hy3": b"two"})])
    with pytest.raises(ValueError, match="cannot contain another ZIP"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"nested.zip": b"not opened"})])
    with pytest.raises(ValueError, match="including files inside ZIP"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"one.hy3": b"1", "two.hy3": b"2"})], max_files=1)

    monkeypatch.setattr("swimresults.imports.upload.MAX_ZIP_ENTRIES", 1)
    with pytest.raises(ValueError, match="limited to 1 entries"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"one.hy3": b"1", "notes.txt": b"2"})])
    monkeypatch.setattr("swimresults.imports.upload.MAX_ZIP_ENTRIES", 100)
    monkeypatch.setattr("swimresults.imports.upload.MAX_ZIP_COMPRESSION_RATIO", 1)
    with pytest.raises(ValueError, match="unsafe compression ratio"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"large.hy3": b"A" * (2 * 1024 * 1024)})])

    assert not list(upload_dir.glob("*.hy3"))


def test_upload_rejects_zip_symlinks(tmp_path: Path) -> None:
    payload = BytesIO()
    with ZipFile(payload, "w", compression=ZIP_DEFLATED) as archive:
        entry = ZipInfo("linked.hy3")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(entry, b"target.hy3")

    with pytest.raises(ValueError, match="symbolic links"):
        save_uploaded_meet_files(
            tmp_path / "hy3_uploads" / "fmc",
            [_upload("links.zip", payload.getvalue())],
        )


def test_upload_rejects_zip_expansion_limits(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    upload_dir = tmp_path / "hy3_uploads" / "fmc"

    monkeypatch.setattr("swimresults.imports.upload.MAX_HY3_MEMBER_BYTES", 3)
    with pytest.raises(ValueError, match="16 MB safety limit"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"large.hy3": b"1234"})])

    monkeypatch.setattr("swimresults.imports.upload.MAX_HY3_MEMBER_BYTES", 10)
    monkeypatch.setattr("swimresults.imports.upload.MAX_ZIP_UNCOMPRESSED_BYTES", 5)
    with pytest.raises(ValueError, match="ZIP expands beyond the 5 bytes limit"):
        save_uploaded_meet_files(upload_dir, [_zip_upload({"one.hy3": b"123", "two.hy3": b"456"})])

    assert not list(upload_dir.glob("*.hy3"))
