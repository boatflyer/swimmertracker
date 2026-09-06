import io
from uuid import uuid4

from bs4 import BeautifulSoup

from imports.worker import process_next
from infra.database import connect_results_db
from tests.test_cleanup_workflows import populated, source_file

BASE='/club/fmc/api/v1/meet-results/submissions'


def headers(client, **extra):
    token=BeautifulSoup(client.get('/club/fmc/upload/').data,'html.parser').select_one('meta[name="swimresults-csrf-token"]')['content']
    return {'X-CSRF-Token':token,'Idempotency-Key':uuid4().hex,**extra}


def upload(client, contents, hdr=None):
    return client.post(BASE,data={'files':(io.BytesIO(contents),'results.hy3')},headers=hdr or headers(client))


def test_stopped_worker_upload_review_confirmation_and_replay(populated):
    fixture,app,client=populated
    contents=source_file(fixture).read_bytes()
    key=headers(client)
    accepted=upload(client,contents,key)
    assert accepted.status_code==202,accepted.json
    assert accepted.json['error'] is None
    assert accepted.json['meta']['request_id']==accepted.headers['X-Request-ID']
    assert accepted.json['data']['worker']['available'] is False
    submission=accepted.json['data']['submissions'][0]
    assert submission['status']=='uploaded'
    assert upload(client,contents,key).json['data']['submissions']==[submission]
    assert upload(client,contents+b'\n',key).status_code==409
    assert process_next(fixture.db_path)
    review=client.get(f'{BASE}/{submission["id"]}/review')
    assert review.status_code==200,review.json
    assert 'birth_date' not in review.get_data(as_text=True)
    assert 'raw_record' not in review.get_data(as_text=True)
    revision=review.headers['ETag']
    assert client.post(f'{BASE}/{submission["id"]}/confirm',json={},headers=headers(client,**{'If-Match':'"stale"'})).status_code==412
    key=headers(client,**{'If-Match':revision})
    confirmation=client.post(f'{BASE}/{submission["id"]}/confirm',json={'create_meet':True},headers=key)
    assert confirmation.status_code==202,confirmation.json
    assert client.post(f'{BASE}/{submission["id"]}/confirm',json={'create_meet':True},headers=key).json['data']==confirmation.json['data']
    assert process_next(fixture.db_path)
    assert client.get(f'{BASE}/{submission["id"]}').json['data']['status']=='completed'
    assert client.get(BASE).json['data']['worker']['available'] is True
    c=connect_results_db(fixture.db_path,club_slug='fmc')
    assert c.execute('SELECT count(*) FROM import_attempts WHERE finished_at IS NOT NULL').fetchone()[0]==2
    c.close()


def test_cancelled_upload_can_restart_and_api_has_no_old_mutation_routes(populated):
    fixture,app,client=populated
    contents=source_file(fixture).read_bytes()
    item=upload(client,contents).json['data']['submissions'][0]
    assert client.post(f'{BASE}/{item["id"]}/cancel',json={},headers=headers(client)).status_code==202
    repeated=upload(client,contents)
    assert repeated.json['data']['submissions'][0]['id']==item['id']
    assert repeated.json['data']['submissions'][0]['status']=='uploaded'
    assert client.post('/club/fmc/upload/').status_code==405
    assert client.post('/club/fmc/api/imports').status_code==404
    assert client.post('/club/fmc/upload/confirm').status_code==404


def test_consistent_errors_scope_and_validation(populated):
    fixture,app,client=populated
    for response,status in [
        (client.get(BASE+'?limit=101'),400),
        (client.get(BASE+'/999999'),404),
        (client.post(BASE+'/1/cancel',json={},headers={'Idempotency-Key':uuid4().hex}),403),
        (client.post(BASE+'/1/cancel',data='[]',content_type='application/json',headers=headers(client)),400),
        (client.get('/club/rise/api/v1/meet-results/submissions'),403),
        (client.get('/api/v1/meet-results/submissions'),404),
    ]:
        assert response.status_code==status,response.json
        assert set(response.json)=={'data','error','meta'}
        assert response.json['error']['code']
        assert response.json['meta']['request_id']
    anonymous=app.test_client().get(BASE)
    assert anonymous.status_code==401
    assert anonymous.json['error']['code']=='unauthenticated'


def test_meet_commands_are_atomic_revision_checked_and_idempotent(populated):
    fixture,app,client=populated
    base='/club/fmc/api/v1/meets'
    key=headers(client)
    created=client.post(base,json={'name':'API Meet','start_date':'2026-10-01','course':'Y'},headers=key)
    assert created.status_code==201,created.json
    meet=created.json['data']
    replay=client.post(base,json={'name':'API Meet','start_date':'2026-10-01','course':'Y'},headers=key)
    assert replay.json['data']==meet
    key=headers(client,**{'If-Match':created.headers['ETag']})
    updated=client.patch(f'{base}/{meet["id"]}',json={'venue':'New pool'},headers=key)
    assert updated.status_code==200,updated.json
    assert client.get(f'{base}/{meet["id"]}').json['data']['venue']=='New pool'
    assert client.patch(f'{base}/{meet["id"]}',json={'venue':'New pool'},headers=key).json['data']==updated.json['data']
    stale=client.patch(f'{base}/{meet["id"]}',json={'venue':'Other pool'},headers=headers(client,**{'If-Match':created.headers['ETag']}))
    assert stale.status_code==412
    assert client.post('/club/fmc/meets',data={}).status_code==405
    assert client.post(f'/club/fmc/meets/{meet["id"]}',data={}).status_code==405
    assert client.get(base+'?limit=1').json['data']['meets']


def test_malformed_commands_and_pagination_return_json_errors(populated):
    fixture, app, client = populated
    response = client.post(BASE, data={}, content_type='multipart/form-data', headers=headers(client))
    assert response.status_code == 400
    assert response.json['error']['code'] == 'invalid_upload'
    for path in (BASE, '/club/fmc/api/v1/meets'):
        response = client.get(path + '?cursor=999999999999999999999999')
        assert response.status_code == 400
        assert response.json['error']['code'] == 'invalid_pagination'
    accepted = upload(client, source_file(fixture).read_bytes())
    job_id = accepted.json['data']['submissions'][0]['id']
    process_next(fixture.db_path)
    response = client.post(f'{BASE}/{job_id}/confirm', json={'mode': []}, headers=headers(client))
    assert response.status_code == 400
    assert response.json['error']['code'] == 'invalid_confirmation'


def test_batch_review_is_atomic_and_completed_files_leave_active_queue(populated):
    from imports.repository import submission_page
    fixture, app, client = populated
    ids = [upload(client, source_file(fixture, name=name).read_bytes()).json['data']['submissions'][0]['id']
           for name in ('First batch meet', 'Second batch meet')]
    while process_next(fixture.db_path):
        pass
    items = []
    for job_id in ids:
        review = client.get(f'{BASE}/{job_id}/review').json['data']
        assert any(row['default_decision'] == 'create' for row in review['review']['review_rows'])
        items.append({'id': job_id, 'revision': review['revision'], 'decision': {}})
    page = client.get('/club/fmc/upload/jobs').get_data(as_text=True)
    assert page.count('data-submission-id=') == 2
    assert 'Add all results' in page and 'currentReview ===' not in page
    original = items[1]['revision']
    items[1]['revision'] = 'stale'
    response = client.post(BASE + '/confirm', json={'submissions': items}, headers=headers(client))
    assert response.status_code == 412
    assert all(client.get(f'{BASE}/{job_id}').json['data']['status'] == 'needs_review' for job_id in ids)
    items[1]['revision'] = original
    key = headers(client)
    response = client.post(BASE + '/confirm', json={'submissions': items}, headers=key)
    assert response.status_code == 202
    assert client.post(BASE + '/confirm', json={'submissions': items}, headers=key).json['data'] == response.json['data']
    process_next(fixture.db_path)
    page = client.get('/club/fmc/upload/jobs').get_data(as_text=True)
    assert 'Results added' not in page
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    rows = submission_page(connection, 'fmc', after=0, limit=100)
    assert rows and all('artifact_json' not in row and 'preview_json' not in row for row in rows)
    connection.close()
    while process_next(fixture.db_path):
        pass
    assert 'Files in progress' not in client.get('/club/fmc/upload/').get_data(as_text=True)


def test_worker_process_and_lease_recovery(populated):
    import subprocess
    import sys
    fixture,app,client=populated
    response=upload(client,source_file(fixture).read_bytes())
    job_id=response.json['data']['submissions'][0]['id']
    connection=connect_results_db(fixture.db_path,club_slug='fmc')
    connection.execute("UPDATE import_jobs SET status='parsing',lease_token='lost',lease_until=0 WHERE job_id=?",(job_id,))
    connection.commit()
    completed=subprocess.run([sys.executable,'-m','imports.worker','--db',str(fixture.db_path),'--once'],capture_output=True,timeout=30)
    assert completed.returncode==0
    assert client.get(f'{BASE}/{job_id}').json['data']['status']=='needs_review'
    review=client.get(f'{BASE}/{job_id}/review')
    assert client.post(f'{BASE}/{job_id}/confirm',json={},headers=headers(client,**{'If-Match':review.headers['ETag']})).status_code==202
    completed=subprocess.run([sys.executable,'-m','imports.worker','--db',str(fixture.db_path),'--once'],capture_output=True,timeout=30)
    assert completed.returncode==0
    assert client.get(f'{BASE}/{job_id}').json['data']['status']=='completed'
    connection.close()


def test_source_and_result_history_survive_failed_reprocessing(populated):
    fixture,app,client=populated
    response=upload(client,source_file(fixture).read_bytes())
    job_id=response.json['data']['submissions'][0]['id']
    process_next(fixture.db_path)
    review=client.get(f'{BASE}/{job_id}/review')
    client.post(f'{BASE}/{job_id}/confirm',json={},headers=headers(client,**{'If-Match':review.headers['ETag']}))
    process_next(fixture.db_path)
    c=connect_results_db(fixture.db_path,club_slug='fmc')
    before=c.execute('SELECT count(*) FROM results').fetchone()[0]
    client.post(f'{BASE}/{job_id}/reprocess',json={},headers=headers(client))
    process_next(fixture.db_path)
    review=client.get(f'{BASE}/{job_id}/review')
    client.post(f'{BASE}/{job_id}/confirm',json={},headers=headers(client,**{'If-Match':review.headers['ETag']}))
    c.execute("CREATE TRIGGER fail_reprocessing BEFORE INSERT ON result_sources BEGIN SELECT RAISE(ABORT,'failure'); END")
    process_next(fixture.db_path)
    assert client.get(f'{BASE}/{job_id}').json['data']['status']=='failed'
    assert c.execute('SELECT count(*) FROM results').fetchone()[0]==before
    c.close()


def test_api_migration_preserves_populated_results_and_translates_saved_commands(populated):
    import json
    from infra.schema import migrate_database
    fixture,app,client=populated
    item=upload(client,source_file(fixture).read_bytes()).json['data']['submissions'][0]
    c=connect_results_db(fixture.db_path,club_slug='fmc')
    before=[tuple(row) for row in c.execute('SELECT * FROM result_facts ORDER BY result_id')]
    legacy={'mode_0':'club','planned_meet_id_0':'new','decision_0_FMC:42':'match:1','_reviewed_by':'reviewer'}
    c.execute('UPDATE import_jobs SET decisions_json=? WHERE job_id=?',(json.dumps(legacy),item['id']))
    for table in ('api_commands','import_attempts','import_worker_status'):
        c.execute('DROP TABLE '+table)
    c.execute('DELETE FROM schema_version WHERE version=30')
    c.commit()
    assert migrate_database(c)==1
    assert [tuple(row) for row in c.execute('SELECT * FROM result_facts ORDER BY result_id')]==before
    decision=json.loads(c.execute('SELECT decisions_json FROM import_jobs WHERE job_id=?',(item['id'],)).fetchone()[0])
    assert decision=={'mode':'club','planned_meet_id':None,'create_meet':True,'decisions':{'FMC:42':'match:1'},'reviewed_by':'reviewer'}
    assert not c.execute('PRAGMA foreign_key_check').fetchall()
    c.close()
