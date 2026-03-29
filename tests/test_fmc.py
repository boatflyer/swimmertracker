import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3

from swimresults.fmc import (
    latest_swimmer_age,
    build_event_id,
    export_csv,
    filter_results_by_min_season,
    init_db,
    MeetReference,
    parse_api_results,
    parse_meet_results,
    parse_roster_page,
    parse_time_to_seconds,
    prune_non_roster_swimmers,
    replace_swimmer_results,
    roster_page_url,
    parse_swimmer_meets,
    parse_times_page_metadata,
    SwimResult,
    Swimmer,
    upsert_swimmers,
)


class FmcParsingTests(unittest.TestCase):
    def test_roster_page_url_includes_agegroup(self) -> None:
        url = roster_page_url(team_id=8756, gender="M", season_id=29, page=1, agegroup="1518")
        self.assertIn("agegroup=1518", url)
        self.assertIn("gender=M", url)
        self.assertIn("season_id=29", url)

    def test_parse_roster_page(self) -> None:
        html = """
        <table>
          <tbody>
            <tr>
              <td>1</td>
              <td data-sort-key="the benchmark athlete, the benchmark athlete P">
                <a class="u-text-semi" href="/swimmer/1835275">the benchmark athlete</a>
              </td>
              <td class="u-text-truncate">Willowbrook, IL</td>
            </tr>
          </tbody>
        </table>
        """
        swimmers = parse_roster_page(
            html,
            gender="M",
            page=1,
            roster_url="https://www.swimcloud.com/team/8756/roster/?page=1&gender=M&season_id=29&sort=name",
        )
        self.assertEqual(len(swimmers), 1)
        self.assertEqual(swimmers[0].swimmer_id, 1835275)
        self.assertEqual(swimmers[0].name, "the benchmark athlete")
        self.assertEqual(swimmers[0].gender, "M")
        self.assertIsNone(swimmers[0].hometown)

    def test_parse_swimmer_meets(self) -> None:
        html = """
        <div id="js-swimmer-profile-latest-times-container">
          <a id="latest-times-meet-load" href="/swimmer/2589940/times/latest/?meet_id=367846">
            <div class="u-text-truncate">NCSA Spring Championships</div>
            <div class="u-color-mute u-text-small">March 17, 2026</div>
          </a>
          <a id="latest-times-meet-load" href="/swimmer/2589940/times/latest/?meet_id=381514">
            <div class="u-text-truncate">Illinois Senior Championships</div>
            <div class="u-color-mute u-text-small">March 5, 2026</div>
          </a>
        </div>
        """
        meets = parse_swimmer_meets(
            html,
            swimmer_id=2589940,
            source_url="https://www.swimcloud.com/swimmer/2589940/",
        )
        self.assertEqual(len(meets), 2)
        self.assertEqual(meets[0].meet_id, 367846)
        self.assertEqual(meets[0].meet_date, "2026-03-17")
        self.assertEqual(meets[1].meet_name, "Illinois Senior Championships")

    def test_parse_meet_results(self) -> None:
        html = """
        <div class="c-table-clean--responsive">
          <table class="c-table-clean c-table-clean--middle table table-hover">
            <tbody>
              <tr>
                <td>
                  <strong>100 Y Free</strong>
                  <span class="u-color-mute">Prelims</span>
                </td>
                <td class="u-text-semi u-text-end">
                  <a href="/results/367846/event/4/?id=174271711#time174271711">48.46</a>
                </td>
                <td class="u-pl0"></td>
                <td class="u-text-end">+0.80</td>
                <td class="u-text-end">168th</td>
              </tr>
              <tr>
                <td>
                  <strong>100 Y Breast</strong>
                  <span class="u-color-mute">Prelims</span>
                </td>
                <td class="u-text-semi u-text-end">
                  <a href="/results/367846/event/14/?id=174268997#time174268997">59.60</a>
                </td>
                <td class="u-pl0">
                  <span class="c-label c-label--primary" title="Personal Best">PB</span>
                </td>
                <td class="u-text-end">-0.25</td>
                <td class="u-text-end">22nd</td>
              </tr>
            </tbody>
          </table>
        </div>
        """
        results = parse_meet_results(
            html,
            swimmer_id=2589940,
            meet_id=367846,
            meet_name="NCSA Spring Championships",
            meet_date="2026-03-17",
            source_url="https://www.swimcloud.com/swimmer/2589940/times/latest/?meet_id=367846",
        )
        self.assertEqual(len(results), 2)
        self.assertEqual(results[0].event_name, "100 Y Free")
        self.assertEqual(results[0].round_name, "Prelims")
        self.assertEqual(results[0].time_seconds, 48.46)
        self.assertIsNone(results[0].swimmer_age)
        self.assertIsNone(results[0].event_age)
        self.assertEqual(results[1].flags, "PB")
        self.assertEqual(results[1].place_text, "22nd")

    def test_parse_times_page_metadata(self) -> None:
        html = """
        <div id="swimmer-profile-times" data-swimmer-id="2589940" data-season-ids="[29, 28, 27]"></div>
        """
        swimmer_id, season_ids = parse_times_page_metadata(html)
        self.assertEqual(swimmer_id, 2589940)
        self.assertEqual(season_ids, [29, 28, 27])

    def test_build_event_id(self) -> None:
        row = {"eventstroke": "3", "eventdistance": 100, "eventcourse": "Y", "numlegs": 1}
        self.assertEqual(build_event_id(row), "3|100|Y|1")

    def test_parse_time_to_seconds_accepts_raw_total_seconds(self) -> None:
        self.assertEqual(parse_time_to_seconds("112.27"), 112.27)
        self.assertEqual(parse_time_to_seconds("52.10"), 52.10)
        self.assertAlmostEqual(parse_time_to_seconds("1:52.27"), 112.27)

    def test_parse_api_results(self) -> None:
        payload = [
            {
                "meet_id": 367846,
                "name": "NCSA Spring Championships",
                "dateofswim": "2026-03-18",
                "season_id": 29,
                "eventstroke": "3",
                "eventdistance": 100,
                "eventcourse": "Y",
                "numlegs": 1,
                "swimmerage": 15,
                "eventage": "15-16",
                "eventround": "PRE",
                "eventtime": "59.60",
                "place": "136",
                "url": "/results/367846/event/14/?id=174268997#time174268997",
                "flags": [],
            }
        ]
        results = parse_api_results(
            payload,
            swimmer_id=2589940,
            source_url="https://www.swimcloud.com/api/swimmers/2589940/times_by_event/?event=3%7C100%7CY%7C1",
        )
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].event_id, "3|100|Y|1")
        self.assertEqual(results[0].event_name, "100 Y Breast")
        self.assertEqual(results[0].season_id, 29)
        self.assertEqual(results[0].swimmer_age, 15)
        self.assertEqual(results[0].event_age, "15-16")
        self.assertEqual(results[0].place_text, "136")

    def test_filter_results_by_min_season(self) -> None:
        results = [
            SwimResult(
                swimmer_id=1,
                meet_id=10,
                meet_name="Older Season",
                meet_date="2025-03-01",
                season_id=28,
                swimmer_age=14,
                event_age="13-14",
                event_id="1|100|Y|1",
                event_name="100 Y Free",
                event_course="Y",
                event_distance=100,
                event_stroke="1",
                num_legs=1,
                round_name="TIM",
                time_text="53.00",
                time_seconds=53.0,
                place_text=None,
                improvement_text=None,
                flags=None,
                result_url=None,
                source_url="https://example.com/older",
            ),
            SwimResult(
                swimmer_id=1,
                meet_id=11,
                meet_name="Current Season",
                meet_date="2025-10-01",
                season_id=29,
                swimmer_age=15,
                event_age="15-16",
                event_id="1|100|Y|1",
                event_name="100 Y Free",
                event_course="Y",
                event_distance=100,
                event_stroke="1",
                num_legs=1,
                round_name="TIM",
                time_text="52.10",
                time_seconds=52.1,
                place_text=None,
                improvement_text=None,
                flags=None,
                result_url=None,
                source_url="https://example.com/current",
            ),
            SwimResult(
                swimmer_id=1,
                meet_id=12,
                meet_name="Later Season",
                meet_date="2026-10-01",
                season_id=30,
                swimmer_age=16,
                event_age="15-16",
                event_id="1|100|Y|1",
                event_name="100 Y Free",
                event_course="Y",
                event_distance=100,
                event_stroke="1",
                num_legs=1,
                round_name="TIM",
                time_text="51.90",
                time_seconds=51.9,
                place_text=None,
                improvement_text=None,
                flags=None,
                result_url=None,
                source_url="https://example.com/later",
            ),
        ]
        filtered = filter_results_by_min_season(results, 29)
        self.assertEqual(len(filtered), 2)
        self.assertEqual([result.meet_id for result in filtered], [11, 12])

    def test_latest_swimmer_age_prefers_most_recent_row(self) -> None:
        age = latest_swimmer_age(
            [
                {"dateofswim": "2025-03-01", "swimmerage": 14},
                {"dateofswim": "2026-03-01", "swimmerage": 15},
                {"dateofswim": "2024-03-01", "swimmerage": 13},
            ]
        )
        self.assertEqual(age, 15)

    def test_export_csv_includes_swimmers_without_results(self) -> None:
        with TemporaryDirectory() as tmpdir:
            connection = sqlite3.connect(":memory:")
            init_db(connection)
            upsert_swimmers(
                connection,
                [
                    Swimmer(
                        swimmer_id=1,
                        name="Has Results",
                        gender="M",
                        hometown="Town, ST",
                        roster_page=1,
                        roster_url="https://example.com/roster",
                        swimmer_url="https://example.com/swimmer/1",
                    ),
                    Swimmer(
                        swimmer_id=2,
                        name="No Results",
                        gender="F",
                        hometown="Town, ST",
                        roster_page=1,
                        roster_url="https://example.com/roster",
                        swimmer_url="https://example.com/swimmer/2",
                    ),
                ],
                synced_at="2026-03-28T12:00:00+00:00",
            )
            connection.execute(
                "UPDATE swimmers SET last_error = ? WHERE swimmer_id = ?",
                ("HTTP Error 429: Too Many Requests", 2),
            )
            connection.commit()
            csv_path = Path(tmpdir) / "export.csv"
            row_count = export_csv(connection, csv_path)
            swimmer_age = connection.execute("SELECT swimmer_age FROM swimmers WHERE swimmer_id = 1").fetchone()[0]
            connection.close()
            self.assertEqual(row_count, 2)
            self.assertIsNone(swimmer_age)
            lines = csv_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 3)
            self.assertIn("No Results", lines[1] + lines[2])
            self.assertIn("HTTP Error 429: Too Many Requests", lines[1] + lines[2])
            self.assertNotIn("hometown", lines[0])

    def test_replace_swimmer_results_updates_swimmer_age_on_swimmer_record(self) -> None:
        connection = sqlite3.connect(":memory:")
        init_db(connection)
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=1,
                    name="Has Results",
                    gender="M",
                    hometown="Town, ST",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/1",
                )
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=1,
            swimmer_age=15,
            meets=[],
            results=[],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        swimmer_age = connection.execute("SELECT swimmer_age FROM swimmers WHERE swimmer_id = 1").fetchone()[0]
        connection.close()
        self.assertEqual(swimmer_age, 15)

    def test_prune_non_roster_swimmers_removes_stale_swimmers_and_results(self) -> None:
        connection = sqlite3.connect(":memory:")
        init_db(connection)
        upsert_swimmers(
            connection,
            [
                Swimmer(
                    swimmer_id=1,
                    name="Current Swimmer",
                    gender="M",
                    hometown="Town, ST",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/1",
                ),
                Swimmer(
                    swimmer_id=2,
                    name="Stale Swimmer",
                    gender="F",
                    hometown="Town, ST",
                    roster_page=1,
                    roster_url="https://example.com/roster",
                    swimmer_url="https://example.com/swimmer/2",
                ),
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        replace_swimmer_results(
            connection,
            swimmer_id=2,
            swimmer_age=14,
            meets=[
                MeetReference(
                    swimmer_id=2,
                    meet_id=20,
                    meet_name="Old Meet",
                    meet_date="2026-03-18",
                    meet_url="https://example.com/results/20",
                    source_url="https://example.com/api",
                )
            ],
            results=[
                SwimResult(
                    swimmer_id=2,
                    meet_id=20,
                    meet_name="Old Meet",
                    meet_date="2026-03-18",
                    season_id=29,
                    swimmer_age=14,
                    event_age="13-14",
                    event_id="1|100|Y|1",
                    event_name="100 Y Free",
                    event_course="Y",
                    event_distance=100,
                    event_stroke="1",
                    num_legs=1,
                    round_name="TIM",
                    time_text="54.00",
                    time_seconds=54.0,
                    place_text=None,
                    improvement_text=None,
                    flags=None,
                    result_url=None,
                    source_url="https://example.com/api",
                )
            ],
            synced_at="2026-03-28T12:00:00+00:00",
        )
        pruned = prune_non_roster_swimmers(connection, [1])
        swimmer_ids = connection.execute("SELECT swimmer_id FROM swimmers ORDER BY swimmer_id").fetchall()
        result_count = connection.execute("SELECT COUNT(*) FROM results WHERE swimmer_id = 2").fetchone()[0]
        meet_count = connection.execute("SELECT COUNT(*) FROM swimmer_meets WHERE swimmer_id = 2").fetchone()[0]
        connection.close()
        self.assertEqual(pruned, 1)
        self.assertEqual(swimmer_ids, [(1,)])
        self.assertEqual(result_count, 0)
        self.assertEqual(meet_count, 0)


if __name__ == "__main__":
    unittest.main()
