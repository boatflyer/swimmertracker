import gzip
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs
from bs4 import BeautifulSoup
import pytest
from swimresults.runtime.factory import create_app
from tests import test_webapp as fixtures
from tests._test_data import connect_test_db


@pytest.fixture
def workspace():
    fixture = fixtures.WebAppTests(methodName='runTest')
    fixture.setUp()
    app = create_app(fixture.db_path)
    app.config['TESTING'] = True
    client = app.test_client()
    yield fixture, client
    fixture.tearDown()


@pytest.mark.parametrize('expiration', ['never', '30d'])
def test_parent_cookie_survives_coach_timeout_and_browser_restart_until_link_ends(workspace, expiration):
    fixture, coach = workspace
    fixture._coach_login(coach)
    app = coach.application
    serializer = app.session_interface.get_signing_serializer(app)
    cookie_name = app.config['SESSION_COOKIE_NAME']
    coach_data = serializer.loads(coach.get_cookie(cookie_name).value)
    csrf = fixture._csrf_token(coach, '/club/fmc/share-links')
    response = coach.post('/club/fmc/share-links', data={
        'csrf_token': csrf, 'label': 'Persistent family', 'expires_option': expiration,
        'share_scope': 'results_page', 'allowed_gender': 'F',
    })
    assert response.status_code == 303
    page = coach.get(response.location)
    soup = BeautifulSoup(page.data, 'html.parser')
    link = next(node['href'] for node in soup.select('a[href]') if '/share/access/' in node['href'])
    parent = app.test_client()
    activated = parent.get(link)
    assert activated.status_code == 302
    data = serializer.loads(parent.get_cookie(cookie_name).value)
    assert data['auth_role'] == 'parent'
    connection = connect_test_db(fixture.db_path)
    try:
        row = connection.execute('SELECT expires_at FROM share_links WHERE share_link_id=?', (data['share_link_id'],)).fetchone()
        expiry = SimpleCookie(activated.headers['Set-Cookie'])[cookie_name]['expires']
        cookie_expiry = parsedate_to_datetime(expiry)
        if expiration == 'never':
            assert row[0] is None
            assert 399 < (cookie_expiry - datetime.now(UTC)).total_seconds() / 86400 <= 400
        else:
            assert cookie_expiry == datetime.fromisoformat(row[0]).replace(microsecond=0)

        eight_days_ago = int((datetime.now(UTC) - timedelta(days=8)).timestamp())
        with patch('itsdangerous.timed.TimestampSigner.get_timestamp', return_value=eight_days_ago):
            old_parent_cookie = serializer.dumps(data)
            old_coach_cookie = serializer.dumps(coach_data)
        restarted = app.test_client()
        restarted.set_cookie(cookie_name, old_parent_cookie)
        results = restarted.get('/club/fmc/api/v1/athletes')
        assert results.status_code == 200
        assert results.json['data']['swimmers']
        assert all(swimmer['gender'] == 'F' for swimmer in results.json['data']['swimmers'])
        assert restarted.get('/club/fmc/upload/').status_code == 403
        assert restarted.post('/club/fmc/api/v1/meet-results/submissions', json={}).status_code == 403
        assert restarted.get('/club/rise/api/v1/athletes').status_code != 200
        assert restarted.get('/club/fmc/api/v1/athletes').status_code == 200
        old_coach = app.test_client()
        old_coach.set_cookie(cookie_name, old_coach_cookie)
        assert old_coach.get('/club/fmc/api/v1/athletes').status_code == 401
        tampered = app.test_client()
        tampered.set_cookie(cookie_name, old_parent_cookie + 'invalid')
        assert tampered.get('/club/fmc/api/v1/athletes').status_code == 401

        if expiration == 'never':
            connection.execute('UPDATE share_links SET revoked_at=? WHERE share_link_id=?', (datetime.now(UTC).isoformat(), data['share_link_id']))
        else:
            connection.execute('UPDATE share_links SET expires_at=? WHERE share_link_id=?', ((datetime.now(UTC) - timedelta(seconds=1)).isoformat(), data['share_link_id']))
        connection.commit()
        assert restarted.get('/club/fmc/api/v1/athletes').status_code == 401
        logged_out = restarted.get('/club/fmc/')
        assert logged_out.status_code == 200
        assert BeautifulSoup(logged_out.data, 'html.parser').select_one('[x-data="resultsApp"]') is None
        assert app.test_client().get(link).status_code == 403
        with restarted.session_transaction() as ended:
            assert 'auth_role' not in ended
    finally:
        connection.close()


def test_public_recovery_and_lean_assets(workspace):
    fixture, client = workspace
    page = client.get('/login')
    soup = BeautifulSoup(page.data, 'html.parser')
    local_scripts = [urlsplit(node['src']).path for node in soup.select('script[src]') if node['src'].startswith('/static/')]
    assert local_scripts == ['/static/icons.js', '/static/lib.js', '/static/auth.js', '/static/vendor/alpine-3.14.8.min.js']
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
    detail_response = client.get(f'/club/fmc/meets/{meet_id}', follow_redirects=True)
    assert detail_response.status_code == 200
    detail = BeautifulSoup(detail_response.data, 'html.parser')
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


def test_ui_icons_have_one_catalog_and_no_font_close_glyphs():
    import re
    from pathlib import Path
    from xml.etree import ElementTree

    root = Path(__file__).resolve().parents[1]
    sprite = ElementTree.parse(root / "static/icons.svg").getroot()
    symbols = {node.attrib["id"]: node for node in sprite}
    assert len(symbols) == len(list(sprite))
    assert all(node.attrib["viewBox"] == "0 0 24 24" for node in symbols.values())
    assert symbols["x"][0].attrib["d"] == "m6 6 12 12M18 6 6 18"
    for path in (root / "templates").glob("*.html"):
        template = path.read_text()
        assert not re.search(r"<button\b[^>]*>\s*(?:×|&times;)", template), path.name
        for name in re.findall(r"\bicon(?:_button)?\(['\"]([^'\"]+)['\"]", template):
            assert name in symbols, (path.name, name)
        if path.name not in {"_icons.html", "base.html", "index.html"}:
            assert "<svg" not in template, path.name
    assert 'data:image/svg+xml' not in (root / 'static/app.css').read_text()
    assert 'data:image/svg+xml' not in (root / 'static/sheet.css').read_text()


def test_icon_catalog_is_part_of_browser_build_identity(tmp_path, monkeypatch):
    from swimresults.platform import release

    static = tmp_path / "static"
    static.mkdir()
    catalog = static / "icons.svg"
    catalog.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol id="x"/></svg>')
    monkeypatch.setattr(release, "PROJECT_ROOT", tmp_path)
    before = release.build_id.__wrapped__()
    catalog.write_text('<svg xmlns="http://www.w3.org/2000/svg"><symbol id="x"><path/></symbol></svg>')
    assert release.build_id.__wrapped__() != before


def test_individual_times_declares_only_its_features_and_versions_assets(workspace):
    fixture, client = workspace
    fixture._coach_login(client)
    page = client.get('/club/fmc/team-results/swimmers')
    assert page.data.lstrip().startswith(b'<!doctype html>')
    soup = BeautifulSoup(page.data, 'html.parser')
    assert not any(name in soup.get_text() for name in ('results.js', 'analysis.js', 'share.js'))
    scripts = soup.select('script[src]')
    local = [node for node in scripts if node['src'].startswith('/static/')]
    assert [urlsplit(node['src']).path for node in local] == [
        '/static/icons.js', '/static/lib.js', '/static/bootstrap.js', '/static/nav.js', '/static/dynamic_pages.js',
        '/static/team_results.js', '/static/results.js', '/static/analysis.js', '/static/share.js',
        '/static/vendor/alpine-3.14.8.min.js',
    ]
    assert all(node.has_attr('defer') for node in scripts)
    assert not soup.select('link[data-page-asset]')
    assert all(not urlsplit(node.get('src') or node.get('href')).netloc for node in soup.select('script[src], link[rel="stylesheet"], link[rel="preload"]'))
    for node in soup.select('link[as="font"]'):
        response = client.get(node['href'])
        assert response.headers['Cache-Control'] == 'public, max-age=31536000, immutable'
        assert response.data.startswith(b'wOF2')
    build = client.application.config['APP_BUILD_ID']
    for node in local:
        assert parse_qs(urlsplit(node['src']).query) == {'v': [build]}
        response = client.get(node['src'], headers={'Accept-Encoding': 'gzip'})
        assert response.headers['Cache-Control'] == 'public, max-age=31536000, immutable'
    for suffix in ['', '?v=old-build']:
        assert 'immutable' not in client.get('/static/results.js' + suffix).headers['Cache-Control']
    assert client.get('/club/fmc/api/v1/athletes').headers['Cache-Control'] == 'private, no-store'


@pytest.mark.parametrize('path', ['/login', '/signup', '/club/fmc/help', '/club/fmc/team-results/swimmers'])
def test_feature_asset_declarations_preserve_the_html_doctype(workspace, path):
    fixture, client = workspace
    if path.startswith('/club/'):
        fixture._coach_login(client)
    response = client.get(path)
    assert response.status_code == 200
    assert response.data.lstrip().startswith(b'<!doctype html>')
    soup = BeautifulSoup(response.data, 'html.parser')
    assert not any(text.endswith('.js') for text in soup.stripped_strings)


def test_public_assets_do_not_refresh_or_revoke_a_family_preview_session(workspace):
    fixture, client = workspace
    fixture._coach_login(client)
    with client.session_transaction() as session:
        session['family_preview'] = {'token': 'cancelled-preview'}
        session['auth_revision'] = -1
    calls = []
    connector = client.application.config['CONNECT_RESULTS_DB']
    def connect(*args, **kwargs):
        calls.append(kwargs)
        return connector(*args, **kwargs)
    client.application.config['CONNECT_RESULTS_DB'] = connect
    response = client.get('/static/results.js')
    assert response.status_code == 200
    assert not calls
    assert 'Set-Cookie' not in response.headers
    assert 'Cookie' not in response.headers.get('Vary', '')
    with client.session_transaction() as session:
        assert session['family_preview'] == {'token': 'cancelled-preview'}
        assert session['auth_revision'] == -1
    page = client.get('/club/fmc/team-results/swimmers')
    assert page.status_code in (302, 401)
    assert calls
