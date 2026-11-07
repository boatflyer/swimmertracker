import importlib
from pathlib import Path
import sqlite3
from types import ModuleType

import pytest

from tests._test_data import (
    MeetReference, SwimResult, Swimmer, connect_test_db,
    replace_swimmer_results, upsert_swimmers,
)
from swimresults.shared.time_utils import compute_status


@pytest.fixture
def counts_benchmark(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "scripts"))
    return importlib.import_module("benchmark_individual_times_counts")


def test_count_experiment_preserves_non_count_data_and_result_status(tmp_path, counts_benchmark):
    root = Path(__file__).resolve().parents[1]
    repository = (root / "src/swimresults/athletes/repository.py").read_text()
    javascript = (root / "static/results.js").read_text()
    changed, _ = counts_benchmark.variant_sources(repository, javascript, "without_totals")
    variant = ModuleType("count_experiment_repository")
    exec(compile(changed, "count_experiment_repository.py", "exec"), variant.__dict__)
    from swimresults.athletes.repository import fetch_swimmer_summary_rows

    connection = connect_test_db(tmp_path / "counts.sqlite")
    connection.row_factory = sqlite3.Row
    try:
        upsert_swimmers(connection, [
            Swimmer(swimmer_id=i, name=f"Swimmer {i}", gender="F", hometown=None,
                    roster_page=1, roster_url="fixture", swimmer_url=f"fixture/{i}")
            for i in (1, 2, 3)
        ], synced_at="2026-01-01")
        for swimmer_id in (1, 2):
            replace_swimmer_results(connection, swimmer_id=swimmer_id, swimmer_age=15,
                meets=[MeetReference(swimmer_id, i, f"Meet {i}", "2026-01-01", "fixture", "fixture")
                       for i in (10, 11)],
                results=[SwimResult(
                    swimmer_id=swimmer_id, meet_id=meet, meet_name=f"Meet {meet}",
                    meet_date="2026-01-01", season_id=29, swimmer_age=15,
                    event_age="15-16", event_id=str(event), event_name="100 Y Free",
                    event_course="Y", event_distance=100, event_stroke="1", num_legs=1,
                    round_name="PRE", time_text=str(seconds), time_seconds=seconds,
                    place_text="1", improvement_text=None,
                    flags="DQ" if swimmer_id == 2 else None,
                    result_url=f"fixture/{meet}/{event}", source_url="fixture",
                ) for meet, event, seconds in ((10, 1, 55.1), (11, 2, 54.2))],
                synced_at="2026-01-01")
        connection.execute("""INSERT INTO team_roster_members
            (team_roster_id, swimmer_id, eligibility_age, added_at, added_by, updated_at, updated_by)
            SELECT team_roster_id, 3, 15, '2026-01-01', 'fixture', '2026-01-01', 'fixture'
            FROM team_rosters WHERE season_id=29 AND course_type='short'""")
        connection.commit()
        options = dict(season_id=29, course_type="short")
        baseline = fetch_swimmer_summary_rows(connection, **options)
        measured = variant.fetch_swimmer_summary_rows(connection, **options)
        assert [row["result_count"] for row in baseline] == [2, 0, 0]
        assert [row["event_count"] for row in baseline] == [2, 0, 0]
        assert [row["meet_count"] for row in baseline] == [2, 0, 0]
        assert [row["result_count"] for row in measured] == [1, 0, 0]
        for before, after in zip(baseline, measured, strict=True):
            assert compute_status(result_count=before["result_count"], last_error=before["last_error"]) == compute_status(
                result_count=after["result_count"], last_error=after["last_error"])
        assert counts_benchmark.comparable_data({"swimmers": baseline}, {}) == counts_benchmark.comparable_data(
            {"swimmers": measured}, {})
    finally:
        connection.close()


def test_comparison_retains_detail_counts_and_rejects_changed_source(counts_benchmark):
    roster = {"swimmers": [{"swimmer_id": 1, "result_count": 20, "status": "ready"}]}
    detail = {"swimmer": {"swimmer_id": 1, "result_count": 20}, "results": [{"time_seconds": 55.1}]}
    comparable = counts_benchmark.comparable_data(roster, detail)
    assert comparable["roster"]["swimmers"] == [{"swimmer_id": 1, "status": "ready"}]
    assert comparable["detail"] == detail
    assert roster["swimmers"][0]["result_count"] == 20
    with pytest.raises(RuntimeError, match="source contract changed"):
        counts_benchmark.variant_sources("", "", "hidden_counts")


def test_history_free_cards_preserve_visible_roster_without_reading_history(tmp_path, counts_benchmark):
    root = Path(__file__).resolve().parents[1]
    repository = (root / "src/swimresults/athletes/repository.py").read_text()
    javascript = (root / "static/results.js").read_text()
    changed, _ = counts_benchmark.variant_sources(repository, javascript, "without_history_summary")
    lean_repository = ModuleType("lean_card_repository")
    exec(compile(changed, "lean_card_repository.py", "exec"), lean_repository.__dict__)
    service = (root / "src/swimresults/athletes/service.py").read_text()
    lean_service = ModuleType("lean_card_service")
    exec(compile(counts_benchmark.lean_summary_service(service), "lean_card_service.py", "exec"), lean_service.__dict__)
    lean_service.fetch_swimmer_summary_rows = lean_repository.fetch_swimmer_summary_rows
    from swimresults.athletes.service import fetch_swimmer_summaries

    connection = connect_test_db(tmp_path / "lean-cards.sqlite")
    connection.row_factory = sqlite3.Row
    try:
        upsert_swimmers(connection, [
            Swimmer(swimmer_id=i, name=f"Swimmer {i}", gender="F", hometown=None,
                    roster_page=1, roster_url="fixture", swimmer_url=f"fixture/{i}")
            for i in (1, 2, 3)
        ], synced_at="2026-01-01")
        replace_swimmer_results(connection, swimmer_id=1, swimmer_age=15,
            meets=[MeetReference(1, 10, "Meet", "2026-01-01", "fixture", "fixture")],
            results=[SwimResult(1, 10, "Meet", "2026-01-01", 29, 15, "15-16", "100Y1",
                                "100 Y Free", "Y", 100, "1", 1, "PRE", "55.1", 55.1,
                                "1", None, None, "fixture/time", "fixture")], synced_at="2026-01-01")
        for swimmer_id in (2, 3):
            connection.execute("""INSERT INTO team_roster_members
                (team_roster_id, swimmer_id, eligibility_age, added_at, added_by, updated_at, updated_by)
                SELECT team_roster_id, ?, 15, '2026-01-01', 'fixture', '2026-01-01', 'fixture'
                FROM team_rosters WHERE season_id=29 AND course_type='short'""", (swimmer_id,))
        connection.execute("UPDATE swimmers SET last_error='Fixture error' WHERE swimmer_id=3")
        connection.commit()
        baseline = fetch_swimmer_summaries(connection, season_key="29:short")
        reads = set()

        def deny_history(action, table, _column, _database, _view):
            if action == sqlite3.SQLITE_READ:
                reads.add(table)
                if table in counts_benchmark.HISTORY_TABLES:
                    return sqlite3.SQLITE_DENY
            return sqlite3.SQLITE_OK

        connection.set_authorizer(deny_history)
        measured = lean_service.fetch_swimmer_summaries(connection, season_key="29:short")
        assert [row["swimmer_id"] for row in baseline] == [1, 2]
        assert [row["swimmer_id"] for row in measured] == [1, 2]
        assert not reads.intersection(counts_benchmark.HISTORY_TABLES)
        assert all(not set(row).intersection(counts_benchmark.HISTORY_FIELDS) for row in measured)
        assert counts_benchmark.comparable_data({"swimmers": baseline}, {}, counts_benchmark.HISTORY_FIELDS) == counts_benchmark.comparable_data(
            {"swimmers": measured}, {}, counts_benchmark.HISTORY_FIELDS)
        with pytest.raises(sqlite3.DatabaseError, match="prohibited"):
            fetch_swimmer_summaries(connection, season_key="29:short")
    finally:
        connection.close()
