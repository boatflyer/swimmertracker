import gzip
import hashlib
import json
from pathlib import Path
import shutil

from bs4 import BeautifulSoup
import pytest

from tests.test_cleanup_workflows import populated


def test_demo_export_sanitizes_links_and_actions_inside_nested_templates(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / 'scripts/demo'))
    from scripts.demo.build import public_page

    page = public_page('''
        <meta name="swimresults-club-prefix" content="/club/fmc">
        <meta name="swimresults-club-name" content="FMC">
        <meta name="swimresults-club-short-name" content="FMC">
        <meta name="swimresults-csrf-token" content="sample-token">
        <main>
          <template id="outer">
            <a href="/club/fmc/roster">Open Roster</a>
            <template id="inner">
              <a href="/club/fmc/team-results/swimmers">Individual Times</a>
              <a href="/club/fmc/upload?planned_meet_id=sample">Import</a>
              <a href="/club/fmc/meets/sample">Sample meet</a>
              <div class="action-dialog">Edit private data</div>
              <form><template><input name="csrf_token" value="sample-token"></template></form>
              <script src="/static/share.js"></script>
            </template>
          </template>
        </main>
    ''')

    assert '/club/' not in str(page)
    assert 'sample-token' not in str(page)
    assert page.find('template', id='outer') is not None
    inner = page.find('template', id='inner')
    assert inner is not None
    assert [(a.string, a['href']) for a in inner.find_all('a', href=True)] == [
        ('Individual Times', '/demo/'),
    ]
    assert inner.find('button', attrs={'data-demo-import': 'sample'})['type'] == 'button'
    assert inner.find('span', string='Sample meet') is not None
    assert page.find(class_='action-dialog') is None
    assert page.find('input', attrs={'name': 'csrf_token'}) is None
    assert page.find('script', src='/static/share.js') is None


def test_published_asset_bundles_remain_consistent_after_replacement(populated, tmp_path):
    from scripts.demo.assets import fingerprint_assets

    _, app, client = populated
    source = tmp_path / 'source'
    (source / 'assets/vendor').mkdir(parents=True)
    (source / 'index.html').write_text('<link rel="stylesheet" href="/static/app.css?v=123abc">')
    (source / 'assets/app.css').write_text('@font-face {src:url(/static/vendor/font.woff2)}')
    (source / 'assets/vendor/font.woff2').write_bytes(b'original font')
    (source / 'assets/demo.js').write_text('fetch(`/demo/assets/data/${name}`);')
    original = tmp_path / 'original'
    identical = tmp_path / 'identical'
    changed = tmp_path / 'changed'
    for target in (original, identical, changed):
        shutil.copytree(source, target)
    first_prefix = fingerprint_assets(original)
    assert fingerprint_assets(identical) == first_prefix
    (changed / 'assets/vendor/font.woff2').write_bytes(b'replacement font')
    second_prefix = fingerprint_assets(changed)
    assert second_prefix != first_prefix
    for directory, prefix in ((original, first_prefix), (changed, second_prefix)):
        shell = (directory / 'index.html').read_text()
        assert f'href="{prefix}app.css"' in shell
        assert '?v=' not in shell
        assets = directory / prefix.removeprefix('/demo/')
        assert f'url({prefix}vendor/font.woff2)' in (assets / 'app.css').read_text()
        assert f'fetch(`{prefix}data/${{name}}`)' in (assets / 'demo.js').read_text()
    shutil.copytree(original / 'assets', changed / 'assets', dirs_exist_ok=True)
    app.config['DEMO_DIR'] = str(changed)
    assert second_prefix.encode() in client.get('/demo/').data
    for prefix, font in ((first_prefix, b'original font'), (second_prefix, b'replacement font')):
        response = client.get(prefix + 'vendor/font.woff2')
        assert response.data == font
        assert response.cache_control.immutable and response.cache_control.public
        assert response.cache_control.max_age == 31536000


@pytest.fixture
def exported_demo(tmp_path):
    directory = tmp_path / "demo"
    data = directory / ("assets/" + "a" * 20 + "/data")
    data.mkdir(parents=True)
    (directory / "index.html").write_text("<!doctype html><title>SwimmerTracker demo</title>")
    body = json.dumps({"fabricated": ["Sample swimmer"] * 200}).encode()
    filename = hashlib.sha256(body).hexdigest()[:16] + ".json"
    (data / filename).write_bytes(body)
    (data / (filename + ".gz")).write_bytes(gzip.compress(body, mtime=0))
    return directory, filename, body


def test_homepage_auth_actions_assets_and_graceful_demo_absence(populated, exported_demo):
    _, app, _ = populated
    client = app.test_client()
    directory, _, _ = exported_demo
    for configured in ("", str(directory / "missing"), str(directory)):
        app.config["DEMO_DIR"] = configured
        page = client.get("/")
        assert page.status_code == 200
        soup = BeautifulSoup(page.data, "html.parser")
        assert soup.title.string == "SwimmerTracker"
        assert soup.select_one('.home-buttons .button-primary')['href'] == '/login'
        assert soup.find('a', string='Sign up')['href'] == '/signup'
        assert client.get('/login').status_code == client.get('/signup').status_code == 200
        assert soup.select_one('link[data-page-asset][href^="/static/home.css?v="]')
        assert soup.select_one('script[data-page-asset][src^="/static/home.js?v="]')
        assert b'Sign in is not part of this preview' not in page.data
        assert b'/demo/assets/' not in page.data
        assert soup.select_one('.app-topnav') is None
        available = configured == str(directory)
        demo_link = soup.find(lambda tag: tag.name == 'a' and tag.get_text(strip=True) == 'Try the demo')
        assert bool(demo_link) == available
        assert not available or demo_link['href'] == '/demo/?view=meets'
        assert bool(soup.select_one('.home-tour')) == available
        assert bool(soup.select_one('.home-more')) == available
        assert bool(soup.select_one('#fiction-note')) == available
        shot = soup.select_one('.home-first .home-shot img')
        assert shot['src'].startswith('/static/home/shots/individual.png?v=') and shot['alt'] == 'Individual Times'
        assert (shot.parent.name == 'a' and shot.parent['href'] == '/demo/') == available
        note = soup.select_one('.home-intro .home-demo-note')
        assert bool(note) == available
        if available:
            assert note.get_text() == 'Browser-only demo · Fabricated data* · No account needed'
            assert note.a['href'] == '#fiction-note'
        assert client.get('/demo/').status_code == (200 if available else 404)
        if available:
            assert soup.select_one('.home-more use')['href'].startswith('/static/icons.svg?')
            assert all(img['src'].startswith('/static/home/shots/') for img in soup.select('.home-tour img'))


def test_demo_static_headers_compression_cache_and_traversal(populated, exported_demo, tmp_path):
    _, app, client = populated
    directory, filename, body = exported_demo
    app.config['DEMO_DIR'] = str(directory)
    (tmp_path / 'private.json').write_text('private')
    (directory / ('assets/' + 'a' * 20 + '/escape.json')).symlink_to(tmp_path / 'private.json')
    expected_csp = client.get('/health').headers['Content-Security-Policy']
    for visitor in (app.test_client(), client):
        shell = visitor.get('/demo/')
        assert shell.status_code == 200
        assert shell.headers['Content-Security-Policy'] == expected_csp
        assert shell.headers['X-Content-Type-Options'] == 'nosniff'
        assert shell.headers['X-Frame-Options'] == 'DENY'
        assert shell.headers['Referrer-Policy'] == 'no-referrer'
        assert shell.headers['Permissions-Policy']
        assert 'Set-Cookie' not in shell.headers
        assert 'Cookie' not in shell.headers.get('Vary', '')
        assert 'no-cache' in shell.headers['Cache-Control']
        path = '/demo/assets/' + 'a' * 20 + '/data/' + filename
        plain = visitor.get(path)
        zipped = visitor.get(path, headers={'Accept-Encoding': 'gzip'})
        assert plain.data == body
        assert zipped.headers['Content-Encoding'] == 'gzip'
        assert zipped.mimetype == 'application/json'
        assert gzip.decompress(zipped.data) == body
        assert 'max-age=31536000' in zipped.headers['Cache-Control']
        assert 'immutable' in zipped.headers['Cache-Control']
        assert 'Accept-Encoding' in plain.headers['Vary']
        assert 'Cookie' not in plain.headers['Vary']
        assert plain.headers['ETag'] != zipped.headers['ETag']
        assert visitor.get(path, headers={'If-None-Match': plain.headers['ETag']}).status_code == 304
        assert visitor.get(path, headers={'Accept-Encoding': 'gzip', 'If-None-Match': zipped.headers['ETag']}).status_code == 304
        assert 'Content-Encoding' not in visitor.get(path, headers={'Accept-Encoding': 'gzip;q=0'}).headers
        partial = visitor.get(path, headers={'Accept-Encoding': 'gzip', 'Range': 'bytes=0-9'})
        assert partial.status_code == 206 and partial.data == body[:10]
        assert 'Content-Encoding' not in partial.headers
        assert visitor.head(path).data == b''
        for invalid in ('../private.json', '%2e%2e/private.json', 'assets/../../private.json',
                        'assets/%2e%2e/%2e%2e/private.json', 'assets/' + 'a' * 20 + '/escape.json',
                        'assets/%5c..%5cprivate.json', 'assets/.env', 'assets/private.sqlite',
                        'assets/%00.json',
                        'assets/' + 'a' * 20 + '/data/' + filename + '.gz', 'api/v1/athletes', 'club/fmc/', 'assets/app.css', 'missing'):
            response = visitor.get('/demo/' + invalid)
            assert response.status_code == 404, invalid
            assert response.data == b'Demo not found.'
            assert 'Set-Cookie' not in response.headers
        assert visitor.post('/demo/', data={}).status_code == 405


def test_demo_does_not_open_database_or_modify_signed_in_session(populated, exported_demo):
    fixture, app, client = populated
    directory, filename, _ = exported_demo
    app.config['DEMO_DIR'] = str(directory)
    with client.session_transaction() as stored:
        before = dict(stored)
    saved_db = fixture.db_path.with_suffix('.saved')
    fixture.db_path.rename(saved_db)
    try:
        for path in ('/demo/', '/demo/assets/' + 'a' * 20 + '/data/' + filename, '/demo/missing', '/demo/assets/%00.json'):
            response = client.get(path)
            assert response.status_code in {200, 404}
            assert 'Set-Cookie' not in response.headers
        assert not fixture.db_path.exists()
        with client.session_transaction() as stored:
            assert dict(stored) == before
            stored['family_preview'] = {'club_slug': 'fmc', 'share_link_id': 999999}
        response = client.get('/demo/')
        assert response.status_code == 200 and 'Set-Cookie' not in response.headers
        app.config['DEMO_DIR'] = ''
        response = client.get('/demo/')
        assert response.status_code == 404 and 'Set-Cookie' not in response.headers
        assert not fixture.db_path.exists()
    finally:
        saved_db.rename(fixture.db_path)


def test_root_redirects_retain_all_family_scopes_and_owner(monkeypatch):
    from tests.test_routes_auth_matrix import AuthMatrixTests

    fixture = AuthMatrixTests(methodName='runTest')
    fixture.setUp()
    try:
        for role, destination in (
            ('coach', '/club/fmc/'), ('parent_results', '/club/fmc/'),
            ('parent_spreadsheet_all', '/club/fmc/spreadsheet'),
            ('parent_spreadsheet_group', '/club/fmc/spreadsheet'),
        ):
            response = fixture._client_for_role(role).get('/')
            assert response.status_code == 302
            assert response.location == destination
        owner = fixture.app.test_client()
        with owner.session_transaction() as stored:
            stored.update(auth_role='admin', admin_email='owner@example.com')
        from tests._test_auth_helpers import write_admin_login_file
        login_file = fixture.db_path.parent / 'owner-login.txt'
        write_admin_login_file(login_file, email='owner@example.com', password_hash='unused')
        monkeypatch.setenv('SWIMRESULTS_ADMIN_LOGIN_FILE', str(login_file))
        response = owner.get('/')
        assert response.status_code == 302 and response.location == '/admin/'
    finally:
        fixture.tearDown()


def test_missing_demo_configuration_does_not_prevent_startup(populated, tmp_path, monkeypatch):
    fixture, _, _ = populated
    from swimresults.runtime.factory import create_app

    directory = tmp_path / 'not-built'
    monkeypatch.setenv('SWIMRESULTS_DEMO_DIR', str(directory))
    app = create_app(fixture.db_path)
    assert app.config['DEMO_DIR'] == str(directory)
    response = app.test_client().get('/')
    assert response.status_code == 200
    assert b'Try the demo' not in response.data
    assert app.test_client().get('/demo/').status_code == 404
