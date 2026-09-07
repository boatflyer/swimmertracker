import json
import sqlite3
from datetime import UTC, datetime

import pytest

from swimresults.imports.models import PARSER_VERSION, ParsedMeetBundle
from swimresults.imports.repository import enqueue_job, fetch_job, transition_job
from swimresults.imports.service import file_sha256
from swimresults.imports.worker import process_next, worker_lock
from swimresults.platform.database import connect_results_db
from swimresults.platform.transactions import transaction
from tests.test_cleanup_workflows import populated, source_file


def test_heartbeat_closes_its_connection(populated, monkeypatch):
    from swimresults.imports.worker import _heartbeat

    fixture, _, _ = populated
    connections = []
    connect = sqlite3.connect

    def tracked_connect(*args, **kwargs):
        connection = connect(*args, **kwargs)
        connections.append(connection)
        return connection

    class StopAfterUpdate:
        calls = 0

        def wait(self, seconds):
            assert seconds == 20
            self.calls += 1
            return self.calls > 1

    monkeypatch.setattr(sqlite3, 'connect', tracked_connect)
    _heartbeat(fixture.db_path, {'job_id': -1, 'lease_token': 'test'}, StopAfterUpdate())
    assert len(connections) == 1
    with pytest.raises(sqlite3.ProgrammingError, match='closed'):
        connections[0].execute('SELECT 1')
    with connect(fixture.db_path) as connection:
        assert connection.execute('SELECT heartbeat_at FROM import_worker_status WHERE worker_id=?', ('primary',)).fetchone()[0] > 0
    connection.close()


def enqueue(connection, path):
    with transaction(connection):
        return enqueue_job(connection, namespace='fmc', path=path, source_hash=file_sha256(path),
            parser_version=PARSER_VERSION, actor='test', context={'team_codes':['FMC']},
            timestamp=datetime.now(UTC).isoformat())


def test_parse_once_review_apply_and_duplicate_submission(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    job = enqueue(connection,path)
    assert enqueue(connection,path)['job_id'] == job['job_id']
    assert process_next(fixture.db_path)
    job = fetch_job(connection,'fmc',job['job_id'])
    assert job['status'] == 'needs_review'
    assert len(ParsedMeetBundle.loads(job['artifact_json']).results) == 1
    path.unlink()
    with transaction(connection):
        transition_job(connection,'fmc',job['job_id'],action='confirm',decisions={'create_meet':True},timestamp='2026-09-06')
    before = connection.execute('SELECT count(*) FROM results').fetchone()[0]
    assert process_next(fixture.db_path)
    job = fetch_job(connection,'fmc',job['job_id'])
    assert job['status'] == 'completed', job['error_message']
    assert {'parse_ms','matching_ms','db_wait_ms','apply_ms'} <= json.loads(job['timings_json']).keys()
    assert connection.execute('SELECT count(*) FROM results').fetchone()[0] == before + 1
    assert not process_next(fixture.db_path)
    assert fetch_job(connection,'rise',job['job_id']) is None
    connection.close()


def test_expired_lease_recovers_and_failed_write_rolls_back(populated):
    fixture, app, client = populated
    path = source_file(fixture)
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    job = enqueue(connection,path)
    with transaction(connection):
        connection.execute("UPDATE import_jobs SET status='parsing',lease_token='dead',lease_until=0 WHERE job_id=?",(job['job_id'],))
    process_next(fixture.db_path)
    with transaction(connection):
        transition_job(connection,'fmc',job['job_id'],action='confirm',decisions={'create_meet':True},timestamp='2026-09-06')
        connection.execute("CREATE TRIGGER failed_write BEFORE INSERT ON result_sources BEGIN SELECT RAISE(ABORT,'failure'); END")
    before = connection.execute('SELECT count(*) FROM swimmers').fetchone()[0]
    process_next(fixture.db_path)
    assert fetch_job(connection,'fmc',job['job_id'])['status']=='failed'
    assert connection.execute('SELECT count(*) FROM swimmers').fetchone()[0] == before
    with transaction(connection):
        connection.execute('DROP TRIGGER failed_write')
        transition_job(connection,'fmc',job['job_id'],action='retry',decisions={},timestamp='2026-09-06')
    process_next(fixture.db_path)
    assert fetch_job(connection,'fmc',job['job_id'])['status']=='completed'
    connection.close()


def test_cancel_and_single_worker_lock(populated):
    fixture, app, client = populated
    connection = connect_results_db(fixture.db_path,club_slug='fmc')
    job = enqueue(connection,source_file(fixture))
    with transaction(connection):
        transition_job(connection,'fmc',job['job_id'],action='cancel',decisions={},timestamp='2026-09-06')
    assert not process_next(fixture.db_path)
    with worker_lock(fixture.db_path):
        with pytest.raises(RuntimeError):
            with worker_lock(fixture.db_path):
                pass
    connection.close()


def test_http_upload_returns_before_parsing_and_recovers_review_without_source(populated):
    from tests.test_submission_api import upload, headers, BASE
    fixture, app, client = populated
    response = upload(client, source_file(fixture).read_bytes())
    assert response.status_code == 202
    job_id = response.json['data']['submissions'][0]['id']
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    job = fetch_job(connection, 'fmc', job_id)
    assert job['status'] == 'uploaded' and job['artifact_json'] is None
    assert process_next(fixture.db_path)
    with transaction(connection):
        transition_job(connection,'fmc',job_id,action='confirm',decisions={},timestamp='2026-09-06')
    process_next(fixture.db_path)
    from pathlib import Path
    Path(job['source_file']).unlink()
    assert client.post(f'{BASE}/{job_id}/reprocess',json={},headers=headers(client)).status_code == 202
    process_next(fixture.db_path)
    assert fetch_job(connection,'fmc',job_id)['status'] == 'needs_review'
    assert client.get(f'{BASE}/{job_id}').json['data']['id'] == job_id
    connection.close()
