"""Export a standalone, read-only demo from a fabricated scratch club.

Every result is produced by the real importer from generated HY3 files. Two finished
meets are left without results; the export contains one snapshot for each combination
of those two files so the browser can "upload" them without a server.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import shutil
import sqlite3
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlencode
from uuid import uuid4

from bs4 import BeautifulSoup

from swimresults.shared.paths import PROJECT_ROOT as ROOT

import sample_team
from assets import fingerprint_assets

EMAIL, PASSWORD = 'coach@example.com', 'SampleOnly123!'
SUBMISSIONS = '/club/fmc/api/v1/meet-results/submissions'
VIEWS = {'meets': '/meets', 'swimmers': '/team-results/swimmers', 'group-sheet': '/team-results/group-sheet'}
REMOVED = ('.results-meet-back, .context-share, .sheet-view-actions, .meet-picker-dialog, .group-export-dialog, '
           '.sheet-entry-workspace, .sheet-pb-edit-banner, .meet-header-create, .meet-add-section, '
           '#create-meet-dialog, .action-dialog, .meet-row-menu')


class Club:
    """An offline Flask client for one fabricated scratch club."""

    def __init__(self, db: Path):
        from swimresults.runtime.factory import create_app
        self.client = create_app(db).test_client()
        self._token('/login')
        response = self.client.post('/login', data={'csrf_token': self.token, 'email': EMAIL,
                                                    'password': PASSWORD, 'next': '/club/fmc/'})
        assert response.status_code == 302, response.status_code
        self._token('/club/fmc/meets')

    def _token(self, path: str) -> None:
        page = BeautifulSoup(self.client.get(path).data, 'html.parser')
        self.token = page.select_one('meta[name="swimresults-csrf-token"]')['content']

    def read(self, path: str):
        response = self.client.get('/club/fmc' + path)
        assert response.status_code == 200, (path, response.status_code, response.get_data(as_text=True)[:200])
        return response.get_json()['data']

    def page(self, path: str):
        response = self.client.get('/club/fmc' + path)
        assert response.status_code == 200, (path, response.status_code)
        return response

    def _headers(self, **extra: str) -> dict[str, str]:
        return {'X-CSRF-Token': self.token, 'Idempotency-Key': uuid4().hex, **extra}

    def plan(self, meet: sample_team.Meet) -> None:
        response = self.client.post('/club/fmc/api/v1/meets', headers=self._headers(), json={
            'name': meet.name, 'start_date': meet.start.isoformat(), 'end_date': meet.end.isoformat(),
            'venue': meet.venue, 'course': 'Y', 'status': 'draft'})
        assert response.status_code in (200, 201), response.get_json()

    def submit(self, meet: sample_team.Meet, text: str, planned_meet_id: int | None = None) -> dict:
        """Upload, review and confirm one file exactly as the import pages do."""
        from swimresults.imports.worker import process_next
        database = self.client.application.config['RESULTS_DB_PATH']
        data = {'csrf_token': self.token, 'files': (io.BytesIO(text.encode('latin-1')), meet.filename)}
        if planned_meet_id is None:
            data['create_meet'] = '1'
        else:
            data['planned_meet_id'] = str(planned_meet_id)
        response = self.client.post(SUBMISSIONS, data=data, headers={'Idempotency-Key': uuid4().hex})
        assert response.status_code == 202, response.get_json()
        while process_next(database):
            pass
        job = max(self.client.get(SUBMISSIONS + '?limit=100').get_json()['data']['submissions'], key=lambda item: item['id'])
        review = self.client.get(f'{SUBMISSIONS}/{job["id"]}/review')
        response = self.client.post(f'{SUBMISSIONS}/{job["id"]}/confirm', headers=self._headers(**{'If-Match': review.headers['ETag']}),
                                    json={'mode': 'club', 'create_meet': planned_meet_id is None,
                                          'planned_meet_id': planned_meet_id, 'decisions': {}})
        assert response.status_code == 202, response.get_json()
        while process_next(database):
            pass
        job = max(self.client.get(SUBMISSIONS + '?limit=100').get_json()['data']['submissions'], key=lambda item: item['id'])
        assert job['status'] == 'completed', job
        return review.get_json()['data']


@contextmanager
def scratch_environment():
    with TemporaryDirectory(prefix='swimresults-fabricated-demo-') as scratch:
        scratch = Path(scratch)
        previous = dict(os.environ)
        os.environ.update({
            'SWIMRESULTS_LOCAL_DEV': '1',
            'SWIMRESULTS_ENV_FILE': str(scratch / 'unused.env'),
            'SWIMRESULTS_ADMIN_LOGIN_FILE': str(scratch / 'unused-login.txt'),
            'SWIMRESULTS_HY3_UPLOAD_DIR': str(scratch / 'uploads'),
            'SWIMRESULTS_CLUBS': 'fmc:Sample Swim Club',
            'SWIMRESULTS_DEFAULT_TENANT': 'fmc',
            'SWIMRESULTS_DEMO_DIR': '',
            'SWIMRESULTS_INSECURE_COOKIES': '1',
            'SWIMRESULTS_DEFAULT_TENANT_LABEL': 'Sample Swim Club',
        })
        try:
            yield scratch
        finally:
            os.environ.clear()
            os.environ.update(previous)


def create_base(db: Path, athletes, meets) -> dict[str, dict]:
    """Import every finished meet and plan the rest; return the waiting planned meets by key."""
    from werkzeug.security import generate_password_hash
    from swimresults.runtime.factory import create_app
    from swimresults.platform.database import configure_sqlite_runtime, connect_results_db
    from swimresults.platform.schema import migrate_database
    from swimresults.access.repository import create_coach_account

    with sqlite3.connect(db) as connection:
        configure_sqlite_runtime(connection)
        migrate_database(connection)
    create_app(db)
    connection = connect_results_db(db)
    try:
        connection.execute("UPDATE clubs SET team_codes=? WHERE slug='fmc'", (sample_team.TEAM_CODE,))
        connection.commit()
        create_coach_account(connection, email=EMAIL, club_slug='fmc',
                             password_hash=generate_password_hash(PASSWORD),
                             created_at=date.today().isoformat(), approved_at=date.today().isoformat())
    finally:
        connection.close()
    club = Club(db)
    finished = [(index, meet) for index, meet in enumerate(meets) if not meet.importable and not meet.future]
    # Current-season files first so new profiles join the current roster.
    for index, meet in sorted(finished, key=lambda item: item[1].start, reverse=True):
        club.submit(meet, sample_team.hy3_text(athletes, meet, index))
    for meet in meets:
        if meet.importable or meet.future:
            club.plan(meet)
    listed = json.loads(BeautifulSoup(club.page('/meets').data, 'html.parser').select_one('#planned-meets-list-data').string)
    by_name = {item['name']: item for item in listed}
    return {meet.key: by_name[meet.name] for meet in meets if meet.importable}


def copy_database(source: Path, target: Path) -> None:
    with sqlite3.connect(source) as original, sqlite3.connect(target) as duplicate:
        original.backup(duplicate)


def select_including_templates(document, selector: str):
    return {
        id(node): node
        for root in [document, *document.find_all('template')]
        for node in root.select(selector)
    }.values()


def public_page(html: str):
    page = BeautifulSoup(html, 'html.parser')
    page.select_one('meta[name="swimresults-club-prefix"]')['content'] = '/demo'
    page.select_one('meta[name="swimresults-club-name"]')['content'] = 'Sample club'
    page.select_one('meta[name="swimresults-club-short-name"]')['content'] = 'Demo'
    for meta in select_including_templates(page, 'meta[name="swimresults-csrf-token"]'):
        meta['content'] = ''
    for node in select_including_templates(page, REMOVED):
        node.decompose()
    for form in select_including_templates(page, 'form'):
        for field in select_including_templates(form, 'input[name="csrf_token"]'):
            field.decompose()
    for script in select_including_templates(page, 'script[src]'):
        if script['src'].split('?', 1)[0].endswith(('/share.js', '/dynamic_pages.js', '/team_results.js')):
            script.decompose()
    targets = {'/club/fmc/meets': '/demo/?view=meets', '/club/fmc/team-results/swimmers': '/demo/',
               '/club/fmc/team-results/group-sheet': '/demo/?view=group',
               '/club/fmc/': '/', '/club/fmc/dashboard': '/'}
    for link in select_including_templates(page, 'a[href]'):
        href = link['href']
        if href.startswith('/club/fmc/upload'):
            # The static import dialog replaces the upload pages.
            planned = href.partition('planned_meet_id=')[2]
            link.name = 'button'
            del link['href']
            link['type'] = 'button'
            link['data-demo-import'] = planned
        elif href.split('?', 1)[0] in targets:
            link['href'] = targets[href.split('?', 1)[0]]
            if link['href'] == '/':
                link['data-no-dynamic'] = ''
        elif '/team-results/' in href:
            link['href'] = '/demo/'
        elif href.startswith('/club/fmc/meets/'):
            link.name = 'span'
            del link['href']
        elif href.startswith('/club/'):
            link.decompose()
    for node in select_including_templates(page, '.topnav-more, .drawer-section-label, .mobile-drawer > form, .drawer-logout'):
        node.decompose()
    actions = page.select_one('.topnav-actions')
    if actions:
        actions.clear()
        label = page.new_tag('span', attrs={'class': 'topnav-club'})
        label.string = 'Sample club'
        actions.append(label)
    sheet = page.select_one('.sheet-root')
    if sheet:
        sheet['data-can-edit-previous-bests'] = 'false'
    return page


def shell(club: Club):
    """The one served document: app chrome plus the demo adapter, without any page body."""
    page = public_page(club.page('/team-results/swimmers').get_data(as_text=True))
    page.title.string = 'SwimmerTracker demo'
    page.select_one('.app-main').clear()
    for href in ['sheet.css', 'demo.css']:
        page.head.append(page.new_tag('link', rel='stylesheet', href='/static/' + href))
    lib = next(s for s in page.select('script[src]') if s['src'].split('?', 1)[0].endswith('/lib.js'))
    # The static adapter must replace the read functions before the normal bootstrap starts.
    for filename in ['demo.js', 'demo-data.js']:
        lib.insert_after(page.new_tag('script', src='/static/' + filename, defer=''))
    alpine = page.select_one('script[src*="alpine-"]')
    for filename in ['sheet.js', 'meets.js']:
        alpine.insert_before(page.new_tag('script', src='/static/' + filename, defer=''))
    banner = page.new_tag('div', attrs={'class': 'demo-banner'})
    note = page.new_tag('span')
    note.string = 'Demo · Fabricated swimmers and results'
    banner.append(note)
    actions = page.new_tag('span', attrs={'class': 'demo-banner-actions'})
    reset = page.new_tag('button', type='button', attrs={'class': 'demo-reset', 'data-demo-reset': '', 'hidden': ''})
    reset.string = 'Reset demo'
    back = page.new_tag('a', href='/', attrs={'data-no-dynamic': ''})
    back.string = 'Back to home'
    actions.extend([reset, back])
    banner.append(actions)
    page.select_one('.app-topnav').insert_after(banner)
    return page


def view_template(shell_page, club: Club, view: str, state: int):
    document = public_page(club.page(VIEWS[view]).get_data(as_text=True))
    template = shell_page.new_tag('template', id=f'demo-view-{view}' + (f'-{state}' if view == 'meets' else ''))
    template['data-html-class'] = ' '.join(document.html.get('class', []))
    template['data-body-class'] = ' '.join(document.body.get('class', []))
    template['data-title'] = document.title.get_text().split('·')[0].strip()
    main = document.select_one('.app-main')
    for node in list(main.find_all(recursive=False)):
        template.append(node.extract())
    return template


def public_value(value):
    if isinstance(value, dict):
        return {key: public_value(item) for key, item in value.items()
                if key != 'source_url' or not isinstance(item, str)
                or item.startswith(('https://', 'http://'))}
    if isinstance(value, list):
        return [public_value(item) for item in value]
    return value


class Store:
    """Content-addressed JSON files, so unchanged responses are shared between snapshots."""

    def __init__(self, directory: Path):
        self.directory = directory
        directory.mkdir(parents=True)

    def put(self, value) -> str:
        text = json.dumps(public_value(value), separators=(',', ':'), sort_keys=True)
        if any(marker in text for marker in ('/club/', '/api/', 'swimresults-fabricated-demo-')):
            raise ValueError('Private application URL or scratch path in demo payload')
        name = hashlib.sha256(text.encode()).hexdigest()[:16] + '.json'
        encoded = text.encode()
        (self.directory / name).write_bytes(encoded)
        return name


def snapshot(club: Club, store: Store, season_key: str) -> tuple[dict, dict]:
    """Return (file manifest, personal bests by swimmer and event) for the club's current data."""
    roster = club.read('/api/v1/athletes?' + urlencode({'roster_key': season_key}))
    options = club.read('/api/v1/reports/group-times/options')
    files = {'roster': store.put(roster), 'options': store.put(options),
             'standards': store.put(club.read('/api/v1/standards')), 'athletes': {}, 'groups': {}}
    bests, results = {}, 0
    for swimmer in roster['swimmers']:
        swimmer_id = swimmer['swimmer_id']
        path = f'/api/v1/athletes/{swimmer_id}?'
        detail = club.read(path + urlencode({'roster_key': season_key, 'include': 'history,standards'}))
        histories = {}
        for event in detail['history']['available_events']:
            key = event['event_name'] + '|' + event['course']
            bests[f'{swimmer_id}|{key}'] = event['pb_seconds']
            results += event['swim_count']
            histories[key] = club.read(path + urlencode({
                'roster_key': season_key, 'include': 'history,standards',
                'event_name': event['event_name'], 'course': event['course']}))['history']
        files['athletes'][str(swimmer_id)] = {
            'detail': store.put(detail), 'histories': store.put(histories),
            'pb': store.put(club.read(path + urlencode({'roster_key': season_key, 'pb_only': '1'})))}
    for age in options['age_groups']:
        for gender in ['', 'F', 'M']:
            files['groups'][f'{gender}|{age}'] = store.put(club.read('/api/v1/reports/group-times?' + urlencode({
                'season': options['default_season'], 'gender': gender, 'age_group': age})))
    featured = max(roster['swimmers'], key=lambda swimmer: (swimmer['result_count'], -swimmer['swimmer_id']))
    return files, {'bests': bests, 'swimmers': len(roster['swimmers']), 'results': results,
                   'featured': featured['swimmer_id']}


def build(destination: Path) -> Path:
    destination = destination.resolve()
    destination.mkdir(parents=True, exist_ok=True)
    if any(destination.iterdir()):
        raise ValueError('Choose an empty directory for the static demo export.')
    assets = destination / 'demo/assets'
    assets.mkdir(parents=True)
    store = Store(assets / 'data')
    (assets / 'files').mkdir()

    from swimresults.shared.season import current_course_season
    today = date.today()
    season = current_course_season(today)
    athletes = sample_team.roster(today)
    meets = sample_team.schedule(today)
    pending = [(index, meet) for index, meet in enumerate(meets) if meet.importable]
    texts = {meet.key: sample_team.hy3_text(athletes, meet, index) for index, meet in pending}

    with scratch_environment() as scratch:
        planned = create_base(scratch / 'base.sqlite', athletes, meets)
        states, totals, reviews, page = {}, {}, {}, None
        for state in range(1 << len(pending)):
            db = scratch / f'state-{state}.sqlite'
            copy_database(scratch / 'base.sqlite', db)
            club = Club(db)
            for bit, (_index, meet) in enumerate(pending):
                if state & (1 << bit):
                    review = club.submit(meet, texts[meet.key], planned[meet.key]['planned_meet_id'])
                    if state == 1 << bit:
                        reviews[meet.key] = review
            if page is None:
                page = shell(club)
                for view in ['swimmers', 'group-sheet']:
                    page.body.append(view_template(page, club, view, state))
            page.body.append(view_template(page, club, 'meets', state))
            states[state], totals[state] = snapshot(club, store, season.key)

    imports = {}
    for bit, (_index, meet) in enumerate(pending):
        text = texts[meet.key]
        (assets / 'files' / meet.filename).write_text(text, encoding='latin-1')
        before, after = totals[0], totals[1 << bit]
        rows = reviews[meet.key].get('rows') or reviews[meet.key].get('swimmers') or []
        imports[meet.key] = {
            'ids': [str(planned[meet.key]['planned_meet_id']), planned[meet.key]['public_id']],
            'bit': bit, 'name': meet.name, 'venue': meet.venue, 'filename': meet.filename,
            'dates': meet.start.strftime('%b %-d, %Y') if meet.days == 1
                     else f'{meet.start.strftime("%b %-d")} – {meet.end.strftime("%b %-d, %Y")}',
            'bytes': len(text.encode('latin-1')),
            'results': text.count('\nE2'), 'swimmers': text.count('\nD1'),
            'decisions': sum(1 for row in rows if not row.get('default_decision')),
            'bests': sum(1 for key, seconds in after['bests'].items()
                         if key not in before['bests'] or seconds < before['bests'][key]),
        }
    summary = {'swimmers': totals[0]['swimmers'], 'results': totals[0]['results'],
               'meets': sum(1 for meet in meets if not meet.importable and not meet.future),
               'all_results': totals[len(totals) - 1]['results']}
    data = {'rosterKey': season.key, 'featured': totals[0]['featured'], 'states': states, 'imports': imports, 'summary': summary}
    (assets / 'demo-data.js').write_text('window.SwimDemoData = ' + json.dumps(data, separators=(',', ':')) + ';\n')

    page_html = str(page).replace('/static/', '/demo/assets/')
    assert '/club/' not in page_html, [line[:200] for line in page_html.splitlines() if '/club/' in line]
    (destination / 'demo/index.html').write_text(page_html)

    # Copy only public assets used by the exported pages, never the checkout or a database.
    for filename in ['app.css', 'sheet.css', 'icons.svg', 'icons.js', 'lib.js', 'bootstrap.js', 'nav.js',
                     'results.js', 'analysis.js', 'sheet.js', 'meets.js', 'vendor/alpine-3.14.8.min.js']:
        target = assets / filename
        target.parent.mkdir(parents=True, exist_ok=True)
        source = ROOT / 'static' / filename
        if filename.endswith('.css'):
            target.write_text(source.read_text().replace('/static/', '/demo/assets/'))
        else:
            shutil.copyfile(source, target)
    shutil.copytree(ROOT / 'static/vendor/fonts', assets / 'vendor/fonts', dirs_exist_ok=True)
    for filename in ['demo.js', 'demo.css']:
        shutil.copyfile(ROOT / 'static' / filename, assets / filename)
    prefix = fingerprint_assets(destination / 'demo')
    (destination / 'summary.json').write_text(json.dumps({
        **summary, 'imports': list(imports.values()), 'asset_prefix': prefix,
    }, indent=2) + '\n')
    print(f'Static demo exported to {destination}: {json.dumps(summary)}', flush=True)
    return destination


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    build(parser.parse_args().output)
