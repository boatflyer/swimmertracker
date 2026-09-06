import json
import sqlite3
from datetime import UTC, datetime

import pytest

from imports.models import PARSER_VERSION, ParsedMeetBundle
from imports.repository import enqueue_job, fetch_job, transition_job
from imports.service import file_sha256
from imports.worker import process_next, worker_lock
from infra.database import connect_results_db
from infra.transactions import transaction
from tests.test_cleanup_workflows import populated, source_file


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
        transition_job(connection,'fmc',job['job_id'],action='confirm',decisions={'planned_meet_id_0':'new'},timestamp='2026-09-06')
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
        transition_job(connection,'fmc',job['job_id'],action='confirm',decisions={'planned_meet_id_0':'new'},timestamp='2026-09-06')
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
    import io
    from bs4 import BeautifulSoup
    fixture,app,client=populated
    path=source_file(fixture)
    csrf=BeautifulSoup(client.get('/club/fmc/upload/').data,'html.parser').select_one('meta[name="swimresults-csrf-token"]')['content']
    response=client.post('/club/fmc/upload/',data={'csrf_token':csrf,'hy3_files':(io.BytesIO(path.read_bytes()),'queued.hy3')},headers={'X-Import-Upload':'1'})
    assert response.status_code==202
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    job=dict(connection.execute('SELECT * FROM import_jobs ORDER BY job_id DESC LIMIT 1').fetchone())
    assert job['status']=='uploaded' and job['artifact_json'] is None
    assert client.get(response.json['location']).status_code==200
    process_next(fixture.db_path)
    assert b'Atomic Invite' in client.get(response.json['location']).data
    with transaction(connection):
        transition_job(connection,'fmc',job['job_id'],action='confirm',decisions={},timestamp='2026-09-06')
    process_next(fixture.db_path)
    from pathlib import Path
    Path(job['source_file']).unlink()
    assert client.post(f"/club/fmc/upload/jobs/{job['job_id']}/reprocess",data={'csrf_token':csrf}).status_code==302
    process_next(fixture.db_path)
    assert fetch_job(connection,'fmc',job['job_id'])['status']=='needs_review'
    # Status is available by ID even after the latest-page window changes.
    data=client.get(f"/club/fmc/api/query/import.jobs?job_id={job['job_id']}").json['data']
    assert data['jobs'][0]['job_id']==job['job_id']
    assert 'artifact_json' not in data['jobs'][0]
    connection.close()
