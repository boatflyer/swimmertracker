from datetime import UTC, datetime

from swimresults.clubs.dashboard.service import build_dashboard_summary


def _snapshot(**overrides):
    values = {
        "counts": {},
        "active_swimmer_count": 10,
        "current_roster": {"season_id": 30, "course_type": "short"},
        "upcoming_meets": [],
        "past_meets": [],
        "missing_identity": [],
    }
    values.update(overrides)
    return values


def test_dashboard_does_not_treat_unmarked_meet_entries_as_the_next_action() -> None:
    summary = build_dashboard_summary(
        object(),
        club_slug="fmc",
        fetch_snapshot_fn=lambda *_args, **_kwargs: _snapshot(
            upcoming_meets=[
                {
                    "planned_meet_id": 12,
                    "name": "Fall Invite",
                    "start_date": "2026-09-20",
                    "entry_count": 0,
                }
            ]
        ),
        current_time=datetime(2026, 8, 10, tzinfo=UTC),
    )

    assert summary["reminder"] is None


def test_dashboard_still_prioritizes_missing_results() -> None:
    summary = build_dashboard_summary(
        object(),
        club_slug="fmc",
        fetch_snapshot_fn=lambda *_args, **_kwargs: _snapshot(
            past_meets=[
                {
                    "planned_meet_id": 9,
                    "name": "Summer Finale",
                    "start_date": "2026-07-20",
                    "imported_meet_count": 0,
                }
            ]
        ),
        current_time=datetime(2026, 8, 10, tzinfo=UTC),
    )

    assert summary["reminder"]["kind"] == "results_due"
