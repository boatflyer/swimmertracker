from __future__ import annotations

from datetime import date
import sqlite3
from swimresults.shared.season import dashboard_season_id_for_date, course_type_for_date
import unittest

from swimresults.results.relays.service import build_relay_payload
from tests._test_data import init_db


class RelayServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        self.connection = sqlite3.connect(":memory:")
        self.connection.row_factory = sqlite3.Row
        init_db(self.connection)
        self.result_serial = 0
        self.connection.execute(
            "INSERT INTO team_rosters (team_roster_id, name, roster_kind, season_id, course_type, "
            "owner_only, created_at, created_by, updated_at, updated_by) "
            "VALUES (2, 'Relay roster', 'seasonal', ?, ?, 0, 'now', 'test', 'now', 'test')",
            (dashboard_season_id_for_date(date.today()), course_type_for_date(date.today())))
        for swimmer_id, name in ((1, "Alex Same"), (2, "Alex Same"), (3, "Casey Three"), (4, "Drew Four")):
            self.add_swimmer(swimmer_id, name)
            self.connection.execute(
                "INSERT INTO team_roster_members "
                "(team_roster_id, swimmer_id, added_at, added_by, updated_at, updated_by) "
                "VALUES (2, ?, 'now', 'test', 'now', 'test')", (swimmer_id,))
            self.connection.execute(
                "INSERT INTO swimmer_meets "
                "(swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url) "
                "VALUES (?, 1, 'Season Meet', '2026-01-10', 'fixture://meet', 'fixture://relay')",
                (swimmer_id,))
            self.add_result(swimmer_id, 1, 29, 29.0 + swimmer_id)
            self.add_result(swimmer_id, 1, 29, 39.0 + swimmer_id, course='L')
        self.connection.commit()

    def add_swimmer(self, swimmer_id, name):
        self.connection.execute(
            "INSERT INTO swimmers (swimmer_id, name, gender, swimmer_age, roster_page, "
            "roster_url, swimmer_url, last_seen_at) VALUES (?, ?, 'F', 15, 1, '', '', 'now')",
            (swimmer_id, name))

    def add_result(self, swimmer_id, meet_id, season_id, seconds, *, course='Y',
                   time_text=None, flags=None, origin='official', updated_at=None):
        self.result_serial += 1
        self.connection.execute(
            "INSERT INTO results (swimmer_id, meet_id, season_id, event_id, event_name, "
            "event_stroke, event_course, event_distance, num_legs, time_seconds, time_text, "
            "flags, origin, updated_at, source_url) "
            "VALUES (?, ?, ?, ?, ?, '1', ?, 50, 1, ?, ?, ?, ?, ?, ?)",
            (swimmer_id, meet_id, season_id, str(self.result_serial), f'50 {course} Free', course,
             seconds, str(seconds) if time_text is None else time_text, flags, origin, updated_at,
             f'fixture://relay/{self.result_serial}' if origin == 'official' else None))

    def tearDown(self) -> None:
        self.connection.close()

    def test_course_filter_and_lead_off_projection_are_correct(self) -> None:
        short_course = build_relay_payload(
            self.connection,
            gender="F",
            age_group="15-16",
            relay_type="200_free",
            course="Y",
        )
        long_course = build_relay_payload(
            self.connection,
            gender="F",
            age_group="15-16",
            relay_type="200_free",
            course="LCM",
        )

        self.assertEqual(short_course["filters"]["course"], "SCY")
        self.assertEqual(long_course["filters"]["course"], "LCM")
        self.assertEqual(short_course["optimal"]["total_seconds"], 124.5)
        self.assertEqual(long_course["optimal"]["total_seconds"], 164.5)
        self.assertEqual(short_course["optimal"]["legs"][0]["time_seconds"], 31.0)
        self.assertEqual(short_course["optimal"]["legs"][1]["time_seconds"], 31.5)
        self.assertEqual(len({leg["swimmer_id"] for leg in short_course["optimal"]["legs"]}), 4)

    def test_invalid_course_and_relay_are_rejected(self) -> None:
        with self.assertRaisesRegex(ValueError, "valid course"):
            build_relay_payload(
                self.connection,
                    gender="F",
                age_group="15-16",
                relay_type="200_free",
                course="OPEN WATER",
            )
        with self.assertRaisesRegex(ValueError, "valid relay"):
            build_relay_payload(
                self.connection,
                    gender="F",
                age_group="15-16",
                relay_type="not-a-relay",
                course="Y",
            )

    def test_all_history_best_times_but_only_exact_current_roster(self):
        from swimresults.results.relays.repository import fetch_relay_rows
        self.add_swimmer(5, "Former Swimmer")
        self.add_result(5, 1, 20, 10, time_text="10.00")
        for season, seconds, time_text in [(20, 25, '25.00'), (30, 28, '28.00'), (30, 0, 'DQ'), (30, -1, 'NS')]:
            self.add_result(1, 1, season, seconds, time_text=time_text)
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 25)
        self.assertEqual({row['swimmer_id'] for row in rows}, {1, 2, 3, 4})
        self.connection.execute("DELETE FROM team_roster_members WHERE swimmer_id = 4")
        payload = build_relay_payload(self.connection, gender='F', age_group='15-16', relay_type='200_free', course='Y')
        self.assertIsNone(payload['optimal']['total_seconds'])
        self.connection.execute("UPDATE team_rosters SET season_id = 1 WHERE roster_kind = 'seasonal'")
        self.assertEqual(fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',)), [])

    def test_relay_query_output_does_not_grow_with_history(self):
        from swimresults.results.relays.repository import fetch_relay_rows
        for _ in range(5000):
            self.add_result(1, 1, 10, 45, time_text='45.00')
        self.assertEqual(self.connection.execute("SELECT count(*) FROM results").fetchone()[0], 5008)
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0]['time_seconds'], 30)

    def test_future_manual_value_does_not_hide_the_latest_applicable_value(self):
        from swimresults.shared.season import current_course_season
        from swimresults.results.relays.repository import fetch_relay_rows

        season = current_course_season(date.today()).season_id
        self.add_result(1, None, season - 1, 20, time_text='20.00', origin='manual', updated_at='2026-01-01')
        self.add_result(1, None, season + 1, 10, time_text='10.00', origin='manual', updated_at='2026-10-01')
        rows = fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('Y',))
        first = next(row for row in rows if row['swimmer_id'] == 1)
        self.assertEqual((first['time_seconds'], first['time_text'], first['is_manual_pb'], first['meet_name']),
                         (20, '20.00', 1, None))

    def test_manual_previous_best_is_a_relay_time_and_dq_is_not(self):
        from swimresults.results.relays.repository import fetch_relay_rows

        self.add_result(1, None, 28, 10.0, time_text='10.00', origin='manual', updated_at='2025-09-01')
        self.add_result(1, None, 29, 20.0, time_text='20.00', origin='manual', updated_at='2026-09-01')
        self.add_result(2, 2, 29, 1.0, time_text='1.00', flags='DQ')
        self.add_result(1, 1, 30, 1.0, time_text='1.00', flags='DQ')

        rows = fetch_relay_rows(
            self.connection,
            gender='F',
            age_group='15-16',
            distance=50,
            course_aliases=('Y',),
        )

        swimmer_one = next(row for row in rows if row['swimmer_id'] == 1)
        swimmer_two = next(row for row in rows if row['swimmer_id'] == 2)
        self.assertEqual(swimmer_one['time_seconds'], 20.0)
        self.assertIsNone(swimmer_one['meet_name'])
        self.assertEqual(swimmer_one['is_manual_pb'], 1)
        self.assertEqual(swimmer_two['time_seconds'], 31.0)

        self.add_result(1, 1, 30, 20.0, time_text='20.00')
        superseded = fetch_relay_rows(
            self.connection,
            gender='F',
            age_group='15-16',
            distance=50,
            course_aliases=('Y',),
        )
        swimmer_one = next(row for row in superseded if row['swimmer_id'] == 1)
        self.assertEqual(swimmer_one['time_seconds'], 20.0)
        self.assertEqual(swimmer_one['is_manual_pb'], 0)

    def test_scm_aliases_and_only_eligible_individual_swims_supersede_manual(self):
        from swimresults.shared.season import current_course_season
        from swimresults.results.relays.repository import fetch_relay_rows

        season = current_course_season(date.today()).season_id
        self.add_result(1, None, season - 1, 18, course='S', origin='manual', updated_at='2025-01-01')
        self.add_result(1, None, season, 20, course='S', origin='manual', updated_at='2026-01-01')
        self.add_result(1, 1, season, 1, course='M', flags='DQ')
        self.add_result(1, 1, season, 2, course='M')
        self.connection.execute("UPDATE results SET num_legs=4 WHERE swimmer_id=1 AND time_seconds=2")
        self.add_result(1, 1, season, 3, course='L')
        self.add_result(1, 1, season - 2, 25, course='M')
        def winner():
            return fetch_relay_rows(self.connection, gender='F', age_group='15-16', distance=50, course_aliases=('S','M'))[0]
        self.assertEqual((winner()['time_seconds'],winner()['is_manual_pb']), (20,1))
        self.add_result(1, 1, season, 20, course='M', time_text='20.00')
        row=winner()
        self.assertEqual((row['time_seconds'],row['time_text'],row['is_manual_pb'],row['meet_date']), (20,'20.00',0,'2026-01-10'))

    def test_all_stroke_winners_keep_tie_order_dates_and_exact_source_titles(self):
        from swimresults.meets.repository import create_planned_meet, link_imported_meet
        from swimresults.meets.service import validate_meet_form
        from swimresults.results.relays.repository import fetch_relay_rows

        self.connection.execute('DELETE FROM results')
        for swimmer_id in (1,2,3,4):
            for stroke in ('1','2','3','4'):
                self.add_result(swimmer_id,1,20,30,time_text='30.00')
                self.connection.execute('UPDATE results SET event_stroke=? WHERE event_id=?',(stroke,str(self.result_serial)))
        self.connection.execute("INSERT INTO swimmer_meets VALUES (1,2,'Later original','2026-02-01','','later')")
        self.add_result(1,2,20,30,time_text='30.00')
        source=f'fixture://relay/{self.result_serial}'
        plan=create_planned_meet(self.connection,validate_meet_form({'name':'Coach title','start_date':'2026-02-02','course':'Y'},timestamp='now',actor='test'))
        link_imported_meet(self.connection,planned_meet_id=plan,imported_meet_id=2,source_file=source,linked_at='now',actor='test')
        other=create_planned_meet(self.connection,validate_meet_form({'name':'Other contribution','start_date':'2026-02-02','course':'Y'},timestamp='now',actor='test'))
        link_imported_meet(self.connection,planned_meet_id=other,imported_meet_id=2,source_file='unrelated',linked_at='now',actor='test')
        self.add_result(1,99,20,29,time_text='29.00')
        self.connection.execute("UPDATE results SET event_stroke='2' WHERE event_id=?",(str(self.result_serial),))
        rows=fetch_relay_rows(self.connection,gender='F',age_group='15-16',distance=50,course_aliases=('Y',))
        self.assertEqual([(r['swimmer_id'],r['event_stroke']) for r in rows],[(swimmer,stroke) for swimmer in (1,2,3,4) for stroke in ('1','2','3','4')])
        self.assertEqual([(r['time_seconds'],r['time_text'],r['meet_name'],r['meet_date']) for r in rows[:2]],
                         [(30,'30.00','Coach title','2026-02-01'),(29,'29.00',None,None)])
        payload=build_relay_payload(self.connection,gender='F',age_group='15-16',relay_type='200_medley',course='Y')
        self.assertEqual([leg['swimmer_id'] for leg in payload['optimal']['legs']],[1,2,3,4])
        self.assertEqual(payload['optimal']['total_seconds'],117.5)
        self.assertEqual([leg['swimmer_id'] for leg in payload['alternates'][0]['legs']],[1,2,4,3])
        self.assertEqual(payload,build_relay_payload(self.connection,gender='F',age_group='15-16',relay_type='200_medley',course='Y'))

    def test_candidate_stage_excludes_unrelated_history_and_empty_rosters_skip_history(self):
        from swimresults.results.relays.repository import fetch_relay_rows

        self.add_swimmer(5,'Outside selection')
        for _ in range(100):
            self.add_result(5,1,20,10)
            self.add_result(1,1,20,10,course='L')
        for column,value in (('event_distance',100),('event_stroke','5'),('flags','DQ'),('num_legs',4)):
            self.add_result(1,1,20,1)
            self.connection.execute(f'UPDATE results SET {column}=? WHERE event_id=?',(value,str(self.result_serial)))
        self.add_result(1,1,20,0)
        statements=[]
        self.connection.set_trace_callback(statements.append)
        rows=fetch_relay_rows(self.connection,gender='F',age_group='15-16',distance=50,course_aliases=('Y',))
        self.connection.set_trace_callback(None)
        statement=next(sql for sql in statements if 'WITH selected_results AS MATERIALIZED' in sql)
        ctes=statement[:statement.rindex('SELECT * FROM ranked WHERE')]
        self.assertEqual(self.connection.execute(ctes+'SELECT COUNT(*) FROM selected_results').fetchone()[0],4)
        self.assertEqual([r['time_seconds'] for r in rows],[30,31,32,33])
        def reject_history(action,table,column,database,source):
            return sqlite3.SQLITE_DENY if action==sqlite3.SQLITE_READ and table in ('results','result_sources','result_facts','result_grants','swimmer_meets') else sqlite3.SQLITE_OK
        self.connection.execute('DELETE FROM team_roster_members')
        self.connection.set_authorizer(reject_history)
        try:
            self.assertEqual(fetch_relay_rows(self.connection,gender='F',age_group='15-16',distance=50,course_aliases=('Y',)),[])
        finally:
            self.connection.set_authorizer(None)
