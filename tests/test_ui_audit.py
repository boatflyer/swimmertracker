import gzip
from bs4 import BeautifulSoup
import pytest
from swimresults.runtime.factory import create_app
from tests import test_webapp as fixtures


@pytest.fixture
def workspace():
    fixture = fixtures.WebAppTests(methodName='runTest')
    fixture.setUp()
    app = create_app(fixture.db_path)
    app.config['TESTING'] = True
    client = app.test_client()
    yield fixture, client
    fixture.tearDown()


def test_public_recovery_and_lean_assets(workspace):
    fixture, client = workspace
    page = client.get('/login')
    soup = BeautifulSoup(page.data, 'html.parser')
    local_scripts = [node['src'] for node in soup.select('script[src]') if node['src'].startswith('/static/')]
    assert local_scripts == ['/static/lib.js', '/static/auth.js']
    assert not soup.select('link[href="/static/sheet.css"]')
    recovery = client.get('/forgot-password')
    assert recovery.status_code == 200
    assert b'/club/fmc/forgot-password' in recovery.data
    missing = client.get('/not-a-real-page')
    assert missing.status_code == 404 and b'Page not found' in missing.data
    fixture._coach_login(client)
    page = client.get('/club/fmc/relays')
    soup = BeautifulSoup(page.data, 'html.parser')
    assert soup.select_one('select[x-model="course"]')
    assert not soup.select_one('select[x-model="season"]')
    assert b'All seasons' in page.data or b'all seasons' in page.data


def test_browser_build_gate_blocks_outdated_async_mutations(workspace):
    fixture, client = workspace
    fixture._coach_login(client)
    page = client.get('/club/fmc/meets')
    build = page.headers['X-Swimresults-Build']
    soup = BeautifulSoup(page.data, 'html.parser')
    assert soup.select_one('meta[name="swimresults-build"]')['content'] == build
    assert client.head('/health').headers['X-Swimresults-Build'] == build

    browser_headers = {'Sec-Fetch-Site': 'same-origin', 'Sec-Fetch-Mode': 'cors'}
    path = '/club/fmc/api/v1/personal-bests'
    stale = client.post(path, json={}, headers=browser_headers)
    assert stale.status_code == 409
    assert stale.json['error']['code'] == 'client_outdated'
    mismatched = client.post(path, json={}, headers={**browser_headers, 'X-Swimresults-Build': 'old-build'})
    assert mismatched.status_code == 409
    current = client.post(path, json={}, headers={**browser_headers, 'X-Swimresults-Build': build})
    assert current.status_code == 403

    regular_form = client.post('/logout', headers={'Sec-Fetch-Site': 'same-origin', 'Sec-Fetch-Mode': 'navigate'})
    assert regular_form.status_code != 409


def test_reference_revalidation_and_compression_preserve_private_policy(workspace):
    fixture, client = workspace
    fixture._coach_login(client)
    path = '/club/fmc/api/v1/standards'
    plain = client.get(path)
    compressed = client.get(path, headers={'Accept-Encoding': 'gzip'})
    assert plain.status_code == compressed.status_code == 200
    assert compressed.headers['Content-Encoding'] == 'gzip'
    import json
    assert json.loads(gzip.decompress(compressed.data))['data'] == plain.json['data']
    assert len(compressed.data) < len(plain.data) / 3
    assert compressed.headers['Cache-Control'] == 'private, no-cache'
    cached = client.get(path, headers={'If-None-Match': compressed.headers['ETag'], 'Accept-Encoding': 'gzip'})
    assert cached.status_code == 304 and not cached.data
    assert client.get('/club/fmc/api/v1/athletes').headers['Cache-Control'] == 'private, no-store'
    static = client.get('/static/results.js', headers={'Accept-Encoding': 'gzip'})
    assert static.headers['Content-Encoding'] == 'gzip'
    assert gzip.decompress(static.data) == client.get('/static/results.js').data
    assert 'Content-Encoding' not in client.get('/login', headers={'Accept-Encoding': 'gzip'}).headers
    client.post('/logout')


def test_meet_detail_counts_effective_entries_and_links_result_context(workspace):
    from urllib.parse import urlparse, parse_qs
    from swimresults.platform.database import connect_results_db
    from swimresults.meets.repository import create_planned_meet, link_imported_meet
    from swimresults.meets.service import validate_meet_form
    fixture, client = workspace
    fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1, 2))
    fixture._coach_login(client)
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    meet_id = create_planned_meet(connection, validate_meet_form({'name':'Audit meet', 'start_date':'2026-03-01', 'course':'Y'}, timestamp='2026-09-07', actor='test'))
    result_meet_id, source = connection.execute('SELECT meet_id, source_url FROM results WHERE swimmer_id=1 LIMIT 1').fetchone()
    link_imported_meet(connection, planned_meet_id=meet_id, imported_meet_id=result_meet_id,
        source_file=source, linked_at='2026-09-07', actor='test')
    connection.commit()
    connection.close()
    data = client.get(f'/club/fmc/api/v1/meets/{meet_id}/entry-sheet').json['data']
    assert data['entries']
    detail = BeautifulSoup(client.get(f'/club/fmc/meets/{meet_id}').data, 'html.parser')
    count = detail.find('span', string='Entries').parent.find('strong')
    assert int(count.text) == len(data['entries'])
    link = detail.find('a', string='Open results')
    params = parse_qs(urlparse(link['href']).query)
    assert params['planned_meet_id'] == [str(meet_id)]
    assert params['meet_id'] == [str(result_meet_id)]
    assert params['roster_key'] == params['result_season_key'] == ['29:short']


def test_roster_confirmation_is_signed_and_does_not_write_before_review(workspace):
    import io
    from swimresults.athletes.rosters.service import current_season_defaults
    from swimresults.platform.database import connect_results_db
    fixture, client = workspace
    fixture._coach_login(client)
    defaults = current_season_defaults()
    path = '/club/fmc/current-season/setup'
    csrf = fixture._csrf_token(client, path)
    preview = client.post(path, data={'csrf_token':csrf, 'mode':'upload',
        'season_id':defaults['season_id'], 'course_type':defaults['course_type'],
        'roster_file':(io.BytesIO(b'First Name,Last Name,DOB,Gender,USA Swimming ID\nReview,Swimmer,2013-01-01,F,REVIEW1234567\n'), 'review.csv')})
    assert preview.status_code == 200
    soup = BeautifulSoup(preview.data, 'html.parser')
    fields = {node['name']:node.get('value','') for node in soup.select('input[type="hidden"]')}
    connection = connect_results_db(fixture.db_path, club_slug='fmc')
    assert connection.execute("SELECT COUNT(*) FROM swimmers WHERE usaswimming_id='REVIEW1234567'").fetchone()[0] == 0
    tampered = {**fields, 'review_token':fields['review_token']+'x'}
    assert client.post(path, data=tampered).status_code == 400
    assert client.post(path, data={**fields, 'csrf_token':'invalid'}).status_code == 400
    assert connection.execute("SELECT COUNT(*) FROM swimmers WHERE usaswimming_id='REVIEW1234567'").fetchone()[0] == 0
    assert client.post(path, data=fields).status_code == 302
    assert connection.execute("SELECT COUNT(*) FROM swimmers WHERE usaswimming_id='REVIEW1234567'").fetchone()[0] == 1
    connection.close()


def test_readable_upload_names_and_unambiguous_dates():
    from swimresults.shared.paths import original_upload_name
    from swimresults.access.context import format_datetime_label
    assert original_upload_name('20260907T123456123456-01-abcdef012345-Meet Results.hy3') == 'Meet Results.hy3'
    assert original_upload_name('20260411T020949-01-Meet_Results.hy3') == 'Meet_Results.hy3'
    assert original_upload_name('Meet Results.mdb') == 'Meet Results.mdb'
    assert '2026' in format_datetime_label('2026-09-07T12:30:00+00:00')
    assert 'UTC' in format_datetime_label('2026-09-07T12:30:00+00:00')
    assert 'timezone unspecified' in format_datetime_label('2026-09-07T12:30:00')
