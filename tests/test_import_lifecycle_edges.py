"""User outcomes across submission, meet deletion, and result-history boundaries."""
from contextlib import closing
import io
from pathlib import Path

from bs4 import BeautifulSoup
import pytest

from swimresults.imports.worker import process_next
from swimresults.platform.database import connect_results_db
from tests.test_cleanup_workflows import populated, source_file
from tests.test_submission_api import BASE, headers


def submit(client, *contents):
    response = client.post(BASE, data={'create_meet': '1', 'files': [
        (io.BytesIO(content), 'results.hy3') for content in contents
    ]}, headers=headers(client))
    assert response.status_code == 202, response.json
    return response.json['data']


def drain(fixture):
    for _ in range(100):
        if not process_next(fixture.db_path):
            return
    pytest.fail('Processing did not drain after 100 stages')


def confirm(client, job_id):
    review = client.get(f'{BASE}/{job_id}/review')
    assert review.status_code == 200, review.json
    command = {'create_meet': True, 'decisions': {
        row['source_key']: row['default_decision'] for row in review.json['data']['review']['review_rows']}}
    receipt_headers = headers(client, **{'If-Match': review.headers['ETag']})
    response = client.post(f'{BASE}/{job_id}/confirm', json=command, headers=receipt_headers)
    assert response.status_code == 202, response.json
    return command, receipt_headers


def import_file(fixture, client, contents):
    job_id = submit(client, contents)['submissions'][0]['id']
    drain(fixture)
    confirm(client, job_id)
    drain(fixture)
    return job_id


def saved(fixture, job_id):
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        return dict(c.execute('SELECT * FROM import_jobs WHERE job_id=?', (job_id,)).fetchone())


def delete_import_meet(fixture, client, job_id):
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        meet_id = c.execute('SELECT planned_meet_id FROM import_runs WHERE import_run_id=?',
                            (saved(fixture, job_id)['completed_run_id'],)).fetchone()[0]
    assert meet_id is not None
    response = client.post(f'/club/fmc/meets/{meet_id}/delete', headers=headers(client))
    assert response.status_code == 302
    return meet_id


def assert_history(fixture, client, expected):
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        swimmers = c.execute("SELECT swimmer_id FROM swimmers WHERE usaswimming_id='ATOMIC12345678'").fetchall()
        assert len(swimmers) == 1, 'Import cycles must retain one durable swimmer identity'
        swimmer_id = swimmers[0][0]
        rows = c.execute('SELECT time_seconds FROM results WHERE swimmer_id=?', (swimmer_id,)).fetchall()
        assert sorted(row[0] for row in rows) == sorted(expected)
    detail = client.get(f'/club/fmc/api/v1/athletes/{swimmer_id}?include=history,standards')
    assert detail.status_code == 200
    for rows in (detail.json['data']['results'], detail.json['data']['history']['swims']):
        assert sorted(row['time_seconds'] for row in rows) == sorted(expected)


def test_three_delete_restore_cycles_preserve_identity_and_exact_history(populated):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    job_id = import_file(fixture, client, contents)
    for _ in range(3):
        assert_history(fixture, client, [61.25])
        delete_import_meet(fixture, client, job_id)
        assert_history(fixture, client, [])
        batch = submit(client, contents)
        assert batch['submissions'][0]['id'] == job_id
        drain(fixture)
        assert_history(fixture, client, [])
        confirm(client, job_id)
        drain(fixture)
    assert_history(fixture, client, [61.25])
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 1


def test_mixed_batch_reviews_only_deleted_cancelled_and_new_files(populated):
    fixture, _, client = populated
    files = [source_file(fixture, name=f'Mixed {i}', seconds=61+i).read_bytes() for i in range(4)]
    intact = import_file(fixture, client, files[0])
    deleted = import_file(fixture, client, files[1])
    delete_import_meet(fixture, client, deleted)
    cancelled = submit(client, files[2])['submissions'][0]['id']
    drain(fixture)
    assert client.post(f'{BASE}/{cancelled}/cancel', json={}, headers=headers(client)).status_code == 202
    batch = submit(client, *files)
    drain(fixture)
    page = client.get(batch['location'], follow_redirects=True)
    panels = BeautifulSoup(page.data, 'html.parser').select('[data-submission-id]')
    pending = {int(panel['data-submission-id']) for panel in panels}
    assert len(pending) == 3 and intact not in pending
    assert {deleted, cancelled} <= pending
    assert_history(fixture, client, [61])
    for job_id in sorted(pending):
        confirm(client, job_id)
        drain(fixture)
    assert_history(fixture, client, [61, 62, 63, 64])
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name LIKE 'Mixed %'").fetchone()[0] == 4


@pytest.mark.parametrize('cancel_stage', ['uploaded', 'needs_review', 'ready'])
def test_cancel_before_application_never_adds_a_meet_or_time(populated, cancel_stage):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    job_id = submit(client, contents)['submissions'][0]['id']
    if cancel_stage != 'uploaded':
        drain(fixture)
    if cancel_stage == 'ready':
        confirm(client, job_id)
    assert client.post(f'{BASE}/{job_id}/cancel', json={}, headers=headers(client)).status_code == 202
    drain(fixture)
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 0
        assert c.execute('SELECT count(*) FROM results WHERE source_url=?', (saved(fixture, job_id)['source_file'],)).fetchone()[0] == 0
    restarted = submit(client, contents)['submissions'][0]
    assert restarted['id'] == job_id and not restarted['is_approved']
    drain(fixture)
    confirm(client, job_id)
    drain(fixture)
    assert_history(fixture, client, [61.25])


def test_old_confirmation_receipt_cannot_approve_a_new_review_cycle(populated):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    job_id = submit(client, contents)['submissions'][0]['id']
    drain(fixture)
    command, receipt = confirm(client, job_id)
    drain(fixture)
    delete_import_meet(fixture, client, job_id)
    submit(client, contents)
    drain(fixture)
    client.post(f'{BASE}/{job_id}/confirm', json=command, headers=receipt)
    drain(fixture)
    current = client.get(f'{BASE}/{job_id}').json['data']
    assert current['status'] == 'needs_review' and not current['is_approved']
    assert_history(fixture, client, [])
    confirm(client, job_id)
    drain(fixture)
    assert_history(fixture, client, [61.25])


def test_reupload_deleted_import_recovers_when_original_file_is_missing(populated):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    job_id = import_file(fixture, client, contents)
    original = saved(fixture, job_id)
    delete_import_meet(fixture, client, job_id)
    Path(original['source_file']).unlink()
    submit(client, contents)
    drain(fixture)
    confirm(client, job_id)
    drain(fixture)
    assert_history(fixture, client, [61.25])
    replacement = saved(fixture, job_id)
    assert Path(replacement['source_file']).is_file()
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute('SELECT count(*) FROM identity_evidence WHERE source_file=?', (replacement['source_file'],)).fetchone()[0] == 1


def test_same_filename_and_repeated_content_does_not_duplicate_meets(populated):
    fixture, _, client = populated
    first = source_file(fixture, name='Filename First', seconds=61).read_bytes()
    second = source_file(fixture, name='Filename Second', seconds=62).read_bytes()
    batch = submit(client, first, second, first)
    drain(fixture)
    page = client.get(batch['location'])
    assert page.status_code == 200
    panels = BeautifulSoup(page.data, 'html.parser').select('[data-submission-id]')
    assert len(panels) == 2
    for panel in panels:
        confirm(client, int(panel['data-submission-id']))
        drain(fixture)
    assert_history(fixture, client, [61, 62])
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name LIKE 'Filename %'").fetchone()[0] == 2


def test_cancelling_reprocess_preserves_previously_applied_history(populated):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    job_id = import_file(fixture, client, contents)
    assert client.post(f'{BASE}/{job_id}/reprocess', json={}, headers=headers(client)).status_code == 202
    drain(fixture)
    assert client.post(f'{BASE}/{job_id}/cancel', json={}, headers=headers(client)).status_code == 202
    drain(fixture)
    assert_history(fixture, client, [61.25])
    submit(client, contents)
    drain(fixture)
    confirm(client, job_id)
    drain(fixture)
    assert_history(fixture, client, [61.25])


def test_reopen_uses_retained_artifact_and_remembers_decisions_without_source(populated):
    fixture, _, client = populated
    job_id = import_file(fixture, client, source_file(fixture).read_bytes())
    original = saved(fixture, job_id)
    original_artifact = original['artifact_json']
    original_decisions = original['decisions_json']
    Path(original['source_file']).unlink()

    response = client.post(
        f'{BASE}/{job_id}/reopen', json={}, headers=headers(client)
    )

    assert response.status_code == 202
    assert response.json['data']['status'] == 'needs_review'
    drain(fixture)
    reopened = saved(fixture, job_id)
    assert reopened['status'] == 'needs_review'
    assert reopened['artifact_json'] == original_artifact
    assert reopened['decisions_json'] == original_decisions
    review = client.get(f'{BASE}/{job_id}/review').json['data']['review']
    assert review['remembered_create_meet'] is True
    assert all(row['default_decision'] for row in review['review_rows'])
    assert_history(fixture, client, [61.25])


def test_deleted_saved_review_does_not_claim_results_are_still_saved(populated):
    fixture, _, client = populated
    job_id = import_file(fixture, client, source_file(fixture).read_bytes())
    filename = Path(saved(fixture, job_id)['source_file']).name
    delete_import_meet(fixture, client, job_id)
    page = client.get('/club/fmc/upload/review/' + filename)
    assert page.status_code == 200
    visible = BeautifulSoup(page.data, 'html.parser').get_text(' ', strip=True).lower()
    assert 'deleted' in visible or 'removed' in visible, 'A historical review must explain that its meet/results were removed'
    assert_history(fixture, client, [])


def test_confirmation_rejects_a_meet_deleted_while_review_was_open(populated):
    fixture, _, client = populated
    original = import_file(fixture, client, source_file(fixture).read_bytes())
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        target = c.execute('SELECT planned_meet_id FROM import_runs WHERE import_run_id=?',
                           (saved(fixture, original)['completed_run_id'],)).fetchone()[0]
    second = submit(client, source_file(fixture, name='Later file', seconds=59).read_bytes())['submissions'][0]['id']
    drain(fixture)
    review = client.get(f'{BASE}/{second}/review')
    delete_import_meet(fixture, client, original)
    response = client.post(f'{BASE}/{second}/confirm', json={'planned_meet_id': target},
        headers=headers(client, **{'If-Match': review.headers['ETag']}))
    assert response.status_code in {400, 409, 412, 422}, 'Reject a missing target before approving work that cannot succeed'
    assert client.get(f'{BASE}/{second}').json['data']['status'] == 'needs_review'
    assert_history(fixture, client, [])


def test_failed_application_retry_writes_exactly_one_time_and_one_meet(populated):
    fixture, _, client = populated
    job_id = submit(client, source_file(fixture).read_bytes())['submissions'][0]['id']
    drain(fixture)
    confirm(client, job_id)
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        c.execute("CREATE TRIGGER reject_edge_import BEFORE INSERT ON result_sources BEGIN SELECT RAISE(ABORT,'injected storage failure'); END")
        c.commit()
    drain(fixture)
    assert client.get(f'{BASE}/{job_id}').json['data']['status'] == 'failed'
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM swimmers WHERE usaswimming_id='ATOMIC12345678'").fetchone()[0] == 0
        c.execute('DROP TRIGGER reject_edge_import')
        c.commit()
    assert client.post(f'{BASE}/{job_id}/retry', json={}, headers=headers(client)).status_code == 202
    drain(fixture)
    assert_history(fixture, client, [61.25])
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 1


@pytest.mark.parametrize('action', ['cancel', 'reopen', 'reprocess', 'confirm'])
def test_other_club_cannot_change_an_existing_submission(populated, action):
    fixture, _, client = populated
    job_id = import_file(fixture, client, source_file(fixture).read_bytes())
    before = saved(fixture, job_id)
    response = client.post(f'/club/rise/api/v1/meet-results/submissions/{job_id}/{action}',
                           json={}, headers=headers(client))
    assert response.status_code in {401, 403, 404}
    drain(fixture)
    assert saved(fixture, job_id) == before
    assert_history(fixture, client, [61.25])


def test_rejected_batch_leaves_no_jobs_or_uploaded_files(populated):
    fixture, _, client = populated
    contents = source_file(fixture).read_bytes()
    directory = fixture.db_path.parent / 'hy3_uploads' / 'fmc'
    before = {path.name for path in directory.iterdir() if path.is_file()}
    response = client.post(BASE, data={'files': [
        (io.BytesIO(contents), 'valid.hy3'), (io.BytesIO(b'unsupported'), 'invalid.exe')
    ]}, headers=headers(client))
    assert response.status_code == 400
    drain(fixture)
    assert {path.name for path in directory.iterdir() if path.is_file()} == before
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute('SELECT count(*) FROM import_jobs').fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 0


def test_unknown_source_decision_cannot_partially_apply_valid_results(populated):
    fixture, _, client = populated
    job_id = submit(client, source_file(fixture).read_bytes())['submissions'][0]['id']
    drain(fixture)
    review = client.get(f'{BASE}/{job_id}/review')
    decisions = {row['source_key']: row['default_decision'] for row in review.json['data']['review']['review_rows']}
    decisions['not-in-this-file'] = 'create'
    response = client.post(f'{BASE}/{job_id}/confirm', json={'create_meet': True, 'decisions': decisions},
        headers=headers(client, **{'If-Match': review.headers['ETag']}))
    assert response.status_code == 400
    drain(fixture)
    assert client.get(f'{BASE}/{job_id}').json['data']['status'] == 'needs_review'
    with closing(connect_results_db(fixture.db_path, club_slug='fmc')) as c:
        assert c.execute("SELECT count(*) FROM swimmers WHERE usaswimming_id='ATOMIC12345678'").fetchone()[0] == 0
        assert c.execute("SELECT count(*) FROM planned_meets WHERE name='Atomic Invite'").fetchone()[0] == 0
    confirm(client, job_id)
    drain(fixture)
    assert_history(fixture, client, [61.25])
