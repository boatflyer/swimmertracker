from __future__ import annotations
from tests._submission_helpers import save_meet_form

import os
import re
import sqlite3
import threading
import time
from contextlib import contextmanager
from datetime import date, timedelta

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server
from werkzeug.security import generate_password_hash

from tests import test_webapp as webapp_fixture
from tests._test_data import connect_test_db
from swimresults.shared.season import course_season, current_course_season, previous_roster_season


_BROWSER_TODAY = date.today()
_BROWSER_CURRENT_SEASON = current_course_season(_BROWSER_TODAY)
_BROWSER_FUTURE_MEET_DATE = max(
    _BROWSER_TODAY + timedelta(days=7),
    _BROWSER_CURRENT_SEASON.competition_starts_on,
)
_previous_season_id, _previous_course_type = previous_roster_season(
    _BROWSER_CURRENT_SEASON.season_id,
    _BROWSER_CURRENT_SEASON.course_type,
)
_BROWSER_PREVIOUS_SEASON = course_season(
    _previous_season_id, _previous_course_type
)
_BROWSER_PAST_MEET_DATE = (
    _BROWSER_PREVIOUS_SEASON.competition_starts_on + timedelta(days=60)
)


@contextmanager
def browser_app(
    *,
    configure_current: bool = False,
    include_summer_scy: bool = False,
    include_relay_results: bool = False,
    include_insight_results: bool = False,
    split_rosters: bool = False,
    include_linked_meet: bool = False,
    fixture_hook=None,
):
    fixture = webapp_fixture.WebAppTests(methodName="runTest")
    fixture.setUp()
    connection = connect_test_db(fixture.db_path)
    for swimmer_id in range(3, 43):
        gender = "F" if swimmer_id % 2 else "M"
        age = 8 + (swimmer_id % 11)
        connection.execute(
            """
            INSERT INTO swimmers (
                swimmer_id, name, gender, hometown, swimmer_age, roster_page,
                roster_url, swimmer_url, last_seen_at, last_synced_at, last_error
            ) VALUES (?, ?, ?, NULL, ?, 0, ?, ?, ?, ?, NULL)
            """,
            (
                swimmer_id,
                f"Browser Swimmer {swimmer_id:02d}",
                gender,
                age,
                f"browser://roster/{swimmer_id}",
                f"browser://swimmer/{swimmer_id}",
                "2026-08-04T12:00:00+00:00",
                "2026-08-04T12:00:00+00:00",
            ),
        )
    if include_summer_scy:
        connection.execute(
            """
            INSERT INTO swimmer_meets (
                swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
            ) VALUES (1, 99, 'Browser Summer Yards', '2026-06-15', '', 'browser-summer-yards')
            """
        )
        connection.execute(
            """
            INSERT INTO results (
                swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, place_text, improvement_text,
                flags, result_url, source_url
            ) VALUES (
                1, 99, 29, 15, '15-16', '1|50|Y|1',
                '50 Y Free', 'Y', 50, '1', 1,
                'FIN', '24.50', 24.5, '2', NULL,
                NULL, '', 'browser-summer-yards'
            )
            """
        )
    if include_insight_results:
        connection.execute("""
            INSERT INTO results (swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, source_url)
            VALUES (1, 10, 29, 15, '15-16', '1|100|Y|1', '100 Y Free', 'Y', 100, '1', 1,
                'Finals', '50.10', 50.1, 'browser-insight')
        """)
        connection.execute("UPDATE results SET round_name='Prelims' WHERE swimmer_id=1 AND time_seconds=52.1")
    if include_relay_results:
        for swimmer_id, swimmer_age, time_seconds in (
            (7, 15, 58.0),
            (19, 16, 59.0),
            (29, 15, 60.0),
            (41, 16, 61.0),
        ):
            connection.execute(
                """
                INSERT INTO swimmer_meets (
                    swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url
                ) VALUES (?, 110, 'Browser Relay Meet', '2026-03-21', '', 'browser-relay')
                """,
                (swimmer_id,),
            )
            connection.execute(
                """
                INSERT INTO results (
                    swimmer_id, meet_id, season_id, swimmer_age, event_age, event_id,
                    event_name, event_course, event_distance, event_stroke, num_legs,
                    round_name, time_text, time_seconds, place_text, improvement_text,
                    flags, result_url, source_url
                ) VALUES (
                    ?, 110, 29, ?, '15-16', ?,
                    '100 Y Free', 'Y', 100, '1', 1,
                    'FIN', ?, ?, '', NULL,
                    NULL, '', 'browser-relay'
                )
                """,
                (
                    swimmer_id,
                    swimmer_age,
                    f'1|100|Y|1|browser-{swimmer_id}',
                    f'{time_seconds:.2f}',
                    time_seconds,
                ),
            )
    if split_rosters:
        connection.execute("DELETE FROM team_roster_members")
    connection.commit()
    connection.close()
    active_swimmer_ids = (3,) if split_rosters else (1, *range(3, 43))
    fixture._configure_roster(
        season_id=29,
        course_type="long",
        swimmer_ids=active_swimmer_ids,
    )
    if include_relay_results:
        fixture._configure_roster(
            season_id=29,
            course_type="short",
            swimmer_ids=active_swimmer_ids,
        )
    if configure_current:
        fixture._configure_roster(swimmer_ids=(1,) if split_rosters else active_swimmer_ids)
    if include_linked_meet:
        from swimresults.meets.repository import create_planned_meet, link_imported_meet
        from swimresults.meets.service import validate_meet_form
        connection = connect_test_db(fixture.db_path)
        connection.row_factory = sqlite3.Row
        connection.execute("UPDATE swimmers SET swimmer_age=15 WHERE swimmer_id=3")
        imported = connection.execute('SELECT meet_id,meet_date,source_url FROM swimmer_meets WHERE swimmer_id=1').fetchone()
        linked_id = create_planned_meet(connection, validate_meet_form(
            {'name': 'FMC Time Trial', 'start_date': imported['meet_date'], 'course': 'Y'}, timestamp='2026-10-13', actor='test'))
        link_imported_meet(connection, planned_meet_id=linked_id, imported_meet_id=imported['meet_id'], source_file=imported['source_url'], linked_at='2026-10-13', actor='test')
        connection.execute("INSERT INTO planned_meet_entries(planned_meet_id,swimmer_id,event_key,entry_status,updated_at,updated_by) VALUES (?,3,'100 FR','entered','2026-10-13','test')", (linked_id,))
        connection.commit()
        connection.close()
        fixture._configure_roster(season_id=29, course_type='short', swimmer_ids=(1, 3, 7))

    if fixture_hook is not None:
        fixture_hook(fixture)
    app = webapp_fixture.create_app(fixture.db_path)
    client = app.test_client()
    fixture._coach_login(client)
    csrf_token = fixture._csrf_token(client, "/club/fmc/meets")
    create_response = save_meet_form(client,
        data={
            "csrf_token": csrf_token,
            "name": "Browser Future Meet",
            "start_date": _BROWSER_FUTURE_MEET_DATE.isoformat(),
            "end_date": (_BROWSER_FUTURE_MEET_DATE + timedelta(days=1)).isoformat(),
            "venue": "Browser Aquatic Center",
            "course": "Y",
            "status": "draft",
        },
        follow_redirects=False,
    )
    planned_meet_id = int(create_response.headers["Location"].rsplit("/", 1)[-1])
    save_meet_form(client,
        data={
            "csrf_token": csrf_token,
            "name": "Browser Past Meet",
            "start_date": _BROWSER_PAST_MEET_DATE.isoformat(),
            "end_date": (_BROWSER_PAST_MEET_DATE + timedelta(days=1)).isoformat(),
            "venue": "Past Aquatic Center",
            "course": "L",
            "status": "draft",
        },
        follow_redirects=False,
    )

    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    from swimresults.imports.runtime import import_processing
    try:
        with import_processing(fixture.db_path):
            yield f"http://127.0.0.1:{server.server_port}/club/fmc", planned_meet_id
    finally:
        server.shutdown()
        thread.join(timeout=5)
        fixture.tearDown()


@contextmanager
def admin_browser_app(*, configure_current=False, deleted_reference_count=0, athlete_age=None, include_analysis_spread=False, fixture_hook=None):
    fixture = webapp_fixture.WebAppTests(methodName="runTest")
    fixture.setUp()
    if fixture_hook:
        fixture_hook(fixture)
    if include_analysis_spread:
        connection = connect_test_db(fixture.db_path)
        connection.execute("""
            INSERT INTO swimmer_meets (swimmer_id, meet_id, meet_name, meet_date, meet_url, source_url)
            VALUES (1, 98, 'Earlier analysis meet', '2025-02-15', '', 'browser-analysis-spread')
        """)
        connection.executemany("""
            INSERT INTO results (swimmer_id, meet_id, season_id, swimmer_age, event_age,
                event_id, event_name, event_course, event_distance, event_stroke, num_legs,
                round_name, time_text, time_seconds, source_url)
            VALUES (1, 98, 28, 14, '13-14', '1|100|Y|1', '100 Y Free', 'Y', 100, '1', 1,
                'Finals', ?, ?, 'browser-analysis-spread')
        """, [("47.00", 47.0), ("1:05.00", 65.0)])
        connection.commit()
        connection.close()
    if athlete_age is not None:
        connection = connect_test_db(fixture.db_path)
        connection.execute("UPDATE swimmers SET swimmer_age=? WHERE swimmer_id=1", (athlete_age,))
        connection.execute("UPDATE results SET swimmer_age=? WHERE swimmer_id=1", (athlete_age,))
        connection.commit()
        connection.close()
    if configure_current:
        fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
        fixture._configure_roster(swimmer_ids=(1,))
    if deleted_reference_count:
        from swimresults.results.standards import repository
        from swimresults.results.standards.service import list_standard_sets, save_standard_set
        from swimresults.platform.database import connect_results_db
        connection = connect_results_db(fixture.db_path, club_slug="fmc")
        seed = next(row for row in repository.reference_rows(connection) if row["family"] == "national")
        repository.insert_rows(connection, [{**seed, "source": f"browser-reference-{index}", "source_season": f"Browser {index}"} for index in range(deleted_reference_count)])
        connection.commit()
        for item in list_standard_sets(connection):
            save_standard_set(connection, {"revision": 0}, standard_set_id=item["standard_set_id"], action="delete")
        connection.close()
    admin_email = "browser-owner@example.com"
    admin_password = "BrowserOwner123!"
    login_file = fixture.db_path.parent / "browser-mylogin.txt"
    webapp_fixture.write_admin_login_file(
        login_file,
        email=admin_email,
        password_hash=generate_password_hash(admin_password),
    )
    previous_login_file = os.environ.get("SWIMRESULTS_ADMIN_LOGIN_FILE")
    os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = str(login_file)
    app = webapp_fixture.create_app(fixture.db_path)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", admin_email, admin_password
    finally:
        server.shutdown()
        thread.join(timeout=5)
        if previous_login_file is None:
            os.environ.pop("SWIMRESULTS_ADMIN_LOGIN_FILE", None)
        else:
            os.environ["SWIMRESULTS_ADMIN_LOGIN_FILE"] = previous_login_file
        fixture.tearDown()


_session_browser = None


@pytest.fixture(scope="session", autouse=True)
def warm_chromium():
    global _session_browser
    with sync_playwright() as playwright:
        try:
            _session_browser = playwright.chromium.launch()
        except PlaywrightError as error:
            pytest.skip(f"Chromium is not installed for Playwright: {error}")
        try:
            yield _session_browser
        finally:
            _session_browser.close()
            _session_browser = None


class BrowserPages:
    def __init__(self, browser):
        self.browser = browser
        self.contexts = []

    def new_page(self, **options):
        context = self.browser.new_context(**options)
        self.contexts.append(context)
        return context.new_page()

    def close(self):
        for context in reversed(self.contexts):
            context.unroute_all(behavior="wait")
            for page in context.pages:
                page.unroute_all(behavior="wait")
            context.close()
        self.contexts.clear()


@contextmanager
def browser_pages():
    pages = BrowserPages(_session_browser)
    try:
        yield pages
    finally:
        pages.close()


def login(page, base_url: str) -> None:
    origin, club_path = base_url.split("/club/", 1)
    page.goto(f"{origin}/login?next=/club/{club_path}/")
    page.fill('input[name="email"]', "example@example.com")
    page.fill('input[name="password"]', "1234")
    page.click('button[type="submit"]')
    expect(page.locator(".topnav-logout")).to_be_attached()


def test_manage_standard_tables_persist_apply_and_delete_with_csp() -> None:
    with admin_browser_app() as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, violations, mutations = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportStandardViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportStandardViolation(event.violatedDirective + ': ' + event.blockedURI));")
        page.on("request", lambda request: mutations.append(request.url) if "/api/v1/standard-sets" in request.url else None)
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        expect(page.get_by_role("heading", name="Your standards")).to_be_visible()
        reference_names = page.evaluate("JSON.parse(document.querySelector('[data-standard-sets]').textContent).filter(item => item.reference_source).map(item => item.name)")
        for name in reference_names:
            reference = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text=name)
            reference.get_by_role("link", name="View", exact=True).click()
            expect(page.get_by_role("heading", name=name, exact=True)).to_be_visible()
            expect(page.get_by_role("link", name=re.compile("Source PDF")).first).to_be_visible()
            expect(page.get_by_role("tabpanel").filter(visible=True).first.get_by_role("table")).to_be_visible()
            page.get_by_role("link", name="Back to Manage", exact=True).click()
        original_document = page.evaluate("window.__standardsDocument = crypto.randomUUID()")
        page.get_by_role("link", name="New standard", exact=True).click()
        expect(page.get_by_role("heading", name="Which ages should this standard apply to?")).to_be_visible()
        assert page.evaluate("window.__standardsDocument") == original_document
        page.get_by_role("textbox", name="Standard name").fill("Browser club standards")
        page.get_by_role("checkbox", name="Female 9 & under", exact=True).check()
        page.get_by_role("checkbox", name="Female 11", exact=True).check()
        page.get_by_role("checkbox", name="Female 12", exact=True).check()
        page.get_by_role("button", name="Continue to tables").click()
        page.get_by_role("tab", name="Female 11", exact=True).click()
        assert page.get_by_role("tablist", name="Age and gender tables").get_by_role("tab").all_text_contents() == ["Female 9 & under", "Female 11", "Female 12"]
        panel = page.get_by_role("tabpanel", name="Female 11", exact=True)
        page.get_by_role("button", name="Add achievement", exact=True).click()
        panel.get_by_role("textbox", name="Achievement 1", exact=True).fill("State")
        panel.get_by_role("textbox", name="State 50 Free", exact=True).fill("28.50")
        color = panel.get_by_label("Color for State", exact=True)
        color.click()
        color_dialog = page.get_by_role("dialog", name="Color for State", exact=True)
        expect(color_dialog.get_by_role("button", name="AA preset", exact=True)).to_be_visible()
        expect(color_dialog.locator('.app-dialog-card')).to_have_css('opacity', '1')
        page.screenshot(path='/tmp/swimresults-standards-palette.png', full_page=True)
        color_dialog.get_by_role("button", name="AA preset", exact=True).click()
        expect(color).to_have_text("AA")
        color.click()
        color_dialog.get_by_role("button", name="No color", exact=True).click()
        expect(color).to_have_text("No color")
        color.click()
        grid = color_dialog.get_by_role("group", name="More colors", exact=True)
        expect(grid.get_by_role("button")).to_have_count(80)
        expect(grid.get_by_role("button", name="Black", exact=True)).to_have_css("background-color", "rgb(0, 0, 0)")
        expect(grid.get_by_role("button", name="White", exact=True)).to_have_css("background-color", "rgb(255, 255, 255)")
        expect(grid.get_by_role("button", name="Light cornflower blue 2", exact=True)).to_have_css("background-color", "rgb(164, 194, 244)")
        teal = grid.get_by_role("button", name="Dark cyan 1", exact=True)
        teal.focus()
        teal.press("ArrowLeft")
        expect(grid.get_by_role("button", name="Dark green 1", exact=True)).to_be_focused()
        page.keyboard.press("ArrowRight")
        expect(teal).to_be_focused()
        teal.press("Enter")
        expect(panel.get_by_role("button", name="Bold State", exact=True)).to_have_attribute("aria-pressed", "true")
        expect(panel.get_by_role("button", name="Bold State", exact=True)).to_have_css("background-color", "rgb(247, 232, 224)")
        panel.get_by_role("button", name="Italic State", exact=True).click()
        panel.get_by_role("button", name="Underline State", exact=True).click()
        state_row = panel.locator("tbody tr").first
        assert state_row.locator("th[scope='row']").evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(69, 129, 142)"
        assert panel.get_by_role("textbox", name="State 50 Free", exact=True).evaluate("node => getComputedStyle(node).borderTopWidth") == "1px"
        page.get_by_role("button", name="Add achievement", exact=True).click()
        panel.get_by_role("textbox", name="Achievement 2", exact=True).fill("Regional")
        panel.get_by_role("textbox", name="Regional 50 Free", exact=True).fill("35.00")
        expect(panel.get_by_role("button", name="Italic Regional", exact=True)).to_have_attribute("aria-pressed", "true")
        expect(panel.get_by_role("button", name="Bold Regional", exact=True)).to_have_attribute("aria-pressed", "false")
        panel.locator(".standards-table-wrap").evaluate("node => { node.scrollLeft = node.scrollWidth; }")
        trash = panel.get_by_role("button", name="Delete Regional", exact=True)
        box = trash.bounding_box()
        assert box and 0 <= box["x"] < 1280
        trash.click()
        achievement_dialog = page.get_by_role("dialog", name="Delete achievement", exact=True)
        expect(achievement_dialog).to_be_visible()
        assert achievement_dialog.locator(".app-dialog-card").evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(250, 248, 244)"
        achievement_dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(panel.get_by_role("textbox", name="Regional 50 Free", exact=True)).to_have_value("35.00")
        trash.click()
        achievement_dialog.get_by_role("button", name="Delete achievement", exact=True).click()
        expect(panel.get_by_role("textbox", name="Achievement 2", exact=True)).to_have_count(0)
        expect(panel.get_by_role("textbox", name="State 50 Free", exact=True)).to_have_value("28.50")
        panel.locator(".standards-table-wrap").evaluate("node => { node.scrollLeft = 0; }")
        page.screenshot(path="/tmp/swimresults-standards-editor.png", full_page=True)
        age_tab = page.get_by_role("tab", name="Female 11", exact=True)
        age_tab.focus()
        age_tab.press("ArrowRight")
        expect(page.get_by_role("tab", name="Female 12", exact=True)).to_have_attribute("aria-selected", "true")
        expect(page.get_by_role("tab", name="Female 12", exact=True)).to_be_focused()
        page.get_by_role("tab", name="Female 12", exact=True).click()
        expect(page.get_by_role("tabpanel", name="Female 12", exact=True).get_by_text("No achievements in this table.")).to_be_visible()
        page.get_by_role("tab", name="LCM", exact=True).click()
        page.get_by_role("tab", name="SCY", exact=True).click()
        page.get_by_role("tab", name="Female 11", exact=True).click()
        expect(panel.get_by_role("textbox", name="State 50 Free", exact=True)).to_have_value("28.50")
        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("link", name="Back to Manage", exact=True).click()
        expect(page.get_by_role("heading", name="New standard", exact=True)).to_be_visible()
        assert mutations == []
        page.get_by_role("button", name="Save standard", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards")).to_be_visible()
        assert page.evaluate("window.__standardsDocument") == original_document
        row = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="Browser club standards")
        expect(row.get_by_role("checkbox")).to_be_checked()
        row.get_by_role("link", name="View / edit", exact=True).click()
        expect(page.get_by_role("heading", name="Edit standard", exact=True)).to_be_visible()
        page.get_by_role("tab", name="Female 11", exact=True).click()
        expect(page.get_by_role("tabpanel", name="Female 11", exact=True).get_by_role("textbox", name="State 50 Free", exact=True)).to_have_value("28.50")
        expect(page.get_by_role("button", name="Color for State", exact=True)).to_have_text("Dark cyan 1")
        for format_name in ("Bold", "Italic", "Underline"):
            expect(page.get_by_role("button", name=f"{format_name} State", exact=True)).to_have_attribute("aria-pressed", "true")
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("tab", name="LCM", exact=True).click()
        page.get_by_role("tab", name="SCY", exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.screenshot(path="/tmp/swimresults-standards-editor-mobile.png", full_page=True)
        page.get_by_role("link", name="Back to Manage", exact=True).click()
        standards_url = f"{base_url}/club/fmc/api/v1/standards"
        held_standards = []
        page.route(standards_url, lambda route: held_standards.append(route))
        with page.expect_request(standards_url):
            page.evaluate("""() => {
                SwimLib.invalidateStandards();
                window.__oldStandards = SwimLib.fetchStandards().then(() => 'fulfilled', error => error.name);
            }""")
        row.get_by_role("checkbox").uncheck()
        expect(row.get_by_role("checkbox")).not_to_be_checked()
        expect(row.get_by_role("checkbox")).to_be_enabled()
        assert page.evaluate("window.__oldStandards") == "AbortError"
        for route in held_standards:
            route.abort()
        page.unroute(standards_url)
        rows = page.evaluate("window.SwimLib.fetchStandards().then(data => data.standards)")
        assert all(not (item["age_group"] == "11" and item["gender"] == "Female") for item in rows)
        row.get_by_role("checkbox").check()
        expect(row.get_by_role("checkbox")).to_be_enabled()
        page.evaluate("""() => {
            const manager = Alpine.$data(document.querySelector('[x-data="standardManager"]'));
            const item = manager.standards.find(item => item.name === 'Browser club standards');
            return SwimLib.apiRequest('/api/v1/standard-sets/' + item.standard_set_id, {
                method: 'PATCH', body: {revision: item.revision, enabled: true}, key: crypto.randomUUID(),
            });
        }""")
        row.get_by_role("checkbox").uncheck()
        expect(page.locator('[x-data="standardManager"] [role="alert"]').first).to_contain_text("This standard changed")
        expect(row.get_by_role("checkbox")).to_be_checked()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        row.get_by_role("button", name="Delete Browser club standards", exact=True).click()
        dialog = page.get_by_role("dialog", name="Delete standard", exact=True)
        expect(dialog.get_by_role("heading", name="Delete standard", exact=True)).to_be_visible()
        assert dialog.locator(".app-dialog-card").evaluate("node => getComputedStyle(node).backgroundColor") == "rgb(250, 248, 244)"
        expect(dialog.get_by_role("button", name="Delete standard", exact=True)).to_have_css("background-color", "rgb(141, 37, 25)")
        expect(dialog.locator(".app-dialog-card")).to_have_css("opacity", "1")
        page.screenshot(path="/tmp/swimresults-standards-delete.png", full_page=True)
        dialog.press("Escape")
        expect(row).to_have_count(1)
        row.get_by_role("button", name="Delete Browser club standards", exact=True).click()
        page.get_by_role("dialog", name="Delete standard").get_by_role("button", name="Delete standard", exact=True).click()
        expect(row).to_have_count(0)
        assert errors == []
        assert violations == []


def test_manage_settings_search_sections_history_and_mobile_with_csp() -> None:
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations, requests = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportSettingsViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportSettingsViolation(event.violatedDirective)); window.settingsDocument = crypto.randomUUID();")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage")
        navigation = page.get_by_role("navigation", name="Settings sections")
        search = page.get_by_role("searchbox", name="Search settings")
        expect(navigation.get_by_role("link")).to_have_count(5)
        expect(page.get_by_role("heading", name="Current season", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).not_to_be_visible()
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).not_to_be_visible()
        sidebar = page.locator(".settings-sidebar").bounding_box()
        content = page.locator(".settings-content").bounding_box()
        assert sidebar["x"] + sidebar["width"] < content["x"]
        assert search.bounding_box()["y"] < navigation.bounding_box()["y"]
        menu = page.locator(".topnav-more:visible").first
        menu.locator("summary").click()
        expect(menu).to_have_attribute("open", "")
        search.click()
        expect(menu).not_to_have_attribute("open", "")
        menu.locator("summary").click()
        page.keyboard.press("Escape")
        expect(menu).not_to_have_attribute("open", "")
        page.wait_for_load_state("networkidle")
        document_id = page.evaluate("window.settingsDocument")
        section_identity = page.evaluate("document.querySelector('[data-settings-section=standards]').settingsIdentity = crypto.randomUUID()")
        page.on("request", lambda request: requests.append(request.url))
        navigation.get_by_role("link", name="Your standards", exact=True).click()
        expect(page).to_have_url(f"{base_url}/club/fmc/manage?section=standards")
        expect(page.get_by_role("table", name="Your standards", exact=True)).to_be_visible()
        navigation.get_by_role("link", name="Coach accounts", exact=True).focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).to_be_visible()
        page.go_back()
        expect(navigation.get_by_role("link", name="Your standards", exact=True)).to_have_attribute("aria-current", "page")
        page.go_forward()
        expect(navigation.get_by_role("link", name="Coach accounts", exact=True)).to_have_attribute("aria-current", "page")
        search.fill("  motivational color  ")
        expect(navigation.get_by_role("link")).to_have_count(1)
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        expect(page.get_by_role("status", exact=True)).to_have_text("1 section found")
        navigation.get_by_role("link", name="Your standards", exact=True).click()
        expect(search).to_have_value("")
        expect(navigation.get_by_role("link")).to_have_count(5)
        search.fill("_%")
        expect(page.get_by_role("heading", name="No settings found", exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).not_to_be_visible()
        expect(navigation.get_by_role("link")).to_have_count(0)
        page.get_by_role("button", name="Clear settings search", exact=True).click()
        expect(search).to_be_focused()
        expect(page.get_by_role("table", name="Your standards", exact=True)).to_be_visible()
        search.fill("pending permissions")
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).to_be_visible()
        page.get_by_role("button", name="Clear settings search", exact=True).click()
        assert page.evaluate("window.settingsDocument") == document_id
        assert page.evaluate("document.querySelector('[data-settings-section=standards]').settingsIdentity") == section_identity
        assert requests == []
        page.screenshot(path="/tmp/swimresults-settings-desktop.png", full_page=True)

        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/team-results/swimmers'))")
        expect(page.locator(".swimmer-card").filter(has_text="Alice Example")).to_be_visible()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/manage?section=coaches'))")
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).to_be_visible()
        assert page.evaluate("window.settingsDocument") == document_id
        page.wait_for_load_state("networkidle")
        requests.clear()
        search.fill("regional")
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        navigation.get_by_role("link", name="Your standards", exact=True).click()
        navigation.get_by_role("link", name="Current season", exact=True).click()
        expect(page.get_by_role("heading", name="Current season", exact=True)).to_be_visible()
        assert requests == []

        page.goto(f"{base_url}/club/fmc/manage?section=coaches")
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_role("heading", name="Coach accounts", exact=True)).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=unknown")
        expect(page.get_by_role("heading", name="Current season", exact=True)).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        sidebar = page.locator(".settings-sidebar").bounding_box()
        content = page.locator(".settings-content").bounding_box()
        assert sidebar["y"] + sidebar["height"] <= content["y"]
        for label in ("Current season", "Your standards", "Coach accounts", "Club branding and appearance"):
            navigation.get_by_role("link", name=label, exact=True).click()
            expect(page.get_by_role("heading", name=label, exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        search.fill("archive")
        expect(page.get_by_role("link", name="Open Archive", exact=True)).to_be_visible()
        page.get_by_role("button", name="Clear settings search", exact=True).click()
        page.screenshot(path="/tmp/swimresults-settings-mobile.png", full_page=True)
        assert errors == []
        assert violations == []


def test_standard_age_tab_actions_preserve_course_drafts_and_confirm_discard() -> None:
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, violations, mutations = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportAgeViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportAgeViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage/standards/new")
        original_document = page.evaluate("window.__ageDocument = crypto.randomUUID()")
        page.on("request", lambda request: mutations.append(request.url) if request.method in {"POST", "PUT", "PATCH", "DELETE"} else None)
        page.get_by_role("textbox", name="Standard name").fill("Age tab standards")
        page.get_by_role("checkbox", name="Female 11", exact=True).check()
        page.get_by_role("checkbox", name="Male 12", exact=True).check()
        page.get_by_role("button", name="Continue to tables").click()
        expect(page.get_by_role("button", name="Change ages")).to_have_count(0)
        for course, value in (("SCY", "28.50"), ("SCM", "30.10"), ("LCM", "31.10")):
            page.get_by_role("tab", name=course, exact=True).click()
            page.get_by_role("tab", name="Female 11", exact=True).click()
            page.get_by_role("button", name="Add achievement", exact=True).click()
            page.get_by_role("textbox", name="Achievement 1", exact=True).fill("State")
            page.get_by_role("textbox", name="State 50 Free", exact=True).fill(value)
        course_bar = page.locator('.standards-course-bar')
        assert course_bar.get_by_role('button', name='Add achievement').bounding_box()['y'] < page.locator('.standards-age-bar').bounding_box()['y']
        expect(page.get_by_role('button', name='Save standard').locator('svg')).to_have_count(1)
        page.get_by_role("button", name="Add ages", exact=True).click()
        add = page.get_by_role("dialog", name="Add ages", exact=True)
        expect(add.get_by_role("checkbox", name="Female 11", exact=True)).to_have_count(0)
        add.get_by_role("checkbox", name="Female 10", exact=True).check()
        add.get_by_role("checkbox", name="Male 10", exact=True).check()
        add.get_by_role("button", name="Add selected ages", exact=True).click()
        expect(page.get_by_role("tab", name="Female 10", exact=True)).to_be_focused()
        expect(page.get_by_role("tablist", name="Age and gender tables").get_by_role("tab")).to_have_text(["Female 10", "Male 10", "Female 11", "Male 12"])
        for course, value in (("SCY", "28.50"), ("SCM", "30.10"), ("LCM", "31.10")):
            page.get_by_role("tab", name=course, exact=True).click()
            page.get_by_role("tab", name="Female 11", exact=True).click()
            expect(page.get_by_role("textbox", name="State 50 Free", exact=True)).to_have_value(value)
        page.get_by_role("button", name="Remove Male 12 tables", exact=True).click()
        remove = page.get_by_role("dialog", name="Remove age tables", exact=True)
        expect(remove).to_contain_text("SCY, SCM, and LCM")
        page.keyboard.press("Escape")
        expect(page.get_by_role("tab", name="Male 12", exact=True)).to_be_visible()
        page.get_by_role("button", name="Remove Male 12 tables", exact=True).click()
        remove.get_by_role("button", name="Remove age tables", exact=True).click()
        expect(page.get_by_role("button", name="Add ages", exact=True)).to_be_focused()
        for course in ("SCY", "SCM", "LCM"):
            page.get_by_role("tab", name=course, exact=True).click()
            expect(page.get_by_role("tab", name="Male 12", exact=True)).to_have_count(0)
        assert mutations == []
        page.once("dialog", lambda dialog: dialog.dismiss())
        assert page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/manage?section=standards'))") == {"cancelled": True}
        expect(page.get_by_role("heading", name="New standard", exact=True)).to_be_visible()
        page.get_by_role("button", name="Save standard", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        assert page.evaluate("window.__ageDocument") == original_document
        row = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="Age tab standards")
        row.get_by_role("link", name="View / edit", exact=True).click()
        expect(page.get_by_role("heading", name="Edit standard", exact=True)).to_be_visible()
        saved = page.evaluate("JSON.parse(document.querySelector('[data-standard-editor]').textContent).standard.tables")
        assert len(saved) == 9
        assert {(tab['age_group'], tab['gender']) for tab in saved} == {('10', 'F'), ('10', 'M'), ('11', 'F')}
        assert {tab['course']: tab['rows'][0]['times']['50 FR'] for tab in saved if tab['age_group'] == '11'} == {'SCY': '28.50', 'SCM': '30.10', 'LCM': '31.10'}
        page.set_viewport_size({"width": 390, "height": 844})
        for name in ("Female 10", "Male 10", "Female 11"):
            page.get_by_role("button", name=f"Remove {name} tables", exact=True).click()
            remove.get_by_role("button", name="Remove age tables", exact=True).click()
        expect(page.get_by_role("button", name="Save standard", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="Add achievement", exact=True)).to_be_disabled()
        expect(page.get_by_role("button", name="Add ages", exact=True)).to_be_visible()
        page.get_by_role("button", name="Add ages", exact=True).click()
        add.get_by_role("checkbox", name="Female 9 & under", exact=True).check()
        add.get_by_role("button", name="Add selected ages", exact=True).click()
        expect(page.get_by_role("tab", name="Female 9 & under", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        page.get_by_role("button", name="Discard changes", exact=True).click()
        discard = page.get_by_role("dialog", name="Discard changes?", exact=True)
        discard.get_by_role("button", name="Keep editing", exact=True).click()
        expect(page.get_by_role("tab", name="Female 9 & under", exact=True)).to_be_visible()
        page.get_by_role("button", name="Discard changes", exact=True).click()
        discard.get_by_role("button", name="Discard changes", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        assert page.evaluate("window.__ageDocument") == original_document
        row.get_by_role("link", name="View / edit", exact=True).click()
        expect(page.get_by_role("heading", name="Edit standard", exact=True)).to_be_visible()
        assert page.evaluate("JSON.parse(document.querySelector('[data-standard-editor]').textContent).standard.tables") == saved
        assert len(mutations) == 1 and errors == [] and violations == []


def test_saved_standard_styles_reach_result_tags_sheet_swimmer_and_analysis() -> None:
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportAppearanceViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportAppearanceViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        payload = {"name": "Styled club goals", "tables": [{"age_group": "15-16", "gender": "F", "course": "SCY", "rows": [{"label": "Club State", "times": {"100 FR": "53.00"}, "appearance": {"color": "#177e89", "bold": True, "italic": True, "underline": True}}]}]}
        created = page.evaluate("payload => SwimLib.apiRequest('/api/v1/standard-sets', {method: 'POST', body: payload, key: crypto.randomUUID()})", payload)
        assert created["enabled"] is True
        page.goto(f"{base_url}/club/fmc/team-results/swimmers")
        with page.expect_response(lambda response: "/api/v1/athletes/1?" in response.url and "include=" not in response.url) as detail_response:
            page.locator(".swimmer-card").filter(has_text="Alice Example").click()
        free = next(row for row in detail_response.value.json()["data"]["results"] if row["event_name"] == "100 Y Free")
        assert {cut["style"] for cut in free["current_comparison"]["senior_cuts"] if cut["qualified"]} == {"cutoff-regional", "cutoff-age-group"}
        assert free["standard_label"] == "Club State"
        assert free["standards_basis"]["club_versions"][0]["standard_set_id"] == created["standard_set_id"]
        free_row = page.locator(".results-desktop-table tbody tr").filter(has_text="100 Y Free").first
        expect(free_row.locator(".cutoff-regional")).to_have_count(0)
        expect(free_row.locator(".cutoff-age-group")).to_contain_text("Championships")
        badge = page.locator(".results-root table .status-pill").filter(has_text="Club State").first
        expect(badge).to_be_visible()
        def assert_appearance(locator):
            badge = locator.evaluate("node => node.classList.contains('status-pill')")
            colors = ["rgb(220, 234, 233)", "rgb(21, 113, 123)"] if badge else ["rgb(23, 126, 137)", "rgb(255, 253, 250)"]
            assert locator.evaluate("node => { const style = getComputedStyle(node); return [style.backgroundColor, style.color, style.fontWeight, style.fontStyle, style.textDecorationLine]; }") == [*colors, "700", "italic", "underline"]
        assert_appearance(badge)
        page.set_viewport_size({"width": 390, "height": 844})
        mobile_badge = page.locator(".result-mobile-status .status-pill").filter(has_text="Club State").first
        expect(mobile_badge).to_be_visible()
        assert_appearance(mobile_badge)
        page.set_viewport_size({"width": 1440, "height": 900})
        page.get_by_role("button", name="Analyze", exact=True).click()
        analysis = page.get_by_role("dialog", name="Swimmer analysis")
        expect(analysis).to_be_visible()
        with page.expect_response(lambda response: "event_name=100" in response.url and "include=history" in response.url) as history_response:
            analysis.locator('select').first.select_option("100 Y Free|Y")
        custom_reference = next(row for row in history_response.value.json()["data"]["history"]["national_standards"] if row["label"] == "Club State")
        assert custom_reference == {"label": "Club State", "time": "53.00", "seconds": 53.0, "appearance": payload["tables"][0]["rows"][0]["appearance"]}
        chart_label = analysis.locator(".analysis-standard-label").filter(has_text="Club State")
        expect(chart_label).to_be_visible()
        expect(chart_label).to_have_css("fill", "rgb(21, 113, 123)")
        expect(chart_label).to_have_css("font-weight", "700")
        expect(chart_label).to_have_css("font-style", "italic")
        expect(chart_label).to_have_css("text-decoration-line", "underline")
        chart_line = chart_label.locator("xpath=preceding-sibling::*[1]")
        expect(chart_line).to_have_css("stroke", "rgb(21, 113, 123)")
        expect(chart_line).to_have_css("opacity", "1")
        analysis.get_by_role("button", name="Close", exact=True).click()
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        cell = page.locator(".sheet-meet-row td[data-col-index]").filter(has_text="52.10").first
        expect(cell).to_have_text("52.10")
        expect(cell).to_have_css("background-color", "rgb(23, 126, 137)")
        if page.locator(".sheet-standards-toggle").get_attribute("aria-expanded") == "false":
            page.locator(".sheet-standards-toggle").click()
        reference = page.locator(".sheet-standards-table th").filter(has_text="Club State")
        expect(reference).to_be_visible()
        assert_appearance(reference)
        page.get_by_role("button", name="Hide standards", exact=True).click()
        cell.click()
        inspector_badge = page.locator(".cell-inspector-body .status-pill").filter(has_text="Club State Standard")
        expect(inspector_badge).to_be_visible()
        assert_appearance(inspector_badge)
        qualifications = page.locator(".cell-inspector-meta > div").filter(has_text="Championships Qualifier")
        assert qualifications.evaluate("node => { const text = document.createRange(); text.selectNodeContents(node.querySelector('dt')); return text.getBoundingClientRect().right < node.querySelector('dd').getBoundingClientRect().left; }")
        page.screenshot(path="/tmp/swimresults-standards-sheet.png", full_page=True)
        page.set_viewport_size({"width": 390, "height": 844})
        expect(inspector_badge).to_be_visible()
        assert_appearance(inspector_badge)
        assert qualifications.evaluate("node => { const text = document.createRange(); text.selectNodeContents(node.querySelector('dt')); return text.getBoundingClientRect().right < node.querySelector('dd').getBoundingClientRect().left; }")
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        assert errors == []
        assert violations == []


def test_copied_illinois_styles_reach_qualification_tags_and_sheet_inspector() -> None:
    with admin_browser_app(configure_current=True, athlete_age=11) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportQualificationViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportQualificationViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        reference = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="Illinois Age Groups and Regionals")
        reference.get_by_role("link", name="Copy and edit", exact=True).click()
        page.get_by_label("First season", exact=True).select_option("29")
        page.get_by_label("Last season", exact=True).select_option("30")
        page.get_by_role("tab", name="Female 11", exact=True).click()
        panel = page.get_by_role("tabpanel", name="Female 11", exact=True)
        panel.get_by_role("textbox", name="Regional 100 Free", exact=True).fill("55.00")
        panel.get_by_role("textbox", name="State 100 Free", exact=True).fill("53.00")
        panel.get_by_role("button", name="Color for State", exact=True).click()
        picker = page.get_by_role("dialog", name="Color for State", exact=True)
        picker.get_by_role("button", name="Dark cyan 1", exact=True).click()
        panel.get_by_role("button", name="Italic State", exact=True).click()
        panel.get_by_role("button", name="Underline State", exact=True).click()
        page.get_by_role("button", name="Save standard", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        page.goto(f"{base_url}/club/fmc/team-results/swimmers")
        page.locator(".swimmer-card").filter(has_text="Alice Example").click()
        free_row = page.locator(".results-desktop-table tbody tr").filter(has_text="100 Y Free").first
        expect(free_row.locator(".cutoff-age-group").filter(has_text=re.compile("^State$"))).to_be_visible()
        badge = free_row.locator(".status-pill").filter(has_text="Current: State")
        expect(badge).to_have_text("Current: State")
        def assert_appearance(locator):
            expect(locator).to_have_css("background-color", "rgb(227, 234, 234)" if locator.evaluate("node => node.classList.contains('status-pill')") else "rgb(69, 129, 142)")
            expect(locator).to_have_css("font-weight", "700")
            expect(locator).to_have_css("font-style", "italic")
            expect(locator).to_have_css("text-decoration-line", "underline")
        assert_appearance(badge)
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="11"]) span').click()
        cell = page.locator(".sheet-meet-row td[data-col-index]").filter(has_text="52.10").first
        expect(cell).to_have_text("52.10")
        expect(cell).to_have_css("background-color", "rgb(69, 129, 142)")
        if page.locator(".sheet-standards-toggle").get_attribute("aria-expanded") == "false":
            page.locator(".sheet-standards-toggle").click()
        assert_appearance(page.locator(".sheet-cut-label").filter(has_text="State 11").first)
        page.get_by_role("button", name="Hide standards", exact=True).click()
        cell.click()
        inspector_badge = page.locator(".cell-inspector-body .status-pill").filter(has_text="State ✓")
        expect(inspector_badge).to_have_text("State ✓")
        assert_appearance(inspector_badge)
        expect(page.locator(".cell-inspector-meta")).to_contain_text("State Qualifier ✓")
        page.set_viewport_size({"width": 390, "height": 844})
        expect(inspector_badge).to_be_visible()
        assert_appearance(inspector_badge)
        assert errors == [] and violations == []


def test_login_password_toggle_survives_dynamic_navigation_and_csp() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page_errors: list[str] = []
        data_requests: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.on(
            "request",
            lambda request: data_requests.append(request.url)
            if request.resource_type in {"xhr", "fetch"}
            else None,
        )
        page.add_init_script(
            """
            window.__loginCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
              window.__loginCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
            """
        )

        origin, club_path = base_url.split("/club/", 1)
        page.goto(f"{origin}/signup")
        expect(page.get_by_role("heading", name="Select your club to register")).to_be_visible()
        club_search = page.get_by_label("Search clubs")
        fmc_row = page.locator('tr[data-club-name="FMC Swim"]')
        rise_row = page.locator('tr[data-club-name="Rise Aquatic Club"]')
        expect(fmc_row).to_be_visible()
        expect(rise_row).to_be_visible()
        requests_before_search = len(data_requests)
        club_search.fill("rise")
        expect(fmc_row).to_be_hidden()
        expect(rise_row).to_be_visible()
        club_search.fill("not a club")
        expect(page.get_by_text("No clubs match your search.", exact=True)).to_be_visible()
        assert len(data_requests) == requests_before_search

        page.get_by_role("link", name="Sign in", exact=True).click()
        expect(page.locator('.login-form input[name="email"]')).to_have_count(1)
        password = page.locator('.login-form input[name="password"]')
        toggle = page.get_by_role("button", name="Show password")
        expect(password).to_have_attribute("type", "password")
        expect(toggle.locator("svg")).to_have_count(2)
        toggle.click()
        expect(password).to_have_attribute("type", "text")
        expect(page.get_by_role("button", name="Hide password")).to_be_visible()

        page.get_by_role("link", name="Sign up", exact=True).click()
        expect(page.get_by_role("heading", name="Select your club to register")).to_be_visible()
        requests_before_search = len(data_requests)
        page.get_by_label("Search clubs").fill("fmc")
        expect(page.locator('tr[data-club-name="Rise Aquatic Club"]')).to_be_hidden()
        assert len(data_requests) == requests_before_search
        page.get_by_role("link", name="Register for FMC Swim").click()
        expect(page.get_by_role("heading", name="Create FMC Swim account")).to_be_visible()
        signup_password = page.locator('input[name="password"]')
        signup_confirmation = page.locator('input[name="confirm_password"]')
        expect(signup_password).to_have_attribute("type", "password")
        expect(signup_confirmation).to_have_attribute("type", "password")
        page.get_by_role("button", name="Show password", exact=True).click()
        expect(signup_password).to_have_attribute("type", "text")
        expect(signup_confirmation).to_have_attribute("type", "password")
        page.get_by_role("button", name="Show password confirmation").click()
        expect(signup_confirmation).to_have_attribute("type", "text")

        page.goto(f"{origin}/club/{club_path}/signup")
        expect(page.get_by_role("heading", name="Create FMC Swim account")).to_be_visible()
        page.get_by_role("button", name="Show password confirmation").click()
        expect(page.locator('input[name="confirm_password"]')).to_have_attribute("type", "text")
        page.get_by_role("link", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
        dynamic_password = page.locator('.login-form input[name="password"]')
        page.get_by_role("button", name="Show password").click()
        expect(dynamic_password).to_have_attribute("type", "text")

        page.fill('input[name="email"]', "example@example.com")
        page.fill('input[name="password"]', "1234")
        page.get_by_role("button", name="Sign In", exact=True).click()
        expect(page.get_by_role("heading", name="Choose an account")).to_be_visible()
        page.get_by_role("button", name="FMC Swim", exact=True).click()
        expect(page.locator(".topnav-logout")).to_be_attached()

        assert page_errors == []
        assert page.evaluate("window.__loginCspViolations") == []


def test_mobile_navigation_keeps_focus_and_club_context() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        login(page, base_url)

        trigger = page.get_by_role("button", name="Open navigation")
        trigger.click()
        drawer = page.get_by_role("navigation", name="Mobile navigation")
        expect(drawer).to_be_visible()
        expect(page.get_by_role("button", name="Close navigation")).to_be_focused()
        assert page.evaluate("document.body.style.overflow") == "hidden"

        page.keyboard.press("Escape")
        expect(drawer).not_to_be_visible()
        expect(trigger).to_be_focused()
        assert page.evaluate("document.body.style.overflow") == ""

        trigger.click()
        drawer.get_by_role("link", name="Roster", exact=True).click()
        expect(page.get_by_role("heading", name="Roster", exact=True)).to_be_visible()
        assert page.url.endswith("/club/fmc/roster")
        expect(drawer).not_to_be_visible()


def test_relay_editor_applies_a_custom_lineup() -> None:
    with browser_app(include_relay_results=True, configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/relays")

        filters = page.locator(".detail-toolbar select")
        filters.nth(0).select_option("Y")
        filters.nth(1).select_option("F")
        filters.nth(2).select_option("15-16")
        filters.nth(3).select_option("400_free")

        relay_card = page.locator(".relay-card")
        expect(relay_card).to_be_visible()
        expect(relay_card.locator("tbody tr")).to_have_count(4)
        relay_card.get_by_role("button", name="Edit Lineup").click()

        editor = page.locator(".relay-editor-modal")
        expect(editor).to_be_visible()
        page.keyboard.press("Escape")
        expect(editor).not_to_be_visible()
        expect(relay_card.get_by_role("button", name="Edit Lineup")).to_be_focused()
        relay_card.get_by_role("button", name="Edit Lineup").click()
        expect(editor.locator('input[type="checkbox"]:checked')).to_have_count(4)
        editor.locator('input[placeholder="SS.ss or M:SS.ss"]').first.fill("50.00")
        editor.get_by_role("button", name="Apply Lineup").click()

        expect(editor).not_to_be_visible()
        expect(relay_card).to_contain_text("Coach Custom")
        expect(relay_card.get_by_role("button", name="Reset")).to_be_visible()


def test_relay_loading_preserves_recommendations_across_dynamic_navigation_and_scope_changes() -> None:
    with browser_app(include_relay_results=True, configure_current=True) as (base_url,_), browser_pages() as browser:
        page=browser.new_page(viewport={'width':1440,'height':1000})
        errors=[];reads=[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda request:reads.append(request.url) if '/reports/relays?' in request.url else None)
        page.add_init_script("window.relayCsp=[];window.relayDocument=crypto.randomUUID();addEventListener('securitypolicyviolation',e=>relayCsp.push(e.violatedDirective));")
        login(page,base_url)
        page.goto(base_url+'/relays')
        filters=page.locator('.detail-toolbar select')
        for index,value in enumerate(('Y','F','15-16','400_free')):
            filters.nth(index).select_option(value)
        expect(page.locator('.relay-card')).to_be_visible()
        payload=page.evaluate("Alpine.$data(document.querySelector('[x-data=relayApp]')).card.payload")
        assert [(leg['swimmer_id'],leg['time_seconds']) for leg in payload['optimal']['legs']]==[(7,58),(19,58.5),(29,59.5),(1,51.6)]
        document=page.evaluate('relayDocument')
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/meets'))")
        expect(page.locator('.meet-table')).to_be_visible()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/relays'))")
        expect(page.locator('.relay-card')).to_be_visible()
        assert page.evaluate("Alpine.$data(document.querySelector('[x-data=relayApp]')).card.payload")==payload
        filters.nth(1).select_option('M')
        expect(page.locator('.relay-card')).to_contain_text('complete')
        page.wait_for_function("!Alpine.$data(document.querySelector('[x-data=relayApp]')).loading")
        empty=page.evaluate("Alpine.$data(document.querySelector('[x-data=relayApp]')).card.payload")
        assert empty['available_swimmers']==[] and empty['optimal']['total_seconds'] is None
        assert len(reads)==3
        assert page.evaluate('relayDocument')==document
        assert errors==[] and page.evaluate('relayCsp')==[]


def test_diagnostics_automatically_samples_response_time_without_refresh() -> None:
    with admin_browser_app() as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        metric_responses: list[str] = []
        page.on(
            "response",
            lambda response: metric_responses.append(response.url)
            if "/admin/diagnostics/metrics?ping=" in response.url
            else None,
        )

        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()

        page.locator("#main-content").get_by_role("link", name="Diagnostics").click()
        expect(page.get_by_role("heading", name="Diagnostics")).to_be_visible()
        average_card = page.locator(".diagnostics-cards .detail").filter(has_text="Avg response")
        cpu_card = page.locator(".diagnostics-cards .detail").filter(has_text="App CPU (one core)")
        expect(average_card.locator("strong")).not_to_have_text("—")
        expect(average_card.locator(".muted")).to_contain_text("updated")
        expect(cpu_card.locator("strong")).not_to_have_text("—")
        expect(cpu_card.locator(".muted")).to_contain_text("ms CPU over")
        page.wait_for_timeout(4500)

        assert len(metric_responses) >= 2
        assert all("ping=" in response_url for response_url in metric_responses)
        sample_state = average_card.evaluate(
            "element => { const data = Alpine.$data(element.closest('[x-data]')); return { count: data.requestSamples, times: data.responseTimes }; }"
        )
        assert sample_state["count"] >= 2
        assert len(sample_state["times"]) >= 2
        assert all(value > 0 for value in sample_state["times"])


def test_admin_activity_scrolls_past_200_actions_and_stops_diagnostics_polling() -> None:
    from datetime import UTC, datetime
    from swimresults.admin.audit.repository import insert_audit_log

    def seed(fixture):
        with connect_test_db(fixture.db_path) as db:
            for index in range(205):
                insert_audit_log(db, {
                    "occurred_at": datetime.now(UTC).isoformat(), "level": "info",
                    "category": "data_export", "action": "spreadsheet.results_exported",
                    "description": f"Export {index}", "club_slug": "fmc", "actor_type": "coach",
                    "metadata_json": "{}",
                })
        db.close()

    with admin_browser_app(fixture_hook=seed) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 850})
        errors, metrics = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("request", lambda request: metrics.append(request.url) if "/admin/diagnostics/metrics?" in request.url else None)
        page.add_init_script("window.adminCspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.adminCspErrors.push(e.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')

        sidebar = page.get_by_role("navigation", name="Settings sections")
        page.get_by_role("searchbox", name="Search settings").fill("exports")
        expect(sidebar.get_by_role("link")).to_have_count(1)
        sidebar.get_by_role("link", name="Activity").click()
        expect(page.get_by_role("heading", name="Activity", exact=True)).to_be_visible()
        page.get_by_label("Action", exact=True).select_option("spreadsheet.results_exported")
        page.get_by_role("button", name="Apply filters").click()
        expect(page).to_have_url(re.compile(r"action=spreadsheet.results_exported"))
        page.reload()
        entries = page.locator("[data-audit-entry]")
        scroller = page.locator("[data-audit-stream] .diagnostics-log-wrap")
        for count in (50, 100, 150, 200):
            expect(entries).to_have_count(count)
            scroller.evaluate("element => { element.scrollTop = element.scrollHeight; }")
        expect(entries).to_have_count(205)
        assert [row.split("\n")[0] for row in entries.locator("td:nth-child(2)").all_inner_texts()] == [
            f"Export {index}" for index in reversed(range(205))
        ]
        expect(page.get_by_text("End of retained history.")).to_be_visible()
        page.evaluate("window.adminDocument = window.crypto.randomUUID()")
        document = page.evaluate("adminDocument")
        sidebar.get_by_role("link", name="Diagnostics", exact=True).click()
        expect(page.get_by_role("heading", name="Diagnostics")).to_be_visible()
        expect(page.locator(".diagnostics-cards .detail").filter(has_text="Avg response").locator("strong")).not_to_have_text("—")
        sidebar.get_by_role("link", name="Coach accounts").click()
        expect(page.get_by_role("heading", name="Coach accounts")).to_be_visible()
        request_count = len(metrics)
        page.wait_for_timeout(2200)
        assert len(metrics) == request_count
        assert page.evaluate("adminDocument") == document
        assert errors == [] and page.evaluate("adminCspErrors") == []


def test_home_and_season_setup_are_boxed_and_interactive() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.add_init_script(
            """
            window.__seasonCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
              window.__seasonCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
            """
        )
        login(page, base_url)

        page.goto(f"{base_url}/")
        expect(page.get_by_role("heading", name="Home", exact=True)).to_be_visible()
        expect(page.locator(".topnav-link.active")).to_have_text("Home")
        expect(page.get_by_role("link", name="Edit current season")).to_have_count(0)
        setup_card = page.locator(".dashboard-season-setup")
        expect(setup_card).to_be_visible()
        assert setup_card.evaluate("element => getComputedStyle(element).borderTopWidth") == "1px"
        page.screenshot(path="/tmp/swimresults-home.png", full_page=True)

        page.get_by_role("link", name="Set up 2026-2027 Short Course").click()
        settings = page.locator(".season-settings-card")
        expect(settings).to_be_visible()
        assert settings.evaluate("element => element.tagName") == "SECTION"
        assert settings.evaluate("element => getComputedStyle(element).borderTopWidth") == "1px"
        for index in range(page.locator(".season-settings-card select").count()):
            select_box = page.locator(".season-settings-card select").nth(index).bounding_box()
            assert select_box is not None and select_box["height"] >= 50

        choices = page.locator(".season-choice")
        expect(choices).to_have_count(2)
        expect(page.locator('.season-choice-radio[value="upload"]')).to_be_checked()
        choices.nth(1).click(position={"x": 160, "y": 90})
        expect(page.locator('.season-choice-radio[value="copy"]')).to_be_checked()
        assert "is-selected" in (choices.nth(1).get_attribute("class") or "").split()

        page.get_by_role("button", name="Preview roster").click()
        preview = page.locator("dialog.season-roster-dialog")
        expect(preview).to_be_visible()
        expect(preview.get_by_role("button", name="Save and continue")).to_be_visible()
        expect(page.locator("dialog .season-review-list")).to_have_count(1)
        expect(page.locator(".season-roster-card > .season-review-list")).to_have_count(0)
        page.screenshot(path="/tmp/swimresults-season-setup-preview.png", full_page=True)

        preview.get_by_role("button", name="Close roster preview").click()
        expect(preview).not_to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.locator(".season-setup-page").evaluate("element => { element.scrollTop = 0; }")
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        page.screenshot(path="/tmp/swimresults-season-setup-mobile.png", full_page=True)
        assert page_errors == []
        assert page.evaluate("window.__seasonCspViolations") == []


def test_edit_season_has_large_filtered_preview_and_correction_upload() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.add_init_script(
            """
            window.__seasonCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
              window.__seasonCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
            """
        )
        login(page, base_url)

        page.goto(f"{base_url}/current-season/setup")
        roster_csv = "\n".join(
            [
                "First Name,Last Name,DOB,Gender,USA Swimming ID",
                "Browser,Correction,2013-01-01,F,BROWSER1234567",
            ]
        )
        page.locator('.season-choice input[name="roster_file"]').set_input_files(
            {"name": "roster.csv", "mimeType": "text/csv", "buffer": roster_csv.encode("utf-8")}
        )
        page.get_by_role("button", name="Review replacement").click()
        expect(page.get_by_role("heading", name="Review roster replacement")).to_be_visible()
        page.get_by_role("button", name="Confirm roster replacement").click()
        expect(page.get_by_role("heading", name="Home", exact=True)).to_be_visible()

        page.goto(f"{base_url}/current-season/edit")
        expect(page.get_by_role("button", name="Upload roster correction")).to_be_visible()
        page.get_by_role("button", name="Preview roster").click()
        preview = page.locator("dialog.season-roster-dialog")
        expect(preview).to_be_visible()
        preview_box = preview.bounding_box()
        assert preview_box is not None and preview_box["width"] >= 1200
        expect(preview.locator(".season-roster-filters label")).to_have_count(3)
        preview.locator('input[type="search"]').fill("Browser Correction")
        expect(preview.locator(".season-review-row:visible")).to_have_count(1)
        preview.locator('.season-roster-filters select').nth(0).select_option("M")
        expect(preview.locator(".season-review-row:visible")).to_have_count(0)
        preview.get_by_role("button", name="Clear filters").click()
        expect(preview.locator(".season-review-row:visible")).to_have_count(1)
        page.screenshot(path="/tmp/swimresults-edit-season-preview.png", full_page=True)
        preview.get_by_role("button", name="Close roster preview").click()

        page.get_by_role("button", name="Upload roster correction").click()
        correction = page.locator("#season-correction-dialog")
        expect(correction).to_be_visible()
        expect(correction).to_contain_text("Matching archived swimmers are restored automatically")
        expect(correction.locator('input[name="roster_file"]')).to_be_visible()
        expect(correction.get_by_role("button", name="Review replacement")).to_be_visible()
        assert page_errors == []
        assert page.evaluate("window.__seasonCspViolations") == []


def test_mobile_meet_and_roster_interactions() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        login(page, base_url)

        page.goto(f"{base_url}/meets")
        page.locator(".split-menu summary").click()
        menu_box = page.locator(".split-menu-panel").bounding_box()
        assert menu_box is not None
        assert menu_box["x"] >= 0
        assert menu_box["x"] + menu_box["width"] <= 390
        page.get_by_role("button", name="Plan a future meet").click()
        expect(page.locator("#create-meet-dialog")).to_be_visible()
        page.locator("#create-meet-dialog").click(position={"x": 2, "y": 2})
        expect(page.locator("#create-meet-dialog")).not_to_be_visible()

        title_box = page.locator(".meet-table-name a:visible").first.bounding_box()
        menu_box = page.locator(".meet-row-menu:visible").first.bounding_box()
        assert title_box is not None
        assert menu_box is not None
        assert menu_box["x"] > title_box["x"]

        page.goto(f"{base_url}/roster")
        page.locator(".roster-row-profile").first.click()
        expect(page.locator(".profile-dialog")).to_be_visible()
        expect(page.get_by_role("link", name="Open individual times")).to_be_visible()

        page.goto(f"{base_url}/meets/{planned_meet_id}")
        expect(page.get_by_role("heading", name="Meet information")).to_be_visible()
        expect(page.get_by_role("link", name="Add results")).to_be_visible()
        expect(page.get_by_role("link", name="Mark entries")).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        action_box = page.locator(".meet-workspace-actions").bounding_box()
        assert action_box is not None
        assert action_box["x"] >= 0 and action_box["x"] + action_box["width"] <= 390
        page.screenshot(path="/tmp/swimresults-meet-detail-mobile.png", full_page=True)


def test_meet_list_workspace_filters_status_and_creation_paths() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        login(page, base_url)
        page.goto(f"{base_url}/meets")

        sidebar = page.locator(".meet-list-sidebar")
        table_panel = page.locator(".meet-table-panel")
        sidebar_box = sidebar.bounding_box()
        table_box = table_panel.bounding_box()
        assert sidebar_box is not None and table_box is not None
        assert sidebar_box["x"] < table_box["x"]
        assert page.locator(".meet-table-scroll").evaluate("element => getComputedStyle(element).overflow") == "auto"
        expect(page.locator(".meet-table thead th")).to_have_count(6)
        expect(page.locator(".meet-table-footer")).to_have_count(0)
        expect(page.get_by_role("heading", name="Meets (1)")).to_be_visible()
        expect(page.locator("#meet-season-filter")).to_have_value("30:short")
        expect(page.locator('#meet-season-filter option[value="30:short"]')).to_have_text("2026-2027 Short Course")
        expect(page.locator('#meet-season-filter option[value="30:long"]')).to_have_count(0)
        expect(page.locator('#meet-season-filter option[value="29:long"]')).to_have_text("2025-2026 Long Course")
        assert page.locator("#meet-season-filter option").evaluate_all(
            "options => options.slice(0, 2).map(option => option.value)"
        ) == ["30:short", "29:long"]
        expect(page.locator("#meet-course-filter")).to_have_count(0)
        expect(page.get_by_role("link", name="Browser Future Meet")).to_be_visible()
        expect(page.get_by_role("link", name="Browser Past Meet")).not_to_be_visible()

        page.locator("#meet-season-filter").select_option("")
        expect(page.get_by_role("heading", name="Meets (2)")).to_be_visible()
        meet_sort = page.get_by_role("button", name="Meet", exact=True)
        meet_sort.click()
        expect(page.locator(".meet-table-name a:visible")).to_have_text(["Browser Future Meet", "Browser Past Meet"])
        meet_sort.click()
        expect(page.locator(".meet-table-name a:visible")).to_have_text(["Browser Past Meet", "Browser Future Meet"])
        page.get_by_role("button", name="Past meets").click()
        expect(page.get_by_role("link", name="Browser Past Meet")).to_be_visible()
        expect(page.get_by_role("link", name="Browser Future Meet")).not_to_be_visible()
        expect(page.locator(".meet-table-status.is-needed")).to_contain_text("Results needed")
        expect(page.get_by_role("link", name="Upload results")).to_be_visible()

        page.locator("#meet-season-filter").select_option("29:long")
        expect(page.get_by_role("heading", name="Meets (1)")).to_be_visible()
        expect(page.get_by_role("link", name="Browser Past Meet")).to_be_visible()
        page.reload()
        expect(page.locator("#meet-season-filter")).to_have_value("29:long")
        assert "is-active" in (page.get_by_role("button", name="Past meets").get_attribute("class") or "").split()
        page.get_by_placeholder("Name or location").fill("no matching meet")
        expect(page.get_by_role("heading", name="No meets match these filters")).to_be_visible()
        page.get_by_role("button", name="Clear filters").click()
        expect(page.get_by_role("heading", name="Meets (2)")).to_be_visible()

        expect(page.get_by_role("button", name="Plan future meet")).to_contain_text("Enter dates, course, and location")
        expect(page.get_by_role("link", name="Add past meet")).to_contain_text("Upload a Hy-Tek file")
        page.get_by_role("button", name="Plan future meet").click()
        expect(page.locator("#create-meet-dialog")).to_be_visible()
        page.locator("#create-meet-dialog").click(position={"x": 2, "y": 2})
        expect(page.locator("#create-meet-dialog")).not_to_be_visible()
        page.screenshot(path="/tmp/swimresults-meets-renovated.png", full_page=True)
        assert page_errors == []


def test_individual_times_filters_entry_gender_and_upload_navigation() -> None:
    with browser_app(configure_current=True, include_summer_scy=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        login(page, base_url)

        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        expect(page.locator("h1")).to_have_count(1)
        assert page.locator("h1").evaluate("element => element.getBoundingClientRect().width") <= 1
        expect(page.get_by_text("Has results", exact=True)).to_have_count(0)
        expect(page.locator('.detail-toolbar select[x-model="resultSeasonKey"]')).to_be_visible()
        assert page.locator('.detail-toolbar select[x-model="resultSeasonKey"] option').evaluate_all(
            "options => options.filter(option => option.value).map(option => option.value)"
        ) == ["30:short", "29:long", "29:short"]
        expect(page.locator('.detail-toolbar select[x-model="courseFilter"]')).to_have_count(0)
        page.locator('.detail-toolbar select[x-model="resultSeasonKey"]').select_option("")
        meet_trigger = page.locator(".results-meet-trigger")
        expect(page.locator(".results-meet-menu")).to_have_count(0)
        meet_trigger.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".results-meet-options label")).to_have_count(2)
        assert page.locator(".results-meet-options label strong").all_text_contents() == [
            "Browser Summer Yards", "Spring Invite",
        ]
        page.evaluate("window.originalMeetMenu = document.querySelector('.results-meet-menu')")
        page.locator(".detail-header h2").click()
        page.locator('.detail-toolbar select[x-model="resultSeasonKey"]').select_option("29:short")
        meet_trigger.click()
        expect(page.locator(".results-meet-menu")).to_be_visible()
        assert page.evaluate("originalMeetMenu === document.querySelector('.results-meet-menu')")
        page.locator(".results-meet-search input").fill("no matching meet")
        expect(page.locator(".results-meet-options label")).to_have_count(0)
        page.locator(".results-meet-search input").fill("spring")
        expect(page.locator(".results-meet-options label")).to_have_count(1)
        expect(page.locator(".results-meet-options label")).to_contain_text("Spring Invite")
        detail_requests = []
        page.on("request", lambda request: detail_requests.append(request.url) if "/api/v1/athletes/1?" in request.url else None)
        page.locator(".results-root").evaluate("""node => {
          const app = Alpine.$data(node);
          const meet = app.availableMeets.find(entry => entry.name === 'Spring Invite');
          app.detail.available_meets.push({...meet, name: 'Spring Invite alternate title'});
        }""")
        expect(page.locator(".results-meet-options label")).to_have_count(2)
        meet_option = page.locator(".results-meet-options input").first
        meet_option.focus()
        page.keyboard.press("Space")
        expect(meet_option).to_be_checked()
        expect(meet_option).to_be_focused()
        expect(page.locator(".results-meet-options input").last).to_be_checked()
        expect(page.locator(".results-meet-options label")).to_have_count(2)
        page.wait_for_timeout(200)
        assert detail_requests == []
        expect(page.locator(".results-desktop-table")).to_be_visible()
        expect(meet_trigger).to_contain_text("Spring Invite")
        expect(page.locator(".summary-card").filter(has_text="Meets").locator("strong")).to_have_text("1")
        page.locator(".detail-header h2").click()
        expect(page.locator(".results-meet-menu")).not_to_be_visible()
        page.get_by_text("Personal Bests", exact=True).locator("..").locator('input[type="checkbox"]').check()
        expect(page.locator(".detail-view tbody tr")).to_have_count(2)

        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        expect(page.locator('.sheet-filters select[x-model="season"]')).to_have_value("30:Y")
        assert page.locator('.sheet-filters select[x-model="gender"] option').all_text_contents() == ["All", "Male", "Female"]
        expect(page.locator('.sheet-filters select[x-model="gender"]')).to_be_visible()
        assert page.locator('.sheet-filters select[x-model="gender"]').bounding_box()["height"] >= 36
        assert page.locator('.sheet-filters select[x-model="season"] option').evaluate_all(
            "options => options.filter(option => option.value).slice(0, 2).map(option => option.value)"
        ) == ["30:Y", "29:L"]
        page.goto(f"{base_url}/team-results/swimmers")
        expect(page.locator(".detail-view")).not_to_be_visible()

        page.goto(f"{base_url}/team-results/group-sheet?planned_meet_id={planned_meet_id}")
        expect(page.locator(".sheet-entry-row").first).to_be_visible()
        expect(page.locator(".sheet-entry-gender").first).to_be_visible()
        expect(page.locator(".sheet-entry-name").first).to_have_text("Browser Swimmer 03")
        assert page.locator(".sheet-entry-gender").first.evaluate("element => getComputedStyle(element).backgroundColor") != "rgba(0, 0, 0, 0)"

        page.goto(f"{base_url}/meets/{planned_meet_id}")
        page.get_by_role("link", name="Add results").first.click()
        expect(page.locator(".import-dropzone-icon")).to_be_visible()
        expect(page.locator(".visually-hidden-file")).to_be_attached()
        back_button = page.locator("a.page-back-button[href]")
        expect(back_button).to_contain_text("Back to meet")
        back_button.click()
        expect(page.get_by_role("heading", name="Browser Future Meet")).to_be_visible()

        assert page_errors == []


def test_individual_times_zero_result_swimmer_and_roster_navigation_are_isolated() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)

        page.goto(f"{base_url}/team-results/swimmers")
        empty_swimmer = page.locator(".swimmer-card").filter(has_text="Browser Swimmer 03")
        expect(empty_swimmer).to_contain_text("0 results")
        empty_swimmer.click()
        expect(page.locator(".detail-header h2")).to_have_text("Browser Swimmer 03")

        page.get_by_role("link", name="Roster", exact=True).click()
        expect(page).to_have_url(re.compile(r"/roster(?:\?|$)"))
        expect(page.locator(".profile-dialog")).not_to_be_visible()
        assert "swimmer_id=" not in page.url


def test_switching_team_result_views_resets_page_filters() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers")

        page.locator('.filters select[name="gender"]').select_option("F")
        page.locator('.results-age-filter label:has(input[value="15-16"]) span').click()
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        gender_select = page.locator('.sheet-filters select[x-model="gender"]')
        expect(gender_select).to_have_value("")
        expect(page.locator(".sheet-age-filter input:checked")).to_have_count(0)
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        gender_select.select_option("M")
        expect(page.locator(".sheet-results-workspace")).to_be_visible()
        expect(page.get_by_text("Loading spreadsheet...", exact=True)).not_to_be_visible()

        page.locator('a[data-team-results-view="swimmers"]:visible').click()
        expect(page.locator('[data-team-results-page="swimmers"]')).to_be_visible()
        expect(page.locator('.filters select[name="gender"]')).to_have_value("")
        expect(page.locator(".results-age-filter input:checked")).to_have_count(0)
        assert "gender=" not in page.url and "age_group=" not in page.url and "swimmer_id=" not in page.url


def test_individual_times_all_seasons_applies_on_first_change() -> None:
    with browser_app(configure_current=True, include_summer_scy=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers?roster_key=29:long&result_season_key=29:short&swimmer_id=1")

        roster_select = page.locator('.filters select[name="roster_key"]')
        season_select = page.locator('.detail-toolbar select[x-model="resultSeasonKey"]')
        expect(roster_select).to_have_value("29:long")
        expect(season_select).to_have_value("29:short")
        season_select.select_option("")
        expect(season_select).to_have_value("")
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(3)
        expect(roster_select).to_have_value("29:long")
        expect(page.locator(".swimmer-card-name").filter(has_text="Alice Example")).to_have_count(1)
        assert "roster_key=29%3Along" in page.url



def test_individual_times_roster_selector_changes_exact_membership() -> None:
    with browser_app(configure_current=True, split_rosters=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers")

        roster_select = page.locator('.filters select[name="roster_key"]')
        expect(roster_select).to_have_value("30:short")
        expect(page.locator(".swimmer-card-name")).to_have_text(["Alice Example"])
        roster_select.select_option("29:long")
        expect(page.locator(".swimmer-card-name")).to_have_text(["Browser Swimmer 03"])
        assert "roster_key=29%3Along" in page.url


def test_roster_page_upload_posts_to_registered_import_route() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        import_requests: list[tuple[str, str]] = []
        page.on(
            "request",
            lambda request: import_requests.append((request.method, request.url))
            if request.url.endswith("/roster/import")
            else None,
        )
        login(page, base_url)
        page.goto(f"{base_url}/roster")
        page.locator(".roster-add-menu summary").click()
        page.locator('[data-dialog-open="import-roster-dialog"]').click()
        dialog = page.locator("#import-roster-dialog")
        expect(dialog).to_be_visible()
        roster_csv = "\n".join(
            [
                "First Name,Last Name,DOB,Gender,USA Swimming ID",
                "Pinpoint,Import,2013-02-03,F,PINPOINT123456",
            ]
        )
        dialog.locator('input[name="roster_file"]').set_input_files(
            {"name": "pinpoint.csv", "mimeType": "text/csv", "buffer": roster_csv.encode("utf-8")}
        )
        dialog.get_by_role("button", name="Import roster", exact=True).click()

        expect(page.get_by_role("status")).to_contain_text("Roster imported: 1 created")
        expect(page.locator(".roster-table-name strong").filter(has_text="Pinpoint Import")).to_have_count(1)

        renamed_csv = "\n".join(
            [
                "First Name,Last Name,DOB,Gender,USA Swimming ID",
                "Precise,Import,2013-02-03,F,PINPOINT123456",
            ]
        )
        page.locator(".roster-add-menu summary").click()
        page.locator('[data-dialog-open="import-roster-dialog"]').click()
        dialog.locator('input[name="roster_file"]').set_input_files(
            {"name": "renamed.csv", "mimeType": "text/csv", "buffer": renamed_csv.encode("utf-8")}
        )
        dialog.get_by_role("button", name="Import roster", exact=True).click()

        expect(page.get_by_role("status")).to_contain_text("Roster imported: 0 created, 1 updated")
        expect(page.locator(".roster-table-name strong").filter(has_text="Precise Import")).to_have_count(1)
        expect(page.locator(".flash-error")).to_have_count(0)
        assert import_requests == [
            ("POST", f"{base_url}/roster/import"),
            ("POST", f"{base_url}/roster/import"),
        ]


@pytest.mark.parametrize("reduced_motion", [False, True])
def test_meet_entry_filters_have_layout_and_no_csp_violations(reduced_motion) -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900}, reduced_motion="reduce" if reduced_motion else "no-preference")
        page.add_init_script(
            """
            window.__entryCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
              window.__entryCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
            """
        )
        login(page, base_url)
        page_errors = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.goto(f"{base_url}/team-results/group-sheet?planned_meet_id={planned_meet_id}")

        expect(page.get_by_role("searchbox")).to_have_count(0)
        season = page.locator('.sheet-filters select[x-model="season"]')
        gender = page.locator('.sheet-filters select[x-model="gender"]')
        expect(season).to_be_visible()
        expect(gender).to_be_visible()
        for control in (season, gender):
            box = control.bounding_box()
            assert box is not None and box["width"] >= 140 and box["height"] >= 36
            assert control.evaluate("element => getComputedStyle(element).borderTopStyle") == "solid"
        expect(gender.locator("option")).to_have_text(["All", "Male", "Female"])
        expect(page.locator(".sheet-edit-banner strong")).to_have_text("Editing entries")
        expect(page.locator(".sheet-edit-banner")).to_contain_text("Space or Enter")
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        entry_wrap = page.locator("[x-ref=sheetWrap]")
        expect(page.get_by_role("button", name="Immersive", exact=True)).to_have_count(0)
        original_height = page.locator(".sheet-filters").bounding_box()["height"]
        gender_box = gender.bounding_box()
        filters_box = page.locator(".sheet-filters").bounding_box()
        assert gender_box["y"] + gender_box["height"] <= filters_box["y"] + filters_box["height"]
        entry_wrap.evaluate("element => element.scrollTop = 24")
        page.wait_for_function("Alpine.$data(document.querySelector('.sheet-root')).immersiveProgress === 0.1")
        first_height = page.locator(".sheet-filters").bounding_box()["height"]
        assert original_height * 0.85 < first_height < original_height * 0.95
        entry_wrap.evaluate("element => element.scrollTop = 120")
        page.wait_for_function("Alpine.$data(document.querySelector('.sheet-root')).immersiveProgress === 0.5")
        assert page.locator(".sheet-filters").bounding_box()["height"] < first_height
        entry_wrap.evaluate("element => element.scrollTop = 240")
        expect(page.locator("body")).to_have_class(re.compile(r"sheet-immersive"))
        expect(page.get_by_role("button", name="Exit Immersive")).to_be_visible()
        page.wait_for_function("document.querySelector('.sheet-filters').getBoundingClientRect().height === 0")
        entry_wrap.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".sheet-entry-cell").first).to_have_text("X")
        expect(page.locator("body")).to_have_class(re.compile(r"sheet-immersive"))
        page.keyboard.press("Enter")
        expect(page.locator(".sheet-entry-cell").first).to_have_text("")
        page.get_by_role("button", name="Exit Immersive").click()
        expect(page.locator("body")).not_to_have_class(re.compile(r"sheet-immersive"))
        expect(season).to_be_visible()
        entry_wrap.evaluate("element => element.scrollTop = 180")
        expect(page.get_by_role("button", name="Exit Immersive")).to_be_visible()
        page.get_by_role("button", name="Exit Immersive").click()
        expect(page.locator("body")).not_to_have_class(re.compile(r"sheet-immersive"))
        assert entry_wrap.evaluate("element => element.scrollTop") == 0
        gender.select_option("F")
        expect(page.locator(".sheet-entry-row")).to_have_count(21)
        page.evaluate("window.__entryLifecycleProbe = true")
        gender.select_option("")
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        entry_wrap.evaluate("element => element.scrollTop = 240")
        expect(page.get_by_role("button", name="Exit Immersive")).to_be_visible()
        page.locator(".topnav-link").get_by_text("Meets", exact=True).click()
        expect(page.locator(".meet-table")).to_be_visible()
        expect(page.locator("body")).not_to_have_class(re.compile(r"sheet-immersive"))
        page.locator(f'[data-meet-row="{planned_meet_id}"] .meet-table-name a').click()
        page.get_by_role("link", name="Mark entries", exact=True).click()
        expect(page.locator(".sheet-entry-row").first).to_be_visible()
        page.locator("[x-ref=sheetWrap]").evaluate("element => element.scrollTop = 240")
        expect(page.get_by_role("button", name="Exit Immersive")).to_be_visible()
        page.get_by_role("button", name="Exit Immersive").click()
        assert page.evaluate("window.__entryLifecycleProbe") is True
        assert page.evaluate("window.__entryCspViolations") == []
        assert page_errors == []


def test_successful_meet_edit_clears_edit_intent_but_validation_keeps_it() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/meets/{planned_meet_id}?edit=1")
        original_document = page.evaluate("window.__meetDocument = crypto.randomUUID()")
        dialog = page.locator("#edit-meet-dialog")
        expect(dialog).to_be_visible()
        dialog.locator('input[name="venue"]').fill("Updated Pinpoint Pool")
        dialog.get_by_role("button", name="Save details").click()

        expect(page.get_by_role("status")).to_contain_text("Meet details saved")
        assert page.evaluate("window.__meetDocument") == original_document
        expect(dialog).not_to_be_visible()
        assert "edit=1" not in page.url
        page.reload()
        expect(page.locator("#edit-meet-dialog")).not_to_be_visible()
        expect(page.get_by_text("Updated Pinpoint Pool", exact=True)).to_be_visible()

        page.goto(f"{base_url}/meets/{planned_meet_id}?edit=1")
        dialog = page.locator("#edit-meet-dialog")
        dialog.locator('input[name="end_date"]').fill("2026-09-01")
        dialog.get_by_role("button", name="Save details").click()
        expect(page.locator("#edit-meet-dialog")).to_be_visible()
        assert "edit=1" in page.url
        expect(dialog.get_by_role("alert")).to_contain_text("cannot be before")


def test_group_times_export_is_available_before_generating_a_sheet() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/group-sheet")

        export_button = page.get_by_role("button", name="Export", exact=True)
        expect(export_button).to_be_enabled()
        expect(page.locator(".sheet-results-workspace .sheet-wrap")).not_to_be_visible()
        export_button.click()
        expect(page.locator(".group-export-dialog")).to_be_visible()
        expect(page.locator('.group-export-dialog input[name="export_group"]:checked')).not_to_have_count(0)
        export_season = page.locator('.group-export-dialog select[x-model="exportSeason"]')
        expect(export_season).to_have_value("30:Y")
        assert export_season.locator("option").evaluate_all(
            "options => options.slice(0, 2).map(option => option.value)"
        ) == ["30:Y", "29:L"]
        export_season.select_option("29:Y")
        with page.expect_download() as download_info:
            page.get_by_role("button", name="Excel workbook", exact=True).click()
        assert download_info.value.suggested_filename.endswith(".xlsx")



def test_selected_group_exports_preserve_downloads_after_dynamic_navigation() -> None:
    from io import BytesIO
    from pathlib import Path
    from zipfile import ZipFile
    from openpyxl import load_workbook

    with browser_app(configure_current=True, include_relay_results=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.exportCsp=[]; addEventListener('securitypolicyviolation', event => exportCsp.push(event.violatedDirective));")
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers")
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        expect(page.get_by_role("button", name="Export", exact=True)).to_be_enabled()
        page.get_by_role("button", name="Export", exact=True).click()
        dialog = page.locator(".group-export-dialog")
        dialog.locator('select[x-model="exportSeason"]').select_option("29:Y")
        for checkbox in dialog.locator('input[name="export_group"]').all():
            checkbox.uncheck()
        dialog.locator('input[name="export_group"][value="F|15-16"]').check()
        with page.expect_download() as downloaded:
            dialog.get_by_role("button", name="Excel workbook", exact=True).click()
        download = downloaded.value
        assert download.suggested_filename == "2025-2026_Short_Course-Y.xlsx"
        book = load_workbook(BytesIO(Path(download.path()).read_bytes()))
        assert book.sheetnames == ["Girls 15", "Girls 16"]
        alice = book["Girls 15"]
        rows = list(alice.values)
        free = next(row for row in rows if row[0] == "Athlete").index("100 FR")
        assert [row[free] for row in rows if row[1] == "Spring Invite" and row[free]] == ["52.10"]
        assert any(row[0] == "Alice Example" for row in rows)
        assert [row[free] for row in book["Girls 16"].values if row[1] == "Browser Relay Meet" and row[free]] == ["59.00", "61.00"]
        with page.expect_download() as downloaded:
            dialog.get_by_role("button", name="CSV tabs (.zip)", exact=True).click()
        with ZipFile(BytesIO(Path(downloaded.value.path()).read_bytes())) as archive:
            assert archive.namelist() == ["Girls 15.csv", "Girls 16.csv"]
            assert "52.10" in archive.read("Girls 15.csv").decode("utf-8-sig")
        assert errors == [] and page.evaluate("exportCsp") == []


def test_coach_edits_previous_best_and_sees_it_only_in_personal_bests() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        page.add_init_script(
            "window.auditCsp=[]; addEventListener('securitypolicyviolation', event => window.auditCsp.push(event.violatedDirective));"
        )
        login(page, base_url)
        page.goto(f"{base_url}/team-results/group-sheet")

        season_key = (
            f"{_BROWSER_CURRENT_SEASON.season_id}:"
            f"{_BROWSER_CURRENT_SEASON.default_course_code}"
        )
        page.locator('.sheet-filters select[x-model="season"]').select_option(season_key)
        page.locator('.sheet-filters select[x-model="gender"]').select_option("F")
        page.locator(
            '.sheet-age-filter label:has(input[value="15-16"]) span'
        ).click()
        results_grid = page.locator('[aria-label="Results spreadsheet grid"] .sheet-table')
        expect(results_grid.locator("tbody")).to_be_visible()

        headers = results_grid.locator("thead th").all_inner_texts()
        event_index = headers.index("100 FR") - 2
        previous_row = results_grid.locator("tr.sheet-athlete-row").filter(
            has_text="Alice Example"
        )
        page.locator(".sheet-edit-menu summary").click()
        page.get_by_role("button", name="Edit PBs").click()
        expect(page.locator(".sheet-edit-banner strong")).to_have_text("Editing previous bests")
        expect(page.get_by_role("searchbox")).to_have_count(0)
        expect(results_grid.locator("tr.sheet-meet-row")).to_have_count(0)
        previous_row.locator("td").nth(event_index).locator("input").fill("49.99")
        expect(page.locator(".cell-inspector")).not_to_be_visible()
        with page.expect_response(
            lambda response: response.url.endswith("/api/v1/personal-bests")
            and response.request.method == "POST"
        ) as saved, page.expect_response(
            lambda response: "/api/v1/reports/group-times?" in response.url
        ) as regenerated:
            page.get_by_role("button", name="Save and exit").click()
        assert saved.value.status == 200
        regenerated_payload = regenerated.value.json()["data"]
        regenerated_alice = next(
            athlete
            for athlete in regenerated_payload["athletes"]
            if athlete["name"] == "Alice Example"
        )
        assert regenerated_alice["previous_best"]["100 FR"]["time_text"] == "49.99"
        page.wait_for_function(
            "Alpine.$data(document.querySelector('[data-team-results-page=group-sheet]')).sheet.athletes.find(row => row.name === 'Alice Example').previous_best['100 FR'].time_text === '49.99'"
        )
        expect(previous_row.locator("td").nth(event_index)).to_have_text("49.99")

        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        page.get_by_text("Personal Bests", exact=True).locator("..").locator(
            'input[type="checkbox"]'
        ).check()
        manual_row = page.locator(".results-desktop-table tbody tr").filter(
            has_text="49.99"
        )
        expect(manual_row).to_be_visible()
        expect(manual_row.get_by_role("button")).to_have_count(0)
        expect(manual_row.locator("td").first).to_have_text("—")
        expect(page.get_by_text("49.99", exact=True).first).to_be_visible()
        page.get_by_text("Personal Bests", exact=True).locator("..").locator(
            'input[type="checkbox"]'
        ).uncheck()
        expect(page.get_by_text("49.99", exact=True)).to_have_count(0)
        assert page_errors == []
        assert page.evaluate("window.auditCsp") == []


def test_roster_table_filters_continuous_scroll_and_bulk_confirmation() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        login(page, base_url)
        page.evaluate(
            """() => localStorage.setItem(
              `swimresults.rosterFilters:${window.SwimContext.clubPrefix}`,
              JSON.stringify({ rosterKey: '29:long' }),
            )"""
        )
        page.goto(f"{base_url}/roster")
        assert "roster_key=" not in page.url
        expect(page.locator('select[name="roster_key"]')).to_have_value("30:short")

        customizer = page.locator(".roster-customizer")
        table_panel = page.locator(".roster-table-panel")
        expect(customizer).to_be_visible()
        expect(table_panel).to_be_visible()
        customizer_box = customizer.bounding_box()
        table_box = table_panel.bounding_box()
        assert customizer_box is not None and table_box is not None
        assert customizer_box["x"] < table_box["x"]
        table_scroll = table_panel.locator(".roster-table-scroll")
        assert table_scroll.evaluate("element => getComputedStyle(element).overflow") == "auto"
        expect(page.locator(".roster-table thead th")).to_have_count(5)
        expect(page.locator(".roster-table tbody tr:visible")).to_have_count(41)
        expect(page.locator(".roster-table-name strong").first).to_have_text("Browser Swimmer 03")
        expect(page.locator(".roster-table-footer")).to_have_count(0)
        assert table_scroll.evaluate("element => element.scrollHeight > element.clientHeight")
        table_scroll.evaluate("element => { element.scrollTop = element.scrollHeight; }")
        assert table_scroll.evaluate("element => element.scrollTop > 0")
        expect(page.locator(".roster-pagination")).to_have_count(0)
        expect(page.locator(".roster-page-size")).to_have_count(0)
        expect(page.get_by_text("Table customizer", exact=True)).to_have_count(0)
        expect(page.get_by_role("heading", name="Roster view")).to_have_count(0)

        page.locator(".icon-menu-button").first.click()
        action_dialog = page.locator(".action-dialog").filter(has_text="Swimmer actions")
        expect(action_dialog.get_by_role("button", name="Remove from roster")).to_be_visible()
        expect(action_dialog.get_by_text("Move to Archive", exact=True)).to_have_count(0)
        action_dialog.get_by_role("button", name="Close").click()

        page.get_by_role("button", name="Male", exact=True).click()
        assert "is-active" in (page.get_by_role("button", name="Male", exact=True).get_attribute("class") or "").split()
        expect(page.locator(".roster-table-name small").first).to_have_text("Male")
        page.reload()
        assert "is-active" in (page.get_by_role("button", name="Male", exact=True).get_attribute("class") or "").split()
        page.get_by_role("button", name="All", exact=True).click()

        name_sort = page.get_by_role("button", name="Name", exact=True)
        name_sort.click()
        expect(page.locator('.roster-table th[aria-sort="descending"]')).to_contain_text("Name")
        name_sort.click()
        expect(page.locator('.roster-table th[aria-sort="ascending"]')).to_contain_text("Name")

        row_checkboxes = page.locator('.roster-table tbody input[type="checkbox"]')
        row_checkboxes.nth(0).check()
        row_checkboxes.nth(1).check()
        remove_button = page.get_by_role("button", name="Remove Selected (2)")
        expect(remove_button).to_be_enabled()
        remove_button.click()
        confirmation = page.locator(".roster-bulk-dialog")
        expect(confirmation).to_be_visible()
        expect(confirmation).to_contain_text("2 selected swimmers will be removed from the current roster")
        expect(confirmation.locator('input[name="swimmer_id"]')).to_have_count(2)
        page.screenshot(path="/tmp/swimresults-roster-table.png", full_page=True)
        confirmation.get_by_role("button", name="Cancel").click()
        expect(confirmation).not_to_be_visible()
        assert page_errors == []


def test_mobile_team_results_switch_hides_previous_view() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        login(page, base_url)

        page.goto(f"{base_url}/team-results/swimmers")
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        expect(page.locator('[data-team-results-page]:not([hidden])')).to_have_count(1)
        expect(page.locator(".sheet-root")).to_be_visible()
        assert page.locator(".results-root[hidden]").evaluate("element => getComputedStyle(element).display") == "none"
        sheet_box = page.locator(".sheet-root").bounding_box()
        assert sheet_box is not None
        assert sheet_box["y"] < 100

        page.locator('a[data-team-results-view="swimmers"]:visible').click()
        expect(page.locator('[data-team-results-page]:not([hidden])')).to_have_count(1)
        expect(page.locator(".results-root")).to_be_visible()
        assert page.locator(".sheet-root[hidden]").evaluate("element => getComputedStyle(element).display") == "none"
        results_box = page.locator(".results-root").bounding_box()
        assert results_box is not None
        assert results_box["y"] < 100


def test_filters_accessibility_and_mobile_results_reset_across_cached_views() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page_errors: list[str] = []
        page.on("pageerror", lambda error: page_errors.append(str(error)))
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers?gender=F&age_group=15-16")

        expect(page.locator("main")).to_have_count(1)
        expect(page.locator("h1")).to_have_count(1)
        first_swimmer = page.locator(".swimmer-card").first
        expect(first_swimmer).to_have_attribute("href", re.compile(r"swimmer_id="))
        first_swimmer.focus()
        page.keyboard.press("Enter")
        expect(page.locator(".detail-view")).to_be_visible()
        expect(page.locator(".results-mobile-cards")).to_be_visible()
        expect(page.locator(".results-desktop-table")).not_to_be_visible()

        page.get_by_role("button", name="Swimmer list").click()
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        expect(page.locator('.sheet-filters select[x-model="gender"]')).to_have_value("")
        expect(page.locator('.sheet-age-filter input:checked')).to_have_count(0)
        page.wait_for_timeout(250)
        if page.locator(".sheet-immersive-exit").is_visible():
            page.locator(".sheet-immersive-exit").click()
        page.locator('a[data-team-results-view="swimmers"]:visible').click()
        expect(page.locator('select[name="gender"]')).to_have_value("")
        expect(page.locator('.results-age-filter input:checked')).to_have_count(0)

        page.get_by_role("button", name="Open navigation").click()
        expect(page.locator("#main-content")).to_have_attribute("inert", "inert")
        expect(page.locator(".app-topnav")).to_have_attribute("inert", "inert")
        page.get_by_role("button", name="Close navigation").click()
        assert page_errors == []


def test_linked_meet_entries_are_read_only_on_direct_and_dynamic_load_with_csp() -> None:
    with browser_app(configure_current=True,include_linked_meet=True) as (base_url,_), browser_pages() as browser:
        page = browser.new_page(viewport={'width':1440,'height':1000})
        errors, entry_reads = [], []
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.on('request',lambda request:entry_reads.append(request.url) if '/entry-sheet' in request.url else None)
        page.add_init_script("window.entryCsp=[]; window.entryDocument=crypto.randomUUID(); addEventListener('securitypolicyviolation',e=>entryCsp.push(e.violatedDirective));")
        login(page,base_url)
        page.goto(f'{base_url}/meets')
        page.locator('#meet-season-filter').select_option('29:short')
        page.locator('.meet-table a').filter(has_text='FMC Time Trial').first.click()
        expect(page.get_by_role('heading',name='FMC Time Trial',exact=True)).to_be_visible()
        document = page.evaluate('entryDocument')
        entries_stat = page.locator('.meet-detail-stat-grid article').filter(has=page.locator('span',has_text=re.compile('^Entries$')))
        expect(entries_stat.locator('strong')).to_have_text('2')
        expect(entries_stat.locator('small')).to_have_text('1 swimmer')
        page.get_by_role('link', name='View entries', exact=True).click()
        for direct in (False, True):
            if direct:
                page.reload()
            expect(page.locator('.sheet-entry-row')).to_have_count(3)
            expect(page.get_by_text('Read-only · From results')).to_be_visible()
            expect(page.get_by_role('button', name='Save and exit', exact=True)).to_have_count(0)
            expect(page.locator('[data-entry-swimmer-id="1"][data-entry-event="100 FR"]')).to_have_text('X')
            expect(page.locator('[data-entry-swimmer-id="1"][data-entry-event="100 BK"]')).to_have_text('X')
            empty = page.locator('[data-entry-swimmer-id="3"][data-entry-event="100 FR"]')
            empty.click()
            page.keyboard.press('Space')
            expect(empty).to_be_empty()
            assert errors == [] and page.evaluate('entryCsp') == []
            if not direct:
                assert page.evaluate('entryDocument') == document
        assert len(entry_reads) == 2
        page.get_by_role('button', name='Done', exact=True).click()
        expect(page.get_by_role('heading', name='FMC Time Trial', exact=True)).to_be_visible()
        assert errors == [] and page.evaluate('entryCsp') == []


def test_entry_changes_warn_before_cancel_and_return_to_meet_context() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/meets/{planned_meet_id}")
        original_document = page.evaluate("window.__entryDocument = crypto.randomUUID()")
        page.get_by_role("link", name="Mark entries").click()
        expect(page.locator(".sheet-entry-return")).to_contain_text("Back to Browser Future Meet")
        entry_cell = page.locator(".sheet-entry-cell").first
        entry_cell.click()

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.locator(".sheet-results-workspace")).to_be_visible()
        expect(entry_cell).to_have_text("X")

        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.get_by_role("heading", name="Browser Future Meet")).to_be_visible()
        assert page.evaluate("window.__entryDocument") == original_document

        page.get_by_role("link", name="Mark entries").click()
        page.locator(".sheet-entry-cell").first.click()
        page.get_by_role("button", name="Save and exit", exact=True).click()
        expect(page.get_by_role("heading", name="Browser Future Meet")).to_be_visible()
        assert page.evaluate("window.__entryDocument") == original_document

        page.get_by_role("button", name=re.compile("More actions")).click()
        action_dialog = page.locator("#meet-action-dialog")
        expect(action_dialog).to_have_attribute("aria-labelledby", re.compile(r"app-dialog-title-"))
        first_focusable = action_dialog.locator("button, a[href]").first
        first_focusable.focus()
        page.keyboard.press("Shift+Tab")
        assert action_dialog.evaluate("dialog => dialog.contains(document.activeElement)")


def test_import_job_transitions_preserve_document_history_and_stop_polling() -> None:
    from swimresults.imports.worker import process_next

    fixture = webapp_fixture.WebAppTests(methodName="runTest")
    fixture.setUp()
    app = webapp_fixture.create_app(fixture.db_path)
    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with browser_pages() as browser:
            page = browser.new_page()
            errors, violations = [], []
            page.on("pageerror", lambda error: errors.append(str(error)))
            page.expose_function("reportJobViolation", lambda value: violations.append(value))
            page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportJobViolation(event.violatedDirective));")
            base_url = f"http://127.0.0.1:{server.server_port}/club/fmc"
            login(page, base_url)
            page.goto(f"{base_url}/upload/?create_meet=1")
            original_document = page.evaluate("window.__jobDocument = crypto.randomUUID()")
            files = []
            for index, time_seconds in enumerate((56.50, 55.50), 1):
                contents = "\n".join([
                    webapp_fixture.build_b1_line(name=f"Job Transition {index}"),
                    *webapp_fixture.build_result_swimmer_lines(
                        team_code="FMC", member_number=f"2000{index}",
                        last_name="Example", first_name="Alice",
                        usaswimming_id="ABCDEF12345678", time_seconds=time_seconds,
                    ),
                ]).encode("latin-1")
                files.append({"name": f"job-transition-{index}.hy3", "mimeType": "text/plain", "buffer": contents})
            page.locator('input[name="files"]').set_input_files(files)
            page.get_by_role("button", name="Continue", exact=True).click()
            expect(page.get_by_role("heading", name="Your result files", exact=True)).to_be_visible()
            assert page.evaluate("window.__jobDocument") == original_document
            history_length = page.evaluate("history.length")
            job_pages = []
            page.on("request", lambda request: job_pages.append(request.url) if request.resource_type == "fetch" and "/upload/jobs" in request.url else None)
            assert process_next(fixture.db_path)
            expect(page.get_by_role("cell", name="Ready to review", exact=True)).to_have_count(1, timeout=15000)
            assert page.evaluate("window.__jobDocument") == original_document
            assert page.evaluate("history.length") == history_length
            expect(page.locator('[x-data="importJobStatus"]')).to_have_count(1)
            refreshed = len(job_pages)
            page.evaluate("Alpine.$data(document.querySelector('[x-data=importJobStatus]')).poll()")
            assert len(job_pages) == refreshed
            assert process_next(fixture.db_path)
            expect(page.get_by_role("heading", name="Review meet results", exact=True)).to_be_visible(timeout=15000)
            assert page.evaluate("window.__jobDocument") == original_document
            assert page.evaluate("history.length") == history_length
            expect(page.locator('.import-preview')).to_have_count(2)
            page.get_by_role("button", name="Do not add this meet", exact=True).click()
            page.get_by_role("button", name="Add only this meet", exact=True).click()
            expect(page.get_by_role("heading", name="Your result files", exact=True)).to_be_visible()
            assert process_next(fixture.db_path)
            expect(page.locator('.import-upload-form')).to_be_visible(timeout=15000)
            assert page.evaluate("window.__jobDocument") == original_document
            detail = page.request.get(f"{base_url}/api/v1/athletes/1?include=history,standards").json()["data"]
            assert any(row["time_seconds"] == 55.50 for row in detail["results"])
            assert not any(row["time_seconds"] == 56.50 for row in detail["results"])
            page.locator('#history summary').click()
            page.locator('a[href*="/upload/review/"]').first.click()
            expect(page.get_by_role("heading", name="Review result upload", exact=True)).to_be_visible()
            page.get_by_role("button", name="Update decisions", exact=True).click()
            expect(page.get_by_role("button", name="Add only this meet", exact=True)).to_be_visible()
            assert page.evaluate("window.__jobDocument") == original_document
            page.get_by_role("button", name="Do not add this meet", exact=True).click()
            expect(page.locator('.import-upload-form')).to_be_visible()
            page.locator('input[name="files"]').set_input_files({"name": "cancel-pending.hy3", "mimeType": "text/plain", "buffer": files[0]["buffer"] + b"\n"})
            page.get_by_role("button", name="Continue", exact=True).click()
            expect(page.get_by_role("heading", name="Your result files", exact=True)).to_be_visible()
            page.evaluate("window.__oldJobStatus = Alpine.$data(document.querySelector('[x-data=importJobStatus]'))")
            page.get_by_role("button", name="Cancel", exact=True).click()
            expect(page.locator('.import-upload-form')).to_be_visible()
            assert page.evaluate("window.__jobDocument") == original_document
            assert page.evaluate("window.__oldJobStatus.destroyed && window.__oldJobStatus.controller.signal.aborted")
            page.evaluate("window.__oldJobStatus.poll()")
            page.goto(f"{base_url}/upload/jobs")
            expect(page.locator('.import-upload-form')).to_be_visible()
            assert errors == [] and violations == []
    finally:
        server.shutdown()
        thread.join(timeout=5)
        fixture.tearDown()


def test_programmatic_navigation_aborts_superseded_pages_without_reloading() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportNavigationViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportNavigationViolation(event.violatedDirective));")
        login(page, base_url)
        page.goto(f"{base_url}/meets")
        original_document = page.evaluate("window.__navigationDocument = crypto.randomUUID()")
        upload_url = f"{base_url}/upload/"
        held_uploads = []
        page.route(upload_url, lambda route: held_uploads.append(route))
        with page.expect_request(upload_url):
            page.evaluate("url => { window.__slowNavigation = SwimNavigation.navigate(url).catch(error => error.name); }", upload_url)
        assert page.evaluate("url => SwimNavigation.navigate(url, {background: true})", f"{base_url}/meets") == {"skipped": True}
        page.evaluate("url => SwimNavigation.navigate(url)", f"{base_url}/roster")
        expect(page.get_by_role("heading", name="Roster", exact=True)).to_be_visible()
        assert page.evaluate("window.__slowNavigation") == "AbortError"
        assert page.evaluate("window.__navigationDocument") == original_document
        assert not page.locator('html').evaluate("node => node.classList.contains('app-navigating')")
        for route in held_uploads:
            route.abort()
        page.unroute(upload_url)
        page.go_back()
        expect(page.get_by_role("heading", name="Meets", exact=True)).to_be_visible()
        assert page.evaluate("window.__navigationDocument") == original_document
        page.go_forward()
        expect(page.get_by_role("heading", name="Roster", exact=True)).to_be_visible()
        assert page.evaluate("window.__navigationDocument") == original_document
        assert errors == [] and violations == []


def test_multi_meet_import_review_navigation_and_leave_confirmation() -> None:
    with browser_app() as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("""
            window.__importCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
                window.__importCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
        """)
        login(page, base_url)
        page.goto(f"{base_url}/upload/?planned_meet_id={planned_meet_id}")
        original_document = page.evaluate("window.__importDocument = crypto.randomUUID()")

        too_many_files = [
            {"name": f"too-many-{index:03d}.hy3", "mimeType": "text/plain", "buffer": b"1"}
            for index in range(101)
        ]
        page.locator('input[name="files"]').set_input_files(too_many_files)
        expect(page.locator('.import-upload-form [role="alert"]')).to_contain_text(
            "101 files were selected. Choose 100 or fewer files."
        )
        expect(page.get_by_role("button", name="Continue")).to_be_disabled()

        files = []
        for index, (name, hy3_date) in enumerate(
            (
                ("Browser Future Meet", _BROWSER_FUTURE_MEET_DATE.strftime("%m%d%Y")),
                ("Browser Past Meet", _BROWSER_PAST_MEET_DATE.strftime("%m%d%Y")),
            ),
            start=1,
        ):
            contents = "\n".join(
                [
                    webapp_fixture.build_b1_line(name=name, start_date=hy3_date, end_date=hy3_date),
                    *webapp_fixture.build_result_swimmer_lines(
                        team_code="FMC",
                        member_number=f"2000{index}",
                        last_name="Example",
                        first_name="Alice",
                        usaswimming_id="ABCDEF12345678",
                        time_seconds=58.0 - index,
                    ),
                ]
            ).encode("latin-1")
            files.append({"name": f"browser-meet-{index}.hy3", "mimeType": "text/plain", "buffer": contents})

        page.locator('input[name="files"]').set_input_files(files)
        page.get_by_role("button", name="Continue").click()
        expect(page.get_by_role("heading", name="Review meet results")).to_be_visible()
        assert page.evaluate("window.__importDocument") == original_document
        expect(page.locator(".import-review-progress")).to_contain_text("Meet 1 of 2")
        expect(page.locator('.import-preview[data-review-index="0"]')).to_be_visible()
        expect(page.locator('.import-preview[data-review-index="1"]')).not_to_be_visible()
        page.get_by_role('button', name='Next meet', exact=True).click()
        expect(page.locator('.import-preview[data-review-index="1"]')).to_be_visible()
        expect(page.locator('.import-preview[data-review-index="1"] h2')).to_be_in_viewport()
        expect(page.get_by_role("button", name="Add only this meet")).to_be_visible()
        assert page.locator(".import-confirm-actions").evaluate(
            "element => [getComputedStyle(element).position, getComputedStyle(element).bottom, getComputedStyle(element).zIndex]"
        ) == ["sticky", "12px", "30"]
        assert page.locator(".import-review-form").evaluate(
            "element => getComputedStyle(element).paddingBottom"
        ) == "104px"

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("link", name="Back to meet").click()
        expect(page.get_by_role("heading", name="Review meet results")).to_be_visible()

        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("link", name="Choose a different file").click()
        expect(page.get_by_role("heading", name=re.compile("results to Browser Future Meet"))).to_be_visible()
        expect(page.locator('.import-queue-bar')).to_contain_text('Files in progress')
        expect(page.locator('.import-queue-bar li')).to_have_count(0)
        review_requests = []
        page.on('request', lambda request: review_requests.append(request.url) if request.url.endswith('/upload/jobs') else None)
        link = page.get_by_role('link', name='Review files in progress')
        assert link.evaluate("el => { el.click(); el.click(); el.click(); return el.getAttribute('aria-busy'); }") == 'true'
        expect(page.get_by_role('button', name='Add only this meet')).to_be_visible()
        assert len(review_requests) == 1
        page.get_by_role('button', name='Add only this meet').click()
        expect(page.locator('.import-review-progress')).to_contain_text('1 meets left to review')
        expect(page.get_by_role('button', name='Previous meet', exact=True)).to_be_disabled()
        page.get_by_role('button', name='Do not add this meet').click()
        expect(page.locator('.import-upload-form')).to_be_visible(timeout=20000)
        assert page.evaluate("window.__importDocument") == original_document
        expect(page.locator('.import-queue-bar')).to_have_count(0)
        detail = page.request.get(f'{base_url}/api/v1/athletes/1?include=history,standards').json()['data']
        assert any(row['time_seconds'] == 57.0 for row in detail['results'])
        assert any(row['time_seconds'] == 57.0 for row in detail['history']['swims'])
        assert not any(row['time_seconds'] == 56.0 for row in detail['results'])
        page.locator('#history summary').click()
        review_link = page.locator('a[href*="/upload/review/"]').first
        review_link.click()
        expect(page.get_by_role('heading', name='Review result upload')).to_be_visible()
        expect(page.locator('.import-review-form fieldset')).to_have_attribute('disabled', '')
        for control in page.locator('.import-review-form fieldset select').all():
            expect(control).to_be_disabled()
        expect(page.locator('.import-complete')).to_have_count(0)
        expect(page.locator('.import-preview')).not_to_have_class(re.compile(r'\bpanel\b'))
        page.get_by_role('button', name='Update decisions').click()
        expect(page.get_by_role('button', name='Add only this meet')).to_be_visible(timeout=20000)
        assert page.evaluate("window.__importDocument") == original_document
        expect(page.locator('.import-review-form fieldset')).to_have_count(0)
        assert page.locator('.page-back-button').get_attribute('data-confirm-leave')
        assert not page.evaluate('window.__importCspViolations')
        assert not errors


def test_sequential_review_preserves_choices_and_recovers_stale_revision() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        login(page, base_url)
        page.goto(f'{base_url}/upload/')
        files = []
        for index in (1, 2):
            content = '\n'.join([
                webapp_fixture.build_b1_line(name=f'Sequential Meet {index}'),
                *webapp_fixture.build_result_swimmer_lines(
                    team_code='FMC', member_number=f'3000{index}', last_name='Newperson',
                    first_name='Review', usaswimming_id='REVIEW12345678', time_seconds=61.0 - index),
            ]).encode('latin-1')
            files.append({'name': f'sequential-{index}.hy3', 'mimeType': 'text/plain', 'buffer': content})
        page.locator('input[name="files"]').set_input_files(files)
        page.get_by_role('button', name='Continue', exact=True).click()
        expect(page.locator('.import-preview')).to_have_count(2)
        first_id = page.locator('.import-preview').first.get_attribute('data-submission-id')
        second_panel = page.locator('.import-preview[data-review-index="1"]')
        second_id = second_panel.get_attribute('data-submission-id')
        stale_revision = second_panel.get_attribute('data-revision')
        expect(page.locator('.import-preview').first.locator('[data-source-key]')).to_have_value('create')
        page.get_by_role('button', name='Add only this meet').click()
        expect(second_panel).to_be_visible()
        submissions_url = f'{base_url}/api/v1/meet-results/submissions'
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            first = page.request.get(f'{submissions_url}/{first_id}').json()['data']
            if first['status'] == 'completed':
                second = page.request.get(f'{submissions_url}/{second_id}/review').json()['data']
                if second['revision'] != stale_revision:
                    break
            page.wait_for_timeout(100)
        else:
            pytest.fail('The first import did not complete and invalidate the second review revision.')
        # Keep the stale-client case even if background job refresh replaces its panel.
        confirm_url = f'{submissions_url}/{second_id}/confirm'
        page.route(
            confirm_url,
            lambda route: route.continue_(headers={**route.request.headers, 'if-match': f'"{stale_revision}"'}),
            times=1,
        )
        with page.expect_response(confirm_url) as confirm:
            page.get_by_role('button', name='Add only this meet').click()
        assert confirm.value.status == 412
        alert = page.locator('[x-ref="reviewError"]')
        expect(alert).to_contain_text('Swimmer information changed')
        expect(alert).to_be_in_viewport()
        expect(second_panel.locator('[data-source-key]')).to_have_value('create')
        page.get_by_role('button', name='Add only this meet').click()
        expect(page.locator('.import-upload-form')).to_be_visible(timeout=20000)
        assert not errors


def test_group_times_multi_age_entry_editing_and_export() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        login(page, base_url)

        page.goto(f"{base_url}/team-results/swimmers")
        page.locator('.results-age-filter label:has(input[value="10"]) span').click()
        page.locator('.results-age-filter label:has(input[value="12"]) span').click()
        expect(page.locator(".results-age-filter input:checked")).to_have_count(2)

        page.goto(f"{base_url}/spreadsheet")
        page.locator(".sheet-edit-menu summary").click()
        expect(page.get_by_role("button", name="Edit entries", exact=True)).to_be_visible()
        page.get_by_role("button", name="Edit entries", exact=True).click()
        expect(page.locator(".sheet-edit-banner")).to_be_visible()
        expect(page.locator(".meet-picker-dialog")).to_have_count(0)
        expect(page.locator(".sheet-results-workspace")).to_be_visible()
        expect(page.locator(".sheet-standards-band")).to_be_visible()
        expect(page.locator(".cell-inspector")).not_to_be_visible()
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        expect(page.locator(".sheet-athlete-row")).to_have_count(41)
        expect(page.locator(".sheet-meet-label").first).to_contain_text("Browser Future Meet")
        expect(page.get_by_role("button", name="Immersive", exact=True)).to_have_count(0)
        page.evaluate("window.scrollTo(0, 0)")
        page.wait_for_function("window.scrollY === 0")
        initial_grid = page.locator("[x-ref=sheetWrap]").bounding_box()
        page.evaluate("window.scrollTo(0, 120)")
        expect(page.get_by_role("button", name="Exit Immersive")).to_be_visible()
        scrolled_grid = page.locator("[x-ref=sheetWrap]").bounding_box()
        assert initial_grid is not None and scrolled_grid is not None
        assert abs(initial_grid["y"] - scrolled_grid["y"] - 120) <= 1
        page.get_by_role("button", name="Exit Immersive").click()
        expect(page.locator("body")).not_to_have_class(re.compile(r"sheet-immersive"))
        page.get_by_role("button", name="Show group filters").click()
        page.locator('.sheet-filters select[x-model="gender"]').select_option("M")
        for value in page.locator('.sheet-age-filter input:checked').evaluate_all("els => els.map(el => el.value)"):
            if value != "12":
                page.locator(f'.sheet-age-filter label:has(input[value="{value}"]) span').click()
        expect(page.locator(".sheet-entry-row")).to_have_count(2)
        expect(page.locator('[x-ref=sheetHead] th')).to_have_count(20)
        expect(page.locator(".sheet-entry-cell")).to_have_count(36)

        entry_cell = page.locator(".sheet-entry-cell").first
        entry_cell.click()
        expect(entry_cell).to_have_text("X")
        page.locator("[x-ref=sheetWrap]").focus()
        page.keyboard.press("Space")
        expect(entry_cell).to_have_text("")
        page.keyboard.press("Enter")
        expect(entry_cell).to_have_text("X")

        selected_id = entry_cell.get_attribute("data-entry-swimmer-id")
        selected_event = entry_cell.get_attribute("data-entry-event")
        page.get_by_role("button", name="Save and exit").click()
        expect(page.locator(".sheet-edit-menu summary")).to_be_visible()
        saved = page.request.get(f"{base_url}/api/v1/meets/{planned_meet_id}/entry-sheet").json()["data"]
        assert saved["entries"] == [{"swimmer_id": int(selected_id), "event_key": selected_event}]

        requests = []
        page.on("request", lambda request: requests.append(request.url) if "/api/v1/reports/group-times?" in request.url else None)
        page.goto(f"{base_url}/spreadsheet?planned_meet_id={planned_meet_id}")
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        expect(page.locator(".is-focused-meet .is-entered")).to_have_count(1)
        assert len(requests) == 1 and "edit_entries=1" in requests[0]
        page.locator(".export-menu summary").click()
        export_box = page.locator(".export-menu .split-menu-panel").bounding_box()
        assert export_box is not None
        assert export_box["x"] >= 0
        assert export_box["x"] + export_box["width"] <= 390
        page.locator(".sheet-panel").click(position={"x": 2, "y": 2})
        expect(page.locator(".export-menu")).not_to_have_attribute("open", "")
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


def test_group_times_inspector_layout_colors_and_mobile_dismissal() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/spreadsheet")
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        expect(page.locator(".sheet-meet-row")).to_have_count(1)
        page.get_by_role("button", name="Export", exact=True).click()
        expect(page.locator(".group-export-dialog")).to_be_visible()
        expect(page.locator('.group-export-dialog input[name="export_group"]')).to_have_count(18)
        expect(page.locator('.group-export-dialog input[value="F|15-16"]')).to_be_checked()
        page.locator('.group-export-dialog input[value="M|15-16"]').check()
        expect(page.locator('.group-export-dialog input[value="M|15-16"]')).to_be_checked()
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert page.locator(".sheet-fixed-handle").count() == 0

        result_cell = page.locator(".sheet-meet-row td[data-col-index]").filter(has_text="52.10").first
        expect(result_cell).to_have_text("52.10")
        expect(page.locator(".sheet-round-marker")).to_have_count(0)
        expected_colors = {
            "b": "rgb(244, 204, 204)",
            "bb": "rgb(255, 242, 204)",
            "a": "rgb(217, 234, 211)",
            "aa": "rgb(207, 226, 243)",
            "aaa": "rgb(217, 210, 233)",
            "aaaa": "rgb(204, 204, 204)",
        }
        for tier, color in expected_colors.items():
            cell = page.locator(f".sheet-standards-table td.standard-{tier}").first
            assert cell.evaluate("element => getComputedStyle(element).backgroundColor") == color
            expect(cell).to_have_css("color", "rgb(22, 20, 15)")
        content_before = page.locator(".sheet-content-column").bounding_box()
        result_cell.click()
        expect(page.locator(".cell-inspector")).to_be_visible()
        content_after = page.locator(".sheet-content-column").bounding_box()
        inspector_box = page.locator(".cell-inspector").bounding_box()
        assert content_before is not None and content_after is not None and inspector_box is not None
        assert content_after["width"] < content_before["width"]
        assert content_after["x"] + content_after["width"] <= inspector_box["x"] + 1

        page.set_viewport_size({"width": 1024, "height": 800})
        expect(page.locator(".cell-inspector")).to_be_visible()
        grid_columns = page.locator(".sheet-layout").evaluate("element => getComputedStyle(element).gridTemplateColumns")
        assert len(grid_columns.split()) >= 2

        page.set_viewport_size({"width": 768, "height": 800})
        mobile_box = page.locator(".cell-inspector").bounding_box()
        assert mobile_box is not None
        assert abs((mobile_box["y"] + mobile_box["height"]) - 800) <= 2
        stayed_open = page.evaluate(
            """
            () => {
              const root = document.querySelector('.sheet-root');
              const inspector = document.querySelector('.cell-inspector');
              const data = Alpine.$data(root);
              inspector.scrollTop = 30;
              data.startInspectorTouch({touches: [{clientY: 100}], target: inspector.querySelector('.cell-inspector-body'), currentTarget: inspector});
              data.endInspectorTouch({changedTouches: [{clientY: 180}]});
              return data.inspectorOpen;
            }
            """
        )
        assert stayed_open
        dismissed = page.evaluate(
            """
            () => {
              const root = document.querySelector('.sheet-root');
              const inspector = document.querySelector('.cell-inspector');
              const handle = inspector.querySelector('.cell-inspector-handle');
              const data = Alpine.$data(root);
              inspector.scrollTop = 0;
              data.startInspectorTouch({touches: [{clientY: 100}], target: handle, currentTarget: inspector});
              data.endInspectorTouch({changedTouches: [{clientY: 180}]});
              return data.inspectorOpen;
            }
            """
        )
        assert not dismissed

        page.set_viewport_size({"width": 390, "height": 844})
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")


def test_group_times_all_gender_filter_retains_individual_classification() -> None:
    with browser_app(include_relay_results=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, base_url)
        page.goto(f"{base_url}/spreadsheet?season=29:Y&age_group=15-16")
        gender = page.locator('.sheet-filters select[x-model="gender"]')
        expect(gender).to_have_value("")
        expect(gender.locator("option")).to_have_text(["All", "Male", "Female"])
        expect(page.locator(".sheet-athlete-name").filter(has_text="Alice Example")).to_be_visible()
        expect(page.locator(".sheet-athlete-name").filter(has_text="Browser Swimmer 08")).to_be_visible()
        page.locator(".sheet-standards-toggle").click()
        expect(page.locator(".sheet-standards-table th").filter(has_text="B · Male").first).to_be_visible()
        expect(page.locator(".sheet-standards-table th").filter(has_text="B · Female").first).to_be_visible()
        page.locator(".sheet-standards-toggle").click()
        all_counts = page.locator(".sheet-athlete-name").count()
        gender.select_option("M")
        expect(page.locator(".sheet-athlete-name").filter(has_text="Alice Example")).to_have_count(0)
        expect(page.locator(".sheet-athlete-name").filter(has_text="Browser Swimmer 08")).to_be_visible()
        gender.select_option("F")
        expect(page.locator(".sheet-athlete-name").filter(has_text="Browser Swimmer 08")).to_have_count(0)
        expect(page.locator(".sheet-athlete-name").filter(has_text="Alice Example")).to_be_visible()
        gender.select_option("")
        expect(page.locator(".sheet-athlete-name")).to_have_count(all_counts)
        page.get_by_role("button", name="Export", exact=True).click()
        expect(page.locator('.group-export-dialog input[value="M|15-16"]')).to_be_checked()
        expect(page.locator('.group-export-dialog input[value="F|15-16"]')).to_be_checked()
        assert errors == []


def test_group_times_clearing_required_filter_aborts_stale_results() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1024, "height": 800})
        login(page, base_url)
        page.goto(f"{base_url}/spreadsheet")

        delayed = {"pending": True}

        def delay_first_results(route):
            if delayed["pending"]:
                delayed["pending"] = False
                time.sleep(0.35)
            route.continue_()

        page.route("**/api/v1/reports/group-times?*", delay_first_results)
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        page.locator('.sheet-filters select').nth(0).select_option("")
        page.wait_for_timeout(600)
        expect(page.locator(".sheet-meet-row")).to_have_count(0)
        expect(page.get_by_role("heading", name="Choose a group")).to_be_visible()


def test_group_times_large_grid_virtualizes_and_keeps_keyboard_rows_reachable() -> None:
    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/spreadsheet")
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        expect(page.locator(".sheet-meet-row")).to_have_count(1)

        result = page.evaluate("""() => {
          const app = Alpine.$data(document.querySelector('.sheet-root'));
          const clone = value => JSON.parse(JSON.stringify(value));
          const base = clone(app.sheet.athletes[0]);
          const sourceMeet = clone(base.meets[0]);
          app.sheet = {...app.sheet, athletes: Array.from({length: 25}, (_, athleteIndex) => ({
            ...clone(base),
            swimmer_id: athleteIndex + 1,
            name: `Virtual Swimmer ${athleteIndex + 1}`,
            meets: Array.from({length: 20}, (_, meetIndex) => ({
              ...clone(sourceMeet),
              meet_id: meetIndex + 1,
              meet_name: `Meet ${meetIndex + 1}`,
            })),
          }))};
          app.renderTable();
          return {
            virtualized: app.virtualResultsEnabled,
            totalRows: app.resultRows.length,
            renderedRows: app.$refs.sheetBody.querySelectorAll('tr[data-result-row]').length,
          };
        }""")
        assert result["virtualized"] is True
        assert result["renderedRows"] < result["totalRows"]

        page.evaluate("""() => {
          const app = Alpine.$data(document.querySelector('.sheet-root'));
          app.$refs.sheetWrap.scrollTop = app.$refs.sheetWrap.scrollHeight;
          app.$refs.sheetWrap.dispatchEvent(new Event('scroll'));
        }""")
        expect(page.locator(f'tr[data-result-row="{result["totalRows"] - 1}"]')).to_be_attached()

        selected = page.evaluate("""() => {
          const app = Alpine.$data(document.querySelector('.sheet-root'));
          app.selectedCell = {row: 499, col: 0};
          app.ensureResultRowVisible(500);
          app.selectCell(500, 0, {scroll: false});
          return app.spreadsheetCell(500, 0)?.classList.contains('sheet-selected-cell') || false;
        }""")
        assert selected


def test_analysis_uses_populated_swimmer_query_and_brackets_standard_times() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers")
        page.locator(".swimmer-card").filter(has_text="Alice Example").click()
        with page.expect_response(lambda response: "/api/v1/athletes/" in response.url and "include=" in response.url) as query_response:
            page.get_by_role("button", name="Analyze", exact=True).click()
        response = query_response.value
        assert response.status == 200
        data = response.json()["data"]
        assert data["results"] and data["history"]["swims"]
        assert "roster_key=" in response.url
        pane = page.get_by_role("dialog", name="Swimmer analysis")
        expect(pane).to_be_visible()
        expect(pane.locator("svg.analysis-chart")).to_be_visible()
        expect(pane.locator(".point").first).to_be_visible()
        expect(pane.get_by_label("Goal time")).to_have_count(0)
        component = page.locator('[x-data="analysisPanel"]')
        assert component.evaluate("node => Alpine.$data(node).payload.swims[0].is_pb") is True
        history = data["history"]
        cuts = history["illinois_cuts"] or {}
        references = [*history["national_standards"], *cuts.get("senior", [])]
        references.extend(cuts[key] for key in ("regional", "age_group") if cuts.get(key))
        chart = component.evaluate("node => Alpine.$data(node).chartData")
        drawn = [*chart["standardLines"], *chart["illinoisLines"]]
        for swim, point in zip(history["swims"], chart["points"]):
            time_seconds = swim["time_seconds"]
            faster = [cut["seconds"] for cut in references if cut["seconds"] < time_seconds]
            slower = [cut["seconds"] for cut in references if cut["seconds"] > time_seconds]
            if faster:
                assert any(line["seconds"] == max(faster) and line["y"] < point["cy"] for line in drawn)
            if slower:
                assert any(line["seconds"] == min(slower) and line["y"] >= point["cy"] for line in drawn)
        expect(pane.locator(".analysis-stat-row")).to_contain_text("away from")
        point = pane.locator(".point").first
        point.hover()
        expect(pane.locator(".analysis-hover-tip")).to_contain_text("away from")
        assert not errors
        assert not page.evaluate("window.cspErrors")
        pane.get_by_role("button", name="Close", exact=True).click()
        expect(pane).not_to_be_visible()


def test_results_reuse_nodes_and_selection_only_updates_active_cards() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(2)
        expect(page.locator(".swimmer-card")).to_have_count(41)
        page.evaluate("""() => {
          window.rosterNodes = [...document.querySelectorAll('.swimmer-card')];
          window.resultRow = [...document.querySelectorAll('.results-desktop-table tbody tr')]
            .find(row => row.textContent.includes('100 Y Free'));
          window.resultTime = resultRow.querySelector('.time-cell');
          window.rosterChanges = [];
          window.rosterObserver = new MutationObserver(records => rosterChanges.push(...records
            .map(record => ({type: record.type, attribute: record.attributeName}))));
          rosterObserver.observe(document.querySelector('[x-ref="swimmerList"]'),
            {attributes: true, childList: true, subtree: true});
        }""")
        page.get_by_placeholder("Event name").fill("Free")
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(1)
        assert page.evaluate("resultRow === document.querySelector('.results-desktop-table tbody tr') && resultTime === resultRow.querySelector('.time-cell')")
        card = page.locator('.swimmer-card[data-swimmer-id="3"]')
        card.focus()
        page.keyboard.press("Enter")
        expect(card).to_have_class(re.compile(r"\bactive\b"))
        expect(page.locator('.swimmer-card[data-swimmer-id="1"]')).not_to_have_class(re.compile(r"\bactive\b"))
        expect(card).to_be_focused()
        assert page.evaluate("rosterNodes.every((node, index) => node === document.querySelectorAll('.swimmer-card')[index])")
        changes = page.evaluate("rosterObserver.disconnect(); rosterChanges")
        assert changes and all(change == {"type": "attributes", "attribute": "class"} for change in changes)


def test_roster_batches_cancel_on_search_and_keep_every_authorized_swimmer() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        login(page, base_url)
        page.on("request", lambda request: requests.append(request.url) if "/api/v1/athletes" in request.url else None)
        page.add_init_script("""window.cspErrors=[];
          document.addEventListener('securitypolicyviolation', e => cspErrors.push(e.violatedDirective));
          window.savedFrames = new Map(); window.frameId = 100000;
          window.holdFrames = true;
          const realRequest = window.requestAnimationFrame.bind(window);
          const realCancel = window.cancelAnimationFrame.bind(window);
          window.requestAnimationFrame = callback => {
            if (!holdFrames) return realRequest(callback);
            const id = ++frameId; savedFrames.set(id, callback); return id;
          };
          window.cancelAnimationFrame = id => { savedFrames.delete(id); realCancel(id); };
          window.releaseFrames = () => {
            holdFrames = false;
            const frames = [...savedFrames.values()]; savedFrames.clear();
            frames.forEach(callback => realRequest(callback));
          };
        """)
        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        expect(page.locator(".result-mobile-card")).to_have_count(2)
        root = page.locator(".results-root")
        assert root.evaluate("node => Alpine.$data(node).swimmers.length") == 41
        rendered = page.locator(".swimmer-card").count()
        assert 0 < rendered < 41
        page.set_viewport_size({"width": 1280, "height": 900})
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(2)
        page.locator('input[name="search"]').fill("%")
        expect(page.locator(".swimmer-card")).to_have_count(0)
        page.evaluate("releaseFrames()")
        expect(page.get_by_role("heading", name="No swimmers found")).to_be_visible()
        page.locator('input[name="search"]').fill("Browser")
        expect(page.locator(".swimmer-card")).to_have_count(40)
        ids = page.locator(".swimmer-card").evaluate_all("nodes => nodes.map(node => Number(node.dataset.swimmerId))")
        assert set(ids) == set(range(3, 43))
        assert len(requests) == 2
        last_card = page.locator('.swimmer-card[data-swimmer-id="42"]')
        last_card.focus()
        expect(last_card.locator('.swimmer-card-name')).to_be_visible()
        assert page.locator('.swimmer-list').evaluate('node => node.scrollTop') > 0
        page.keyboard.press("Enter")
        expect(page.locator(".result-mobile-card")).to_have_count(0)
        expect(page.get_by_text("No results match the current filters.", exact=True).last).to_be_visible()
        assert root.evaluate("node => Alpine.$data(node).selectedId") == 42
        assert len(requests) == 3
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/meets'))")
        expect(root).to_have_count(0)
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_linked_meet_rename_updates_results_analysis_and_downloads_with_csp() -> None:
    import io
    from openpyxl import load_workbook

    with browser_app(configure_current=True, include_linked_meet=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; window.renameDocument=crypto.randomUUID(); document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers?roster_key=29:short&swimmer_id=1')
        expect(page.locator('.results-desktop-table tbody')).to_contain_text('FMC Time Trial')
        document = page.evaluate('window.renameDocument')
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/meets'))")
        page.locator('#meet-season-filter').select_option('29:short')
        page.locator('.meet-table a').filter(has_text='FMC Time Trial').first.click()
        page.get_by_role('button', name='Edit meet', exact=True).click()
        page.locator('.meet-detail-form input[name="name"]').fill('Red White Blue')
        page.get_by_role('button', name='Save details', exact=True).click()
        expect(page.get_by_role('heading', name='Red White Blue', exact=True)).to_be_visible()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/team-results/swimmers?roster_key=29:short&swimmer_id=1'))")
        expect(page.locator('.results-desktop-table tbody')).to_contain_text('Red White Blue')
        expect(page.locator('.results-desktop-table tbody')).not_to_contain_text('Spring Invite')
        page.get_by_role('button', name='Analyze', exact=True).click()
        expect(page.locator('svg.analysis-chart')).to_be_visible()
        component = page.locator('[x-data="analysisPanel"]')
        assert {row['meet_name'] for row in component.evaluate('node => Alpine.$data(node).payload.swims')} == {'Red White Blue'}
        page.get_by_role('dialog', name='Swimmer analysis').get_by_role('button', name='Close', exact=True).click()
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        page.locator('.sheet-filters select').nth(0).select_option('29:Y')
        page.locator('.sheet-filters select').nth(1).select_option('F')
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        expect(page.locator('.sheet-meet-row')).to_contain_text(['Red White Blue', 'Red White Blue', 'Red White Blue'])
        page.get_by_role('button', name='Export', exact=True).click()
        export = page.locator('dialog.group-export-dialog')
        expect(export).to_be_visible()
        expect(export.locator('input[value="F|15-16"]')).to_be_checked()
        with page.expect_download() as download:
            export.get_by_role('button', name='Excel workbook', exact=True).click()
        with open(download.value.path(), 'rb') as file:
            workbook = load_workbook(io.BytesIO(file.read()), data_only=True)
        assert sum(row[1] == 'Red White Blue' for sheet in workbook for row in sheet.iter_rows(values_only=True) if len(row)>1) == 3
        assert page.evaluate('window.renameDocument') == document
        page.goto(f'{base_url}/team-results/swimmers?roster_key=29:short&swimmer_id=1')
        expect(page.locator('.results-desktop-table tbody')).to_contain_text('Red White Blue')
        assert errors == [] and page.evaluate('window.cspErrors') == []


@pytest.mark.parametrize("navigation,width", [("direct", 1440), ("dynamic", 390)])
def test_historical_ratings_stay_fixed_while_analysis_draws_only_current_cuts(navigation, width):
    from tests._test_data import MeetReference, SwimResult, replace_swimmer_results
    from swimresults.imports.repository import upsert_identity_profile
    from swimresults.platform.database import connect_results_db
    from tests.test_historical_standards import stored_facts

    fixture_holder = []

    def setup(fixture):
        fixture_holder.append(fixture)
        connection = connect_results_db(fixture.db_path, club_slug="fmc")
        upsert_identity_profile(connection, 1, first_name="Alice", last_name="Example", preferred_name="",
                                birth_date="2011-01-01", updated_at="2026-11-03")
        replace_swimmer_results(connection, swimmer_id=1, swimmer_age=9,
            meets=[MeetReference(1, 71, "Historic AAA meet", "2024-03-18", "", "browser-history")],
            results=[SwimResult(1, 71, "Historic AAA meet", "2024-03-18", 27, 9, "10 & under",
                "1|100|Y|1", "100 Y Free", "Y", 100, "1", 1, "Finals", "1:01.10", 61.1,
                "1", None, None, "", "browser-history")], synced_at="2026-11-03")
        connection.commit()
        connection.close()

    with browser_app(configure_current=True, fixture_hook=setup) as (base_url, _), browser_pages() as browser:
        fixture = fixture_holder[0]
        before = stored_facts(fixture.db_path)
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.historyCspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.historyCspErrors.push(e.violatedDirective));")
        login(page, base_url)
        target = f"{base_url}/team-results/swimmers?swimmer_id=1"
        if navigation == "dynamic":
            page.evaluate("url => SwimNavigation.navigate(url)", target)
        else:
            page.goto(target)
        historical_badge = page.locator(".standard-badge-stack").get_by_text("BB", exact=True)
        expect(historical_badge).to_be_visible()
        expect(historical_badge).to_have_attribute("title", re.compile(r"Season group 13"))
        page.get_by_role("button", name="Analyze", exact=True).click()
        expect(page.locator("svg.analysis-chart")).to_be_visible()
        component = page.locator('[x-data="analysisPanel"]')
        state = component.evaluate("""node => {
            const app = Alpine.$data(node);
            const swim = app.payload.swims[0];
            return {rating: swim.standard_label, age: swim.swimmer_age,
              context: app.payload.swimmer.age_group,
              lines: app.chartData.standardLines.map(line => [line.label, line.seconds]),
              current: app.payload.national_standards.map(cut => [cut.label, cut.seconds]),
              tooltip: app.pointTooltip(swim)};
        }""")
        assert state["rating"] == "BB" and state["age"] == 9
        assert state["context"] != "10 & under"
        assert state["lines"] and all(line in state["current"] for line in state["lines"])
        assert "BB achieved (season group 13)" in state["tooltip"]
        component.evaluate("""node => {
            const app = Alpine.$data(node);
            app.hoverPoint = {swim: app.chartData.points[0], screenX: 150, screenY: 300};
        }""")
        expect(page.locator(".analysis-hover-achievement")).to_have_text("BB achieved")
        assert errors == [] and page.evaluate("window.historyCspErrors") == []
        assert stored_facts(fixture.db_path) == before


def test_analysis_standard_boundaries_and_missing_reference_paths() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        page.get_by_role("button", name="Analyze", exact=True).click()
        component = page.locator('[x-data="analysisPanel"]')
        expect(page.locator("svg.analysis-chart")).to_be_visible()
        for seconds, expected, drawn in (
            (52, "2.00s away from A standard (50.00).", {50, 55}),
            (50, "5.00s away from AAA standard (45.00).", {45, 50, 55}),
            (40, "All applied standards achieved.", {45}),
            (60, "5.00s away from B standard (55.00).", {55}),
        ):
            result = component.evaluate("""(node, seconds) => {
              const app = Alpine.$data(node);
              app.payload = {...app.payload,
                swims: [{...app.payload.swims[0], time_seconds: seconds, time_text: seconds.toFixed(2)}],
                national_standards: [
                  {label: 'AAA', seconds: 45, time: '45.00', appearance: {color:'#d9d2e9'}},
                  {label: 'A', seconds: 50, time: '50.00', appearance: {color:'#d9ead3'}},
                  {label: 'B', seconds: 55, time: '55.00', appearance: {color:'#f4cccc'}}],
                illinois_cuts: null};
              return {gap: app.standardGapText(seconds),
                drawn: app.chartData.standardLines.map(line => line.seconds)};
            }""", seconds)
            assert result["gap"] == expected
            assert set(result["drawn"]) == drawn
            expect(page.locator(".analysis-stat-row")).to_contain_text(expected)
            expect(page.locator(".analysis-standard-line")).to_have_count(len(drawn))
            colors = page.locator('.analysis-standard-line').evaluate_all('''nodes => nodes.map(node => {
              const label = node.nextElementSibling;
              const app = Alpine.$data(node.closest('[x-data="analysisPanel"]'));
              const cut = app.payload.national_standards.find(cut => cut.label === label.textContent);
              const badge = document.createElement('span');
              badge.style.cssText = SwimLib.achievementStyle(cut.appearance, 'badge');
              return [getComputedStyle(node).stroke, badge.style.color, getComputedStyle(label).fill, getComputedStyle(node).opacity];
            })''')
            assert all(stroke == accent == label and opacity == '1' for stroke, accent, label, opacity in colors)
        component.evaluate("""node => {
          const app = Alpine.$data(node);
          app.payload = {...app.payload, national_standards: [], illinois_cuts: null};
        }""")
        expect(page.locator(".analysis-standard-line")).to_have_count(0)
        assert component.evaluate("node => Alpine.$data(node).standardGapText(60)") == ""
        component.evaluate("node => { const app = Alpine.$data(node); app.payload = {...app.payload, swims: []}; }")
        expect(page.get_by_text("No swims for this event yet.")).to_be_visible()
        expect(page.locator("svg.analysis-chart")).to_have_count(0)
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_25_file_review_returns_after_meet_deletion() -> None:
    from uuid import uuid4

    with browser_app() as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        files = [{'name': f'restore-{i}.hy3', 'mimeType': 'text/plain', 'buffer': '\n'.join([
            webapp_fixture.build_b1_line(name=f'Browser Restore {i}'),
            *webapp_fixture.build_result_swimmer_lines(team_code='FMC', member_number='44444',
                last_name='Restore', first_name='Browser', usaswimming_id='RESTORE1234567', time_seconds=60+i)
        ]).encode('latin-1')} for i in range(25)]
        page.goto(f'{base_url}/upload/?create_meet=1')
        page.locator('input[name="files"]').set_input_files(files)
        page.get_by_role('button', name='Continue', exact=True).click()
        expect(page.locator('[data-submission-id]')).to_have_count(25, timeout=60000)
        ids = [int(panel.get_attribute('data-submission-id')) for panel in page.locator('[data-submission-id]').all()]
        api = f'{base_url}/api/v1/meet-results/submissions'
        token = page.locator('meta[name="swimresults-csrf-token"]').get_attribute('content')
        commands = []
        for job_id in ids:
            review = page.request.get(f'{api}/{job_id}/review').json()['data']
            commands.append({'id': job_id, 'revision': review['revision'], 'decision': {
                'create_meet': True, 'decisions': {row['source_key']: row['default_decision'] for row in review['review']['review_rows']}}})
        response = page.request.post(f'{api}/confirm', data={'submissions': commands},
            headers={'X-CSRF-Token': token, 'Idempotency-Key': uuid4().hex})
        assert response.status == 202
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            jobs = page.request.get(api+'?limit=100').json()['data']['submissions']
            if len(jobs) == 25 and all(job['status'] == 'completed' for job in jobs):
                break
            time.sleep(0.5)
        assert len(jobs) == 25 and all(job['status'] == 'completed' for job in jobs)
        meets = page.request.get(f'{base_url}/api/v1/meets?limit=100').json()['data']['meets']
        restored = [meet for meet in meets if meet['name'].startswith('Browser Restore ')]
        assert len(restored) == 25
        for meet in restored:
            assert page.request.post(f'{base_url}/meets/{meet["id"]}/delete', headers={'X-CSRF-Token': token}).ok
        page.goto(f'{base_url}/upload/?create_meet=1')
        page.locator('input[name="files"]').set_input_files(files)
        page.get_by_role('button', name='Continue', exact=True).click()
        expect(page.locator('[data-submission-id]')).to_have_count(25, timeout=60000)
        expect(page.locator('.import-review-progress')).to_contain_text('25 meets left to review')
        for index in range(1, 25):
            page.get_by_role('button', name='Next meet', exact=True).click()
            expect(page.locator(f'[data-review-index="{index}"]')).to_be_visible()
        expect(page.get_by_role('button', name='Next meet', exact=True)).to_be_disabled()
        assert not page.evaluate('window.cspErrors')
        assert not errors


@pytest.mark.parametrize("width", [1280, 390])
def test_individual_local_search_preserves_selection_and_row_insights(width) -> None:
    with browser_app(configure_current=True, include_summer_scy=True, include_insight_results=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": width, "height": 900})
        errors, requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("document.addEventListener('securitypolicyviolation', e => { window.cspErrors = [...(window.cspErrors || []), e.violatedDirective]; });")
        login(page, base_url)
        page.on('request', lambda request: requests.append(request.url) if '/api/v1/athletes' in request.url else None)
        page.goto(f'{base_url}/team-results/swimmers?swimmer_id=1')
        root = page.locator('.results-root')
        page.wait_for_function("Alpine.$data(document.querySelector('.results-root')).detail?.results.length === 4")
        assert len(requests) == 2
        baseline = root.evaluate("node => Alpine.$data(node).results.map(r => ({event: r.event_name, insight: {...r.insight}}))")
        assert any(row['insight']['improvementSeconds'] == 2 for row in baseline)
        assert any(row['insight']['sparklinePoints'] for row in baseline)
        if width == 390:
            page.get_by_role('button', name='Swimmer list').click()
        name_input = page.locator('input[name="search"]')
        name_input.fill('  BROWSER  ')
        assert root.evaluate("node => Alpine.$data(node).displaySwimmers.every(s => s.name.includes('Browser'))")
        assert root.evaluate("node => Alpine.$data(node).selectedId") == 1
        name_input.fill('%')
        assert root.evaluate("node => Alpine.$data(node).displaySwimmers.length") == 0
        name_input.fill('')
        if width == 390:
            page.locator('.swimmer-card').filter(has_text='Alice Example').click()
        event_input = page.get_by_placeholder('Event name')
        event_input.fill('  BACK  ')
        visible = '.results-mobile-cards' if width == 390 else '.results-desktop-table'
        expect(page.locator(visible)).to_contain_text('100 Y Back')
        assert root.evaluate("node => Alpine.$data(node).displayResults.map(r => ({event: r.event_name, insight: {...r.insight}}))") == [r for r in baseline if 'Back' in r['event']]
        event_input.fill('no such event')
        expect(page.locator(visible)).to_contain_text('No results match')
        event_input.fill('')
        page.wait_for_timeout(300)
        assert len(requests) == 2
        assert root.evaluate("node => Alpine.$data(node).results.map(r => ({event: r.event_name, insight: {...r.insight}}))") == baseline
        root.evaluate("node => Alpine.$data(node).applyNavigationUrl(location.href)")
        assert len(requests) == 2
        if width == 390:
            page.get_by_role('button', name='Swimmer list').click()
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        expect(page.locator('.sheet-root')).to_be_visible()
        page.locator('a[data-team-results-view="swimmers"]:visible').click()
        expect(root).to_be_visible()
        page.wait_for_timeout(300)
        assert len(requests) == 2
        assert errors == []
        assert page.evaluate('window.cspErrors || []') == []


def test_individual_replacement_requests_and_closed_detail_ignore_late_responses() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("""const realFetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await realFetch(...args);
            if (window.holdResponse && String(args[0]).includes(window.holdResponse)) {
              window.holdResponse = null;
              await new Promise(resolve => { window.releaseResponse = resolve; });
            }
            return response;
          };
          document.addEventListener('securitypolicyviolation', e => { window.cspErrors = [...(window.cspErrors || []), e.violatedDirective]; });
        """)
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers')
        root = page.locator('.results-root')
        page.wait_for_function("!Alpine.$data(document.querySelector('.results-root')).swimmersLoading")
        root.evaluate("node => { window.holdResponse = 'gender=F'; const app = Alpine.$data(node); app.gender = 'F'; void app.handleScopeChange(); }")
        page.wait_for_function('Boolean(window.releaseResponse)')
        root.evaluate("node => { const app = Alpine.$data(node); app.gender = 'M'; void app.handleScopeChange(); }")
        page.wait_for_function("!Alpine.$data(document.querySelector('.results-root')).swimmersLoading")
        page.evaluate('window.releaseResponse(); window.releaseResponse = null;')
        page.wait_for_timeout(100)
        assert root.evaluate("node => Alpine.$data(node).swimmers.every(s => s.gender === 'M')")
        root.evaluate("node => { const app = Alpine.$data(node); app.gender = ''; void app.handleScopeChange(); }")
        page.wait_for_function("!Alpine.$data(document.querySelector('.results-root')).swimmersLoading")
        root.evaluate("node => { window.holdResponse = '/athletes/1?'; void Alpine.$data(node).selectSwimmer(1); }")
        page.wait_for_function('Boolean(window.releaseResponse)')
        root.evaluate('node => Alpine.$data(node).closeSwimmer()')
        page.evaluate('window.releaseResponse(); window.releaseResponse = null;')
        page.wait_for_timeout(100)
        assert root.evaluate("node => { const app = Alpine.$data(node); return [app.selectedId, app.detail, app.detailLoading, app.detailError]; }") == [None, None, False, None]
        assert errors == [] and page.evaluate('window.cspErrors || []') == []


def test_first_dynamic_selected_swimmer_loads_once_and_history_reuses_scope() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f'{base_url}/team-results/group-sheet')
        expect(page.locator('.sheet-root')).to_be_visible()
        requests, errors = [], []
        page.on('request', lambda request: requests.append(request.url) if '/api/v1/athletes' in request.url else None)
        page.on('pageerror', lambda error: errors.append(str(error)))
        link = page.locator('a[data-team-results-view="swimmers"]:visible')
        link.evaluate("node => { node.href += '?swimmer_id=1'; }")
        link.click()
        expect(page.locator('.results-root')).to_be_visible()
        page.wait_for_function("Alpine.$data(document.querySelector('.results-root')).detail?.swimmer.swimmer_id === 1")
        assert len(requests) == 2
        page.go_back()
        expect(page.locator('.sheet-root')).to_be_visible()
        page.go_forward()
        expect(page.locator('.detail-view')).to_be_visible()
        page.wait_for_timeout(200)
        assert len(requests) == 2
        assert errors == []


def test_closing_detail_during_first_dynamic_initialization_stays_closed() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f'{base_url}/team-results/group-sheet')
        expect(page.locator('.sheet-root')).to_be_visible()
        requests = []
        page.on("request", lambda request: requests.append(request.url) if "/api/v1/athletes" in request.url else None)
        page.evaluate("""() => {
          const realFetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await realFetch(...args);
            if (String(args[0]).includes('/athletes/1?') && !window.heldInitialDetail) {
              window.heldInitialDetail = true;
              await new Promise(resolve => { window.releaseInitialDetail = resolve; });
            }
            return response;
          };
        }""")
        link = page.locator('a[data-team-results-view="swimmers"]:visible')
        link.evaluate("node => { node.href += '?swimmer_id=1'; }")
        link.click()
        page.wait_for_function('Boolean(window.releaseInitialDetail)')
        page.locator('.results-root').evaluate('node => Alpine.$data(node).closeSwimmer()')
        page.evaluate('window.releaseInitialDetail()')
        expect(page.locator('.results-root')).to_be_visible()
        page.wait_for_timeout(250)
        assert page.locator('.results-root').evaluate('node => Alpine.$data(node).selectedId') is None
        assert len(requests) == 2


def test_pending_team_results_initialization_applies_a_new_requested_swimmer() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/group-sheet")
        expect(page.locator(".sheet-root")).to_be_visible()
        page.evaluate("""() => {
          const realFetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await realFetch(...args);
            if (String(args[0]).includes('/athletes/1?') && !window.heldInitialDetail) {
              window.heldInitialDetail = true;
              await new Promise(resolve => { window.releaseInitialDetail = resolve; });
            }
            return response;
          };
        }""")
        link = page.locator('a[data-team-results-view="swimmers"]:visible')
        link.evaluate("node => { node.href += '?swimmer_id=1'; }")
        link.click()
        page.wait_for_function("Boolean(window.releaseInitialDetail)")
        page.wait_for_function("Boolean(document.querySelector('.results-root'))")
        page.evaluate("""url => {
          history.pushState({}, '', url);
          window.dispatchEvent(new PopStateEvent('popstate'));
          window.releaseInitialDetail();
        }""", f"{base_url}/team-results/swimmers?swimmer_id=3")
        root = page.locator(".results-root")
        expect(root).to_be_visible()
        expect(root.locator(".detail-header h2")).to_have_text("Browser Swimmer 03")
        assert root.evaluate("node => Alpine.$data(node).selectedId") == 3
        expect(root.locator(".results-desktop-table")).to_contain_text("No results match")


def test_initial_roster_response_cannot_reset_early_scope_choices() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.add_init_script("""const originalFetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await originalFetch(...args);
            const url = new URL(args[0], location.href);
            if (url.pathname.endsWith('/api/v1/athletes') && !url.searchParams.has('age_group')) {
              await new Promise(resolve => { window.releaseInitialList = resolve; });
            }
            return response;
          };
        """)
        page.goto(f'{base_url}/team-results/swimmers')
        page.wait_for_function('Boolean(window.releaseInitialList)')
        page.locator('.results-age-filter label:has(input[value="10"]) span').click()
        page.locator('.results-age-filter label:has(input[value="12"]) span').click()
        page.evaluate('window.releaseInitialList()')
        page.locator('.results-root').evaluate('node => Alpine.$data(node).initialization')
        expect(page.locator('.results-age-filter input:checked')).to_have_count(2)
        page.wait_for_function("!Alpine.$data(document.querySelector('.results-root')).swimmersLoading")
        assert page.locator('.results-root').evaluate("node => Alpine.$data(node).swimmers.every(s => s.current_groups.some(g => ['10', '12'].includes(g)))")


def test_audit_mobile_group_times_share_scope_without_separate_standards_read():
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors, standards_requests, writes = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda request: standards_requests.append(request.url) if request.url.endswith('/api/v1/standards') else None)
        page.on('request', lambda request: writes.append(request.url) if request.method == 'POST' and '/family-links' in request.url else None)
        page.add_init_script("window.auditCsp=[];document.addEventListener('securitypolicyviolation',e=>auditCsp.push(e.violatedDirective))")
        login(page, base_url)
        page.goto(f'{base_url}/team-results/group-sheet')
        page.locator('.sheet-filters select').nth(0).select_option('29:Y')
        page.locator('.sheet-filters select').nth(1).select_option('F')
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        expect(page.locator('.sheet-wrap:visible')).to_be_visible()
        page.get_by_role('button', name='Hide group filters').click()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        geometry = page.locator('.sheet-wrap:visible').evaluate("""node => {
          node.scrollLeft=400;
          const first=node.querySelector('tbody td');
          return {width:node.clientWidth, pinned:first.getBoundingClientRect().width};
        }""")
        assert geometry['width'] - geometry['pinned'] >= 150
        trigger = page.get_by_role('button', name='Open share dialog')
        trigger.click()
        dialog = page.get_by_role('dialog', name='Quick Share')
        expect(dialog).to_contain_text('across Short and Long Course')
        expect(dialog.locator('select')).to_have_value('never')
        for _ in range(12):
            page.keyboard.press('Tab')
            assert dialog.evaluate('node => node.contains(document.activeElement)')
        page.keyboard.press('Escape')
        expect(dialog).not_to_be_visible()
        expect(trigger).to_be_focused()
        page.get_by_role('button', name='Show group filters').click()
        page.locator('.sheet-age-filter label').filter(has=page.locator('input:not(:checked)')).first.locator('span').click()
        trigger.click()
        expect(dialog.get_by_role('button', name='Create Link')).to_be_disabled()
        expect(dialog).to_contain_text('Quick Share supports one age group')
        assert writes == []
        page.keyboard.press('Escape')
        # Exercise the workspace's dynamic page boundary with a genuine link click.
        page.set_viewport_size({'width':1280,'height':900})
        page.locator('[data-team-results-view="swimmers"]').click()
        expect(page.locator('.swimmer-card').first).to_be_visible()
        assert standards_requests == []
        page.locator('.swimmer-card').filter(has_text='Alice Example').click()
        page.get_by_role('button', name='Analyze', exact=True).click()
        analysis = page.get_by_role('dialog', name='Swimmer analysis')
        expect(analysis).to_be_visible()
        page.keyboard.press('Escape')
        expect(analysis).not_to_be_visible()
        assert errors == [] and page.evaluate('window.auditCsp') == []


def test_meet_entries_use_full_course_catalog_without_program_editor():
    with browser_app(configure_current=True) as (base_url, meet_id), browser_pages() as browser:
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        login(page, base_url)
        page.goto(f'{base_url}/meets/{meet_id}')
        expect(page.get_by_role('button', name='Edit offered events')).to_have_count(0)
        expect(page.get_by_text('Meet program', exact=True)).to_have_count(0)
        entry_sheet = page.request.get(f'{base_url}/api/v1/meets/{meet_id}/entry-sheet').json()['data']
        assert len(entry_sheet['events']) == 18
        response = page.request.post(
            f'{base_url}/api/v1/meets/{meet_id}/events',
            data={'event_keys': [entry_sheet['events'][0]['event_key']]},
        )
        assert response.status == 404
        assert errors == []


def test_meet_results_context_lists_only_participants_and_hides_general_controls():
    with browser_app(configure_current=True) as (base_url, meet_id), browser_pages() as browser:
        page = browser.new_page()
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers?roster_key=29:short&result_season_key=29:short&planned_meet_id={meet_id}&meet_id=10')
        expect(page.locator('.swimmer-card')).to_have_count(1)
        expect(page.locator('.swimmer-card')).to_contain_text('2 results')
        expect(page.locator('.team-results-tabs-sidebar')).not_to_be_visible()
        expect(page.locator('.context-share')).not_to_be_visible()
        expect(page.locator('.results-roster-season')).not_to_be_visible()
        with page.expect_response(lambda response: '/api/v1/athletes/1?' in response.url) as response:
            page.locator('.swimmer-card').filter(has_text='Alice Example').click()
        assert 'meet_id=' not in response.value.url
        assert all(row['meet_id'] == 10 for row in page.locator('.results-root').evaluate(
            'node => Alpine.$data(node).displayResults'))
        back = page.get_by_role('link', name='Back to meet', exact=False)
        public_id = page.request.get(f'{base_url}/api/v1/meets/{meet_id}').json()['data']['public_id']
        expect(back).to_have_attribute('href', f'/club/fmc/meets/{public_id}')
        expect(page.locator('.detail-toolbar')).not_to_be_visible()
        expect(page.locator('.summary-card')).to_have_count(3)
        expect(page.locator('.summary-card:visible')).to_have_count(1)
        expect(page.locator('.detail-header .lede')).not_to_be_visible()
        back.click()
        expect(page.locator('.meet-detail-page')).to_be_visible()
        page.locator('.meet-back-link').click()
        expect(page.locator('.meet-list-page')).to_be_visible()
        assert page.url.endswith('/club/fmc/meets')
        assert errors == []


def test_meet_results_context_with_no_participants_is_empty():
    with browser_app(configure_current=True) as (base_url, meet_id), browser_pages() as browser:
        page = browser.new_page()
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers?roster_key=29:short&result_season_key=29:short&planned_meet_id={meet_id}&meet_id=999999')
        expect(page.locator('.swimmer-card')).to_have_count(0)
        expect(page.get_by_role('heading', name='No swimmers found')).to_be_visible()


def test_outdated_open_tab_blocks_api_mutation_before_post():
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        page_errors = []
        page.on('pageerror', lambda error: page_errors.append(str(error)))
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers')
        page.evaluate("document.addEventListener('securitypolicyviolation', event => { window.buildGateViolations = (window.buildGateViolations || []).concat(event.violatedDirective); })")
        posts = []
        page.on('request', lambda request: posts.append(request.url) if request.method == 'POST' else None)
        page.route('**/health', lambda route: route.fulfill(
            status=200,
            headers={'X-Swimresults-Build': 'outdated-build'},
            body='',
        ))
        outcome = page.evaluate('''async () => {
          try {
            await SwimLib.apiRequest('/api/v1/personal-bests', {
              method: 'POST', key: crypto.randomUUID(), body: {},
            });
            return 'sent';
          } catch (error) {
            return error.code;
          }
        }''')
        assert outcome == 'client_outdated'
        assert posts == []
        expect(page.locator('[data-build-notice]')).to_contain_text('Reload this page')
        assert page_errors == []
        assert page.evaluate('window.buildGateViolations || []') == []


def test_reference_copy_palette_no_color_and_deleted_recovery_with_csp() -> None:
    with admin_browser_app(configure_current=True, deleted_reference_count=30) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportCopyViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportCopyViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        deleted = page.locator(".standards-deleted")
        expect(deleted).not_to_have_attribute("open", "")
        assert page.get_by_role("button", name=re.compile("Recover ")).count() == 0
        deleted.locator("summary").click()
        recovery = page.get_by_role("table", name="Deleted standards", exact=True)
        assert recovery.locator("tbody tr").count() >= 30
        assert page.locator(".standards-deleted-list").evaluate("node => node.clientHeight <= 300 && node.scrollHeight > node.clientHeight")
        usa = recovery.get_by_role("row").filter(has_text="USA Swimming Motivational Standards").filter(has_text="2024-2028")
        usa.get_by_role("button", name="Recover USA Swimming Motivational Standards", exact=True).click()
        visible_usa = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="USA Swimming Motivational Standards")
        expect(visible_usa.get_by_role("checkbox")).to_be_checked()
        visible_usa.get_by_role("link", name="View", exact=True).click()
        expect(page).to_have_url(re.compile(r"/manage/standards/[a-f0-9]{32}$"))
        expect(page.get_by_role("link", name="Copy and edit", exact=True)).to_be_visible()
        page.get_by_role("link", name="Copy and edit", exact=True).click()
        expect(page.get_by_role("textbox", name="Standard name", exact=True)).to_have_value("USA Swimming Motivational Standards (club copy)")
        page.get_by_role("tab", name="Female 15-16", exact=True).click()
        panel = page.get_by_role("tabpanel", name="Female 15-16", exact=True)
        expect(panel.get_by_role("heading")).to_have_count(0)
        for label, value in (("AAAA", "39.00"), ("AAA", "40.00"), ("AA", "55.00")):
            panel.get_by_role("textbox", name=f"{label} 100 Free", exact=True).fill(value)
        page.get_by_role("button", name="Add achievement", exact=True).click()
        names = panel.locator('.standard-achievement-name input')
        names.last.fill("State")
        panel.get_by_role("textbox", name="State 100 Free", exact=True).fill("53.00")
        color = panel.get_by_role("button", name="Color for State", exact=True)
        expect(color).to_have_text("No color")
        color.click()
        picker = page.get_by_role("dialog", name="Color for State", exact=True)
        assert picker.get_by_role("group", name="Standard color presets").get_by_role("button").all_text_contents() == ["B", "BB", "A", "AA", "AAA", "AAAA"]
        for label, color in {
            "B": "rgb(244, 204, 204)", "BB": "rgb(255, 242, 204)",
            "A": "rgb(217, 234, 211)", "AA": "rgb(207, 226, 243)",
            "AAA": "rgb(217, 210, 233)", "AAAA": "rgb(204, 204, 204)",
        }.items():
            expect(picker.get_by_role("button", name=f"{label} preset", exact=True).locator(".standard-color-swatch")).to_have_css("background-color", color)
        picker.get_by_role("button", name="No color", exact=True).click()
        page.get_by_role("button", name="Save standard", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        originals = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="USA Swimming Motivational Standards")
        expect(originals.get_by_role("checkbox", name="Apply USA Swimming Motivational Standards", exact=True)).to_be_checked()
        expect(originals.filter(has_text="Club standard").get_by_role("checkbox")).to_be_checked()
        page.goto(f"{base_url}/club/fmc/team-results/swimmers")
        page.locator(".swimmer-card").filter(has_text="Alice Example").click()
        badge = page.locator(".results-desktop-table .status-pill").filter(has_text="State").first
        expect(badge).to_be_visible()
        expect(badge).to_have_class(re.compile("standard-aa"))
        expect(badge).to_have_css("background-color", "rgb(226, 237, 246)")
        expect(badge).to_have_css("border-color", "rgb(95, 104, 112)")
        expect(badge).to_have_css("color", "rgb(95, 104, 112)")
        expect(badge).to_have_css("font-weight", "700")
        page.locator('a[data-team-results-view="group-sheet"]:visible').click()
        page.locator('.sheet-filters select').nth(0).select_option("29:Y")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        cell = page.locator(".sheet-meet-row td[data-col-index]").filter(has_text="52.10").first
        expect(cell).to_have_css("background-color", "rgb(207, 226, 243)")
        expect(cell).to_have_css("font-weight", "700")
        if page.locator(".sheet-standards-toggle").get_attribute("aria-expanded") == "false":
            page.locator(".sheet-standards-toggle").click()
        state_reference = page.locator(".sheet-standards-table th").filter(has_text="State ·")
        expect(state_reference).to_have_class(re.compile("standard-none"))
        expect(state_reference).not_to_have_attribute("style", re.compile("background-color"))
        page.set_viewport_size({"width": 390, "height": 844})
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        deleted.locator("summary").click()
        assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")
        manage = page.locator('.manage-page')
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Current season', exact=True).click()
        expect(manage.get_by_role('link', name='Edit current season', exact=True)).to_be_visible()
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Your standards', exact=True).click()
        for action in page.get_by_role('table', name='Your standards', exact=True).locator('.standards-actions').all():
            assert action.evaluate('node => node.getBoundingClientRect().right <= window.innerWidth')
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Coach accounts', exact=True).click()
        expect(page.get_by_role('heading', name='Coach accounts', exact=True)).to_be_visible()
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Your standards', exact=True).click()
        expect(page.get_by_role('heading', name='Your standards', exact=True)).to_be_visible()
        expect(deleted).to_have_attribute('open', '')
        page.keyboard.press('Escape')
        expect(deleted).to_have_attribute('open', '')
        page.locator('.standards-deleted-list').scroll_into_view_if_needed()
        expect(recovery.get_by_role('button', name=re.compile('Recover ')).first).to_be_visible()
        page.screenshot(path="/tmp/swimresults-standards-recovery-mobile.png", full_page=True)
        assert errors == []
        assert violations == []


def test_reference_copy_keeps_badge_and_cell_style_with_shared_icons() -> None:
    with admin_browser_app(configure_current=True, include_analysis_spread=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportSharedUiViolation", lambda value: violations.append(value))
        page.add_init_script("window.documentIdentity = crypto.randomUUID(); document.addEventListener('securitypolicyviolation', event => window.reportSharedUiViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/team-results/swimmers")
        document_id = page.evaluate("window.documentIdentity")

        def appearance(locator):
            return locator.evaluate("node => { const s = getComputedStyle(node); return [s.backgroundColor, s.color, s.borderTopColor, s.fontWeight, s.fontStyle, s.textDecorationLine]; }")

        def assert_close_icon(button, *, round_button=True):
            icon = button.locator("svg")
            expect(icon).to_have_count(1)
            expect(icon).to_have_attribute("viewBox", "0 0 24 24")
            assert icon.evaluate("node => node.namespaceURI") == "http://www.w3.org/2000/svg"
            expect(icon).to_have_css("width", "18px")
            expect(icon).to_have_css("height", "18px")
            expect(icon).to_have_attribute("stroke-width", "1.8")
            expect(icon.locator("use")).to_have_attribute("href", re.compile(r"/static/icons.svg\?v=[a-f0-9]+#x$"))
            page.wait_for_function("node => node.getBBox().width > 0", arg=icon.element_handle())
            expect(button).to_have_css("width", "44px")
            expect(button).to_have_css("height", "44px")
            expect(button).to_have_css("border-radius", "50%" if round_button else "3px")
            expect(button).to_have_css("border-top-width", "1px")
            expect(button).to_have_css("border-top-color", "rgb(227, 221, 208)" if round_button else "rgba(0, 0, 0, 0)")
            assert button.get_attribute("aria-label")

        def assert_editor_chrome():
            tabs = page.get_by_role("tablist", name="Age and gender tables", exact=True)
            expect(tabs).to_have_css("overflow-y", "hidden")
            expect(tabs).to_have_css("scrollbar-width", "none")
            assert tabs.evaluate("node => node.scrollHeight <= node.clientHeight")
            age_bar = page.locator(".standards-age-bar")
            expect(age_bar).to_have_css("background-color", "rgb(243, 239, 231)")
            for header in page.locator(".standards-edit-table thead th:visible").all():
                expect(header).to_have_css("background-color", "rgb(243, 239, 231)")
                expect(header).to_have_css("color", "rgb(22, 20, 15)")
                expect(header).to_have_css("border-right-width", "1px")
                expect(header).to_have_css("border-right-color", "rgb(200, 192, 173)")
            trash = page.get_by_role("button", name=re.compile("Delete B$"))
            expect(trash).to_have_css("color", "rgb(141, 37, 25)")
            expect(trash.locator("svg")).to_have_css("stroke", "rgb(141, 37, 25)")
            expect(page.get_by_role("button", name="Discard changes", exact=True).locator("svg")).to_have_css("stroke", "rgb(141, 37, 25)")

        def result_and_sheet():
            share = page.get_by_role("button", name="Open share dialog", exact=True)
            expect(share).to_have_css("border-radius", "50%")
            expect(share).to_have_css("border-top-color", "rgb(227, 221, 208)")
            expect(share).to_have_css("background-color", "rgba(0, 0, 0, 0)")
            expect(share).to_have_css("color", "rgb(107, 103, 92)")
            expect(share.locator("svg")).to_have_css("stroke", "rgb(107, 103, 92)")
            page.locator(".swimmer-card").filter(has_text="Alice Example").click()
            assert_close_icon(page.get_by_role("button", name="Close swimmer view", exact=True))
            badge = page.locator(".results-desktop-table tbody tr").filter(has_text="100 Y Free").first.locator(".status-pill").first
            expect(badge).to_be_visible()
            badge_style = appearance(badge)
            label = badge.inner_text()
            page.get_by_role("button", name="Analyze", exact=True).click()
            analysis = page.get_by_role("dialog", name="Swimmer analysis")
            expect(analysis).to_be_visible()
            analysis.locator('select').first.select_option("100 Y Free|Y")
            reference_line = analysis.locator(".analysis-standard-line.standard-aaaa").first
            expect(analysis.locator("svg.analysis-chart")).to_be_visible()
            expect(reference_line).to_have_count(1)
            assert reference_line.evaluate("node => node.getBBox().width") > 0
            expect(reference_line).to_have_css("stroke-width", "1px")
            expect(reference_line).to_have_css("stroke", "rgb(98, 98, 98)")
            expect(reference_line).to_have_css("opacity", "1")
            reference_label = analysis.locator(".analysis-standard-label.standard-aaaa").first
            expect(reference_label).to_have_css("fill", "rgb(98, 98, 98)")
            expect(reference_label).to_have_css("stroke", "none")
            analysis.get_by_role("button", name="Close", exact=True).click()
            page.locator('a[data-team-results-view="group-sheet"]:visible').click()
            page.locator('.sheet-filters select').nth(0).select_option("29:Y")
            page.locator('.sheet-filters select').nth(1).select_option("F")
            page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
            cell = page.locator(".sheet-meet-row td[data-col-index]").filter(has_text="52.10").first
            expect(cell).to_have_text("52.10")
            return label, badge_style, appearance(cell)

        original = result_and_sheet()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/manage?section=standards'))")
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        row = page.get_by_role("table", name="Your standards", exact=True).get_by_role("row").filter(has_text="USA Swimming Motivational Standards")
        row.get_by_role("link", name="Copy and edit", exact=True).click()
        expect(page.get_by_role("button", name="Save standard", exact=True)).to_be_visible()
        assert_editor_chrome()
        page.screenshot(path="/tmp/swimresults-rounded-controls-editor-desktop.png", full_page=True)
        age_remove = page.locator(".standard-age-remove:visible").first
        assert_close_icon(age_remove, round_button=False)
        page.get_by_role("button", name="Add ages", exact=True).click()
        dialog = page.get_by_role("dialog", name="Add ages", exact=True)
        close = dialog.get_by_role("button", name="Close age choices", exact=True)
        assert_close_icon(close)
        close.focus()
        expect(close).to_be_focused()
        page.keyboard.press("Escape")
        expect(dialog).not_to_be_visible()
        expect(page.get_by_role("button", name="Add ages", exact=True)).to_be_focused()
        page.get_by_role("button", name="Save standard", exact=True).click()
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/team-results/swimmers'))")
        expect(page.locator(".swimmer-card").filter(has_text="Alice Example")).to_be_visible()
        assert result_and_sheet() == original
        assert page.evaluate("window.documentIdentity") == document_id
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Open navigation", exact=True).click()
        assert_close_icon(page.get_by_role("button", name="Close navigation", exact=True), round_button=False)
        page.keyboard.press("Escape")
        expect(page.get_by_role("button", name="Open navigation", exact=True)).to_be_focused()
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        page.get_by_role("table", name="Your standards", exact=True).get_by_role("link", name="View / edit", exact=True).click()
        assert_editor_chrome()
        assert_close_icon(page.locator(".standard-age-remove:visible").first, round_button=False)
        page.screenshot(path="/tmp/swimresults-rounded-controls-editor-mobile.png", full_page=True)
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/upload/'))")
        upload_icon = page.locator(".import-dropzone-icon svg")
        expect(upload_icon).to_be_visible()
        expect(upload_icon).to_have_css("stroke", "rgb(181, 67, 35)")
        page.wait_for_function("node => node.getBBox().width > 0", arg=upload_icon.element_handle())
        upload_icon.screenshot(path="/tmp/swimresults-rounded-controls-upload-icon.png")
        assert errors == []
        assert violations == []


def test_shared_table_headings_and_light_badge_contrast_with_csp() -> None:
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportHeadingViolation", lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportHeadingViolation(event.violatedDirective)); window.headingDocument = crypto.randomUUID();")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        document_id = page.evaluate("window.headingDocument")

        def assert_headings(*, coach_accounts=True):
            headers = page.locator("thead th:visible")
            assert headers.count() > 0
            for header in headers.all():
                expect(header).to_have_css("font-size", "12px")
                expect(header).to_have_css("font-weight", "600")
                expect(header).to_have_css("font-style", "normal")
                expect(header).to_have_css("text-transform", "none")
                expect(header).to_have_css("letter-spacing", "normal")
                expect(header).to_have_css("text-decoration-line", "none")
                expect(header).to_have_css("color", "rgb(22, 20, 15)")
            if not coach_accounts:
                return
            heading = page.get_by_role("heading", name="Coach accounts", exact=True)
            expect(heading).to_have_css("font-size", "18px")
            expect(heading).to_have_css("font-weight", "600")
            expect(heading).to_have_css("font-style", "normal")
            expect(heading).to_have_css("text-decoration-line", "none")
            expect(heading).to_have_css("border-bottom-width", "0px")
            expect(heading).to_have_css("text-transform", "none")
            expect(heading).to_have_css("color", "rgb(22, 20, 15)")

        assert_headings()
        page.screenshot(path="/tmp/swimresults-admin-shared-headings.png", full_page=True)
        page.evaluate("SwimNavigation.navigate('/club/fmc/manage?section=standards')")
        expect(page.get_by_role("heading", name="Your standards", exact=True)).to_be_visible()
        assert_headings(coach_accounts=False)
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Coach accounts', exact=True).click()
        assert_headings()
        assert page.evaluate("window.headingDocument") == document_id
        page.screenshot(path="/tmp/swimresults-manage-shared-headings.png", full_page=True)
        page.goto(f"{base_url}/club/fmc/manage?section=standards")
        assert_headings(coach_accounts=False)
        page.set_viewport_size({"width": 390, "height": 844})
        assert_headings(coach_accounts=False)
        page.get_by_role('navigation', name='Settings sections').get_by_role('link', name='Coach accounts', exact=True).click()
        assert_headings()
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/team-results/swimmers'))")
        page.locator(".swimmer-card").filter(has_text="Alice Example").click()
        badge = page.locator(".result-mobile-status .status-pill").first
        expect(badge).to_be_visible()
        assert badge.evaluate("node => getComputedStyle(node).color === getComputedStyle(node).borderTopColor")
        page.screenshot(path="/tmp/swimresults-darkened-badges-mobile.png", full_page=True)
        colors = page.evaluate("""async () => {
            const response = await fetch(SwimLib.clubUrl('/api/v1/standards'));
            const groups = (await response.json()).data.standards;
            const colors = [...new Set(groups.flatMap(group => group.standards.map(cut => cut.appearance.color)))];
            return colors.map(color => {
                const node = document.createElement('span');
                node.className = 'status-pill';
                const appearance = {color, bold:true, italic:true, underline:true};
                node.style.cssText = SwimLib.achievementStyle(appearance, 'badge');
                document.body.append(node);
                const style = getComputedStyle(node);
                const result = {source:color, background:style.backgroundColor, text:style.color, border:style.borderTopColor,
                    weight:style.fontWeight, italic:style.fontStyle, underline:style.textDecorationLine, cell:SwimLib.achievementStyle(appearance, 'cell'),
                    chart:SwimLib.achievementStyle(appearance, 'chart')};
                node.remove();
                return result;
            });
        }""")

        def luminance(color):
            channels = [int(value) / 255 for value in re.findall(r"\d+", color)[:3]]
            linear = [value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4 for value in channels]
            return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))

        assert len(colors) == 6
        for row in colors:
            assert row["text"] == row["border"]
            assert (luminance(row["background"]) + 0.05) / (luminance(row["text"]) + 0.05) >= 4.5
            assert f'background-color:{row["source"]};' in row["cell"]
            assert f'--achievement-color:{row["text"].replace(" ", "")};' in row["chart"]
            assert (row["weight"], row["italic"], row["underline"]) == ("700", "italic", "underline")
        assert page.evaluate("SwimLib.achievementStyle({color:null,bold:false,italic:false,underline:false}, 'badge')").startswith("color:#16140f;")
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/meets'))")
        expect(page.locator(".meet-table")).to_be_visible()
        assert_headings(coach_accounts=False)
        page.evaluate("SwimNavigation.navigate(SwimLib.clubUrl('/roster'))")
        expect(page.locator(".roster-table")).to_be_visible()
        assert_headings(coach_accounts=False)
        page.goto(f"{base_url}/signup")
        expect(page.locator(".club-directory-table")).to_be_visible()
        assert_headings(coach_accounts=False)
        assert errors == []
        assert violations == []


def test_club_branding_preview_save_logo_reset_and_invitation_signup_with_csp():
    from io import BytesIO
    from urllib.parse import urlsplit
    from unittest.mock import patch
    from PIL import Image

    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportBrandingViolation", lambda value: violations.append(value))
        page.add_init_script("window.brandingDocument = crypto.randomUUID(); document.addEventListener('securitypolicyviolation', event => window.reportBrandingViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/manage?section=branding")
        document_id = page.evaluate("window.brandingDocument")
        page.get_by_label("Club name", exact=True).fill("Blue Wave Swimming")
        page.get_by_label("Short name", exact=True).fill("Wave")
        preview = page.get_by_label("Branding preview")
        expect(preview.get_by_role("heading", name="Blue Wave Swimming")).to_be_visible()
        expect(page.get_by_label("Theme", exact=True).locator("option")).to_have_count(5)
        page.get_by_label("Theme", exact=True).select_option("ocean")
        accent = preview.evaluate("node => getComputedStyle(node).getPropertyValue('--accent').trim()")
        assert accent == "#245c86"
        expect(preview).to_have_css("background-color", "rgb(245, 248, 251)")
        image = BytesIO()
        Image.new("RGB", (64, 64), "blue").save(image, format="PNG")
        page.get_by_label("Logo", exact=True).set_input_files({"name": "logo.png", "mimeType": "image/png", "buffer": image.getvalue()})
        expect(preview.locator("img")).to_be_visible()
        page.get_by_role("button", name="Save branding", exact=True).click()
        expect(page.get_by_role("heading", name="Manage Wave", exact=True)).to_be_visible()
        expect(page.locator(".app-topnav .club-logo")).to_be_visible()
        expect(page.locator(".app-topnav .club-logo")).to_have_js_property("naturalWidth", 64)
        assert page.locator(".app-shell").evaluate("node => getComputedStyle(node).getPropertyValue('--accent').trim()") == accent
        assert page.evaluate("window.brandingDocument") == document_id
        global_console = page.request.get(f"{base_url}/admin/")
        assert global_console.status == 200
        assert 'class="club-logo"' not in global_console.text()
        assert '.app-shell { --accent:' not in global_console.text()
        page.screenshot(path="/tmp/swimresults-branding-desktop.png", full_page=True)
        page.reload()
        expect(page.get_by_label("Club name", exact=True)).to_have_value("Blue Wave Swimming")
        document_id = page.evaluate("window.brandingDocument")
        page.get_by_role("button", name="Reset appearance", exact=True).click()
        expect(page.get_by_role("heading", name="Manage FMC", exact=True)).to_be_visible()
        expect(page.get_by_label("Club name", exact=True)).to_have_value("Blue Wave Swimming")
        expect(page.locator(".app-topnav .club-logo")).to_have_count(0)
        assert page.locator(".app-shell").evaluate("node => getComputedStyle(node).getPropertyValue('--accent').trim()") == "#b54323"
        assert page.evaluate("window.brandingDocument") == document_id
        page.get_by_role("navigation", name="Settings sections").get_by_role("link", name="Coach accounts", exact=True).click()
        with patch("swimresults.access.invitations.web.send_invitation_email", return_value=True) as mail:
            page.get_by_label("Invite a coach", exact=True).fill("browser-invite@example.test")
            page.get_by_role("button", name="Send invitation", exact=True).click()
            expect(page.get_by_role("table", name="Coach invitations")).to_contain_text("Pending")
            invite_path = urlsplit(mail.call_args.kwargs["invite_url"]).path
        assert page.evaluate("window.brandingDocument") == document_id
        signup = browser.new_page()
        signup.on("pageerror", lambda error: errors.append(str(error)))
        signup.expose_function("reportSignupViolation", lambda value: violations.append(value))
        signup.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportSignupViolation(event.violatedDirective));")
        signup.goto(base_url + invite_path)
        expect(signup.get_by_label("Email", exact=True)).to_have_value("browser-invite@example.test")
        expect(signup.get_by_label("Email", exact=True)).to_have_attribute("readonly", "")
        signup.locator('input[name="password"]').fill("password123")
        signup.locator('input[name="confirm_password"]').fill("password123")
        signup.get_by_role("button", name="Create account", exact=True).click()
        expect(signup.get_by_role("heading", name="Home", exact=True)).to_be_visible()
        page.reload()
        page.locator(".invitation-history summary").click()
        expect(page.get_by_role("table", name="Coach invitations")).to_contain_text("Accepted")
        with patch("swimresults.access.invitations.web.send_invitation_email", return_value=True) as mail:
            page.get_by_label("Invite a coach", exact=True).fill("cancel-browser@example.test")
            page.get_by_role("button", name="Send invitation", exact=True).click()
            expect(page.get_by_role("button", name="Cancel invitation to cancel-browser@example.test", exact=True)).to_be_visible()
            cancelled_path = urlsplit(mail.call_args.kwargs["invite_url"]).path
        page.get_by_role("button", name="Cancel invitation to cancel-browser@example.test", exact=True).click()
        expect(page.get_by_text("Invitation cancelled.", exact=True)).to_be_visible()
        page.locator(".invitation-history summary").click()
        expect(page.get_by_role("table", name="Coach invitations")).to_contain_text("Cancelled")
        invalid = browser.new_page()
        assert invalid.goto(base_url + cancelled_path).status == 403
        expect(invalid.get_by_role("button", name="Create account", exact=True)).to_have_count(0)
        page.get_by_role("navigation", name="Settings sections").get_by_role("link", name="Club branding and appearance", exact=True).click()
        page.set_viewport_size({"width": 390, "height": 844})
        expect(page.get_by_label("Club name", exact=True)).to_be_visible()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path="/tmp/swimresults-branding-mobile.png", full_page=True)
        assert errors == [] and violations == []


def test_family_preview_scoped_results_return_to_coach_direct_and_dynamic_with_csp():
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportFamilyPreviewViolation", lambda value: violations.append(value))
        page.add_init_script("window.previewDocument = crypto.randomUUID(); document.addEventListener('securitypolicyviolation', event => window.reportFamilyPreviewViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        page.goto(f"{base_url}/club/fmc/share-links")
        document_id = page.evaluate("window.previewDocument")
        page.locator('input[name="label"]').fill("Girls preview")
        page.locator('select[name="allowed_gender"]').select_option("F")
        page.get_by_role("button", name="Create Access Link", exact=True).click()
        expect(page.locator(".share-created-link")).to_contain_text("Access link ready")
        link = page.get_by_role("link", name="Preview", exact=True).first
        path = link.get_attribute("href")
        link.click()
        expect(page.locator(".app-topnav").get_by_role("button", name="Return to coach", exact=True)).to_be_visible()
        expect(page.locator(".app-topnav").get_by_role("link", name="Log out", exact=True)).to_have_count(0)
        expect(page.locator(".swimmer-card").filter(has_text="Alice Example")).to_be_visible()
        expect(page.locator(".swimmer-card").filter(has_text="Ben Sample")).to_have_count(0)
        assert page.evaluate("window.previewDocument") == document_id
        page.locator(".app-topnav").get_by_role("button", name="Return to coach", exact=True).click()
        expect(page.get_by_role("heading", name="Home", exact=True)).to_be_visible()
        assert page.evaluate("window.previewDocument") == document_id
        page.goto(base_url + path if path.startswith("/") else path)
        expect(page.locator(".app-topnav").get_by_role("button", name="Return to coach", exact=True)).to_be_visible()
        page.set_viewport_size({"width": 390, "height": 844})
        page.get_by_role("button", name="Open navigation", exact=True).click()
        close = page.get_by_role("button", name="Close navigation", exact=True)
        expect(close).to_have_css("border-top-color", "rgba(0, 0, 0, 0)")
        expect(close).to_have_css("border-radius", "3px")
        page.locator(".mobile-drawer").get_by_role("button", name="Return to coach", exact=True).click()
        expect(page.get_by_role("heading", name="Home", exact=True)).to_be_visible()
        assert errors == [] and violations == []


def test_account_settings_and_club_details_direct_dynamic_mobile_with_csp():
    from urllib.parse import urlsplit
    from unittest.mock import patch

    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        errors, violations = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.expose_function("reportAccountViolation", lambda value: violations.append(value))
        page.add_init_script("window.accountDocument = crypto.randomUUID(); document.addEventListener('securitypolicyviolation', event => window.reportAccountViolation(event.violatedDirective));")
        page.goto(f"{base_url}/admin/login")
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        expect(page.get_by_role("heading", name="Admin Console")).to_be_visible()
        document_id = page.evaluate("window.accountDocument")
        page.get_by_role("link", name="Account settings", exact=True).first.click()
        expect(page.get_by_role("heading", name="Profile", exact=True)).to_be_visible()
        page.get_by_label("Name", exact=True).fill("Pat Coach")
        page.get_by_role("button", name="Save profile", exact=True).click()
        expect(page.get_by_role("status", exact=True)).to_have_text("Profile saved.")
        expect(page.locator(".topnav-account")).to_have_text("Pat Coach")
        assert page.evaluate("window.accountDocument") == document_id
        page.wait_for_load_state("networkidle")
        requests = []
        page.on("request", lambda request: requests.append(request.url) if request.resource_type in {"fetch", "xhr"} else None)
        navigation = page.get_by_role("navigation", name="Settings sections")
        navigation.get_by_role("link", name="Password", exact=True).click()
        expect(page.get_by_role("heading", name="Password", exact=True)).to_be_visible()
        page.go_back()
        expect(page.get_by_role("heading", name="Profile", exact=True)).to_be_visible()
        page.get_by_role("searchbox", name="Search settings").fill("email confirmation")
        expect(page.get_by_role("heading", name="Email", exact=True)).to_be_visible()
        expect(navigation.get_by_role("link")).to_have_count(1)
        page.get_by_role("button", name="Clear settings search", exact=True).click()
        assert requests == []
        navigation.get_by_role("link", name="Email", exact=True).click()
        page.get_by_label("New email", exact=True).fill("personal@outside.example")
        page.get_by_label("Current password", exact=True).filter(visible=True).fill(password)
        with patch("swimresults.access.profile.web.send_email_change_email", return_value=True) as mail:
            page.get_by_role("button", name="Send confirmation", exact=True).click()
            expect(page.get_by_text("Waiting for confirmation from personal@outside.example.", exact=True)).to_be_visible()
            confirm_path = urlsplit(mail.call_args.kwargs["confirm_url"]).path
        page.get_by_role("button", name="Cancel email change", exact=True).click()
        expect(page.get_by_role("status", exact=True)).to_have_text("Email change cancelled.")
        assert page.request.get(f"{base_url}{confirm_path}").status == 403
        navigation.get_by_role("link", name="Password", exact=True).click()
        expect(page.get_by_role("heading", name="Password", exact=True)).to_be_visible()
        page.get_by_label("Current password", exact=True).filter(visible=True).fill(password)
        page.get_by_label("New password", exact=True).fill("NewPersonal123!")
        page.get_by_label("Confirm new password", exact=True).fill("NewPersonal123!")
        page.get_by_role("button", name="Change password", exact=True).click()
        expect(page.get_by_role("status", exact=True)).to_have_text("Password changed. Other sessions have been signed out.")
        assert page.evaluate("window.accountDocument") == document_id
        page.goto(f"{base_url}/club/fmc/account?section=email")
        expect(page.get_by_role("heading", name="Email", exact=True)).to_be_visible()
        page.get_by_label("New email", exact=True).fill("personal@outside.example")
        page.get_by_label("Current password", exact=True).filter(visible=True).fill("NewPersonal123!")
        with patch("swimresults.access.profile.web.send_email_change_email", return_value=True) as mail:
            page.get_by_role("button", name="Send confirmation", exact=True).click()
            expect(page.get_by_text("Waiting for confirmation from personal@outside.example.", exact=True)).to_be_visible()
            confirm_path = urlsplit(mail.call_args.kwargs["confirm_url"]).path
        page.goto(f"{base_url}{confirm_path}")
        expect(page.get_by_role("heading", name="Confirm your new email", exact=True)).to_be_visible()
        page.get_by_role("button", name="Confirm new email", exact=True).click()
        expect(page.get_by_role("heading", name="Sign in", exact=True)).to_be_visible()
        page.fill('input[name="email"]', "personal@outside.example")
        page.fill('input[name="password"]', "NewPersonal123!")
        page.get_by_role("button", name="Sign In", exact=True).click()
        expect(page.locator(".topnav-account")).to_have_text("Pat Coach")
        page.evaluate("SwimNavigation.navigate('/club/fmc/manage?section=club-details')")
        expect(page.get_by_role("heading", name="Club details", exact=True)).to_be_visible()
        page.get_by_label("Club codes", exact=True).fill("wave, ilwave")
        page.get_by_label("Signup email domains", exact=True).fill("example.com")
        page.get_by_role("button", name="Save club details", exact=True).click()
        expect(page.get_by_role("status", exact=True)).to_have_text("Club details saved.")
        expect(page.get_by_label("Club codes", exact=True)).to_have_value("ILWAVE,WAVE")
        page.set_viewport_size({"width": 390, "height": 844})
        page.screenshot(path="/tmp/swimresults-club-settings-mobile.png", full_page=True)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.evaluate("SwimNavigation.navigate('/club/fmc/account?section=security')")
        expect(page.get_by_role("heading", name="Password", exact=True)).to_be_visible()
        page.reload()
        expect(page.get_by_role("heading", name="Password", exact=True)).to_be_visible()
        page.get_by_role("navigation", name="Settings sections").get_by_role("link", name="Profile", exact=True).click()
        expect(page.get_by_label("Name", exact=True)).to_have_value("Pat Coach")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.screenshot(path="/tmp/swimresults-account-settings-mobile.png", full_page=True)
        assert errors == []
        assert violations == []


def test_results_use_classified_detail_without_fetching_standards_and_load_only_page_assets() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors = []
        requests = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.on('request', lambda request: requests.append(request.url))
        held = []
        page.route('**/api/v1/standards', lambda route: held.append(route))
        page.goto(f'{base_url}/team-results/swimmers?swimmer_id=1', wait_until='domcontentloaded')
        assert page.evaluate('document.compatMode') == 'CSS1Compat'
        assert 'results.js analysis.js share.js' not in page.locator('body').inner_text()
        expect(page.locator('.swimmer-card')).to_have_count(41)
        assert not held
        page.wait_for_function("window.Alpine && document.querySelector('.results-root') && Alpine.$data(document.querySelector('.results-root')).detail?.swimmer.swimmer_id === 1 && !Alpine.$data(document.querySelector('.results-root')).detailLoading")
        assert page.locator('.results-root').evaluate('node => Alpine.$data(node).detail.results.map(result => result.time_seconds).sort((a, b) => a - b)') == [52.1, 57.1]
        assert {url.split('/static/')[1].split('?')[0] for url in requests if '/static/' in url and '.js' in url} == {
            'icons.js', 'lib.js', 'bootstrap.js', 'nav.js', 'dynamic_pages.js', 'team_results.js',
            'results.js', 'analysis.js', 'share.js',
            'vendor/alpine-3.14.8.min.js',
        }
        assert not any('/static/sheet.' in url for url in requests)
        assert not any('/api/v1/standards' in url for url in requests)
        page.locator('.results-root').evaluate('node => Alpine.$data(node).initialization')
        page.unroute('**/api/v1/standards')
        page.reload(wait_until='networkidle')
        page.reload(wait_until='networkidle')
        assert page.evaluate("performance.getEntriesByType('resource').filter(e => new URL(e.name).pathname.startsWith('/static/')).every(e => e.transferSize === 0)")
        document_id = page.evaluate('window.__assetDocument = crypto.randomUUID()')
        page.get_by_role('link', name='Group Times', exact=True).click()
        expect(page.locator('.sheet-root')).to_be_visible()
        page.get_by_role('link', name='Individual Times', exact=True).click()
        expect(page.locator('.results-root')).to_be_visible()
        page.get_by_role('link', name='Group Times', exact=True).click()
        expect(page.locator('.sheet-root')).to_be_visible()
        assert sum('/static/sheet.js?' in url for url in requests) == 1
        assert sum('/static/sheet.css?' in url for url in requests) == 1
        assert page.evaluate('window.__assetDocument') == document_id
        assert not errors
        assert not page.evaluate('window.cspErrors')


@pytest.mark.parametrize("entry", ["direct", "navigation", "tabs"])
def test_results_bootstrap_fetches_before_features_and_reuses_scoped_requests(entry) -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors, requests, held = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        if entry == "tabs":
            page.goto(f"{base_url}/team-results/group-sheet")
            expect(page.locator(".sheet-root")).to_be_visible()
        page.on("request", lambda request: requests.append(request.url))
        asset = "vendor/alpine-3.14.8.min.js" if entry == "direct" else "results.js"
        page.route(f"**/static/{asset}?*", lambda route: held.append(route))
        target = f"{base_url}/team-results/swimmers?swimmer_id=1&gender=F&age_group=15-16&age_group=15-16"
        if entry == "direct":
            page.goto(target, wait_until="commit")
        elif entry == "navigation":
            page.evaluate("url => { window.bootstrapNavigation = SwimNavigation.navigate(url); }", target)
        else:
            link = page.get_by_role("link", name="Individual Times", exact=True)
            link.evaluate("(node, url) => { node.href = url; }", target)
            link.click()
        page.wait_for_function("performance.getEntriesByType('resource').filter(e => e.name.includes('/api/v1/athletes') && e.responseEnd).length === 2")
        assert len(held) == 1
        assert len([url for url in requests if "/api/v1/athletes" in url]) == 2
        assert all(url.startswith(f"{base_url}/api/v1/athletes") for url in requests if "/api/v1/athletes" in url)
        assert all(url.count("age_group=15-16") == 1 for url in requests if "/api/v1/athletes" in url)
        if entry == "direct":
            assert page.evaluate("typeof window.Alpine") == "undefined"
        else:
            assert not page.locator(".results-root").count()
        held.pop().continue_()
        if entry == "navigation":
            page.evaluate("window.bootstrapNavigation")
        page.wait_for_function("window.Alpine && document.querySelector('.results-root') && Alpine.$data(document.querySelector('.results-root')).detail?.swimmer.swimmer_id === 1 && !Alpine.$data(document.querySelector('.results-root')).detailLoading")
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(2)
        assert page.locator(".results-root").evaluate("node => Alpine.$data(node).results.map(row => row.time_seconds).sort((a,b) => a-b)") == [52.1, 57.1]
        assert len([url for url in requests if "/api/v1/athletes" in url]) == 2
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_results_bootstrap_cancels_data_when_navigation_is_superseded() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors, held_assets, held_data = [], [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.route("**/static/results.js?*", lambda route: held_assets.append(route))
        page.route("**/api/v1/athletes**", lambda route: held_data.append(route))
        with page.expect_request("**/api/v1/athletes/1?*"):
            page.evaluate("url => { window.bootstrapNavigation = SwimNavigation.navigate(url).catch(error => { window.bootstrapError = error.name; }); }", f"{base_url}/team-results/swimmers?swimmer_id=1")
        with page.expect_event("requestfailed", predicate=lambda request: "/api/v1/athletes?" in request.url), page.expect_event("requestfailed", predicate=lambda request: "/api/v1/athletes/1?" in request.url):
            page.evaluate("url => SwimNavigation.navigate(url)", f"{base_url}/meets")
        expect(page.locator("[x-data=meetListPage]")).to_be_visible()
        assert len(held_assets) == 1
        assert len(held_data) == 2
        held_assets.pop().continue_()
        page.evaluate("window.bootstrapNavigation")
        assert page.evaluate("window.bootstrapError") == "AbortError"
        assert not page.locator(".results-root").count()
        for route in held_data:
            route.abort()
        page.unroute("**/api/v1/athletes**")
        page.evaluate("url => SwimNavigation.navigate(url)", f"{base_url}/team-results/swimmers?swimmer_id=1")
        expect(page.locator(".results-desktop-table tbody tr")).to_have_count(2)
        assert page.locator(".results-root").evaluate("node => Alpine.$data(node).results.map(row => row.time_seconds).sort((a,b) => a-b)") == [52.1, 57.1]
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_results_escape_rendered_fields_and_resize_without_requests() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        desktop = page.locator(".results-desktop-table tbody tr")
        mobile = page.locator(".result-mobile-card")
        expect(desktop).to_have_count(2)
        expect(mobile).to_have_count(0)
        attack = '<img src=x onerror="window.unsafeField=true"> & "quoted"'
        page.locator(".results-root").evaluate("""(node, value) => {
            const app = Alpine.$data(node);
            app.swimmers.find(swimmer => swimmer.swimmer_id === 1).name = value;
            Object.assign(app.detail.results[0], {event_name: value, meet_name: value, place_text: value});
        }""", attack)
        expect(page.locator('.swimmer-card[data-swimmer-id="1"]')).to_contain_text(attack)
        expect(desktop.first).to_contain_text(attack)
        expect(desktop.locator("img")).to_have_count(0)
        page.locator(".results-root").evaluate("""node => {
            const result = Alpine.$data(node).detail.results[0];
            result.standard_appearance = {color: '#177e89', bold: false, italic: false, underline: false};
            result.senior_cuts = [{label: 'Senior test cut', style: 'cutoff-age-group', qualified: true,
              appearance: {color: '#177e89', bold: false, italic: false, underline: false}}];
        }""")
        badge = desktop.first.locator('.standard-tip').first
        senior_badge = desktop.first.get_by_text('Senior test cut', exact=True)
        expect(senior_badge).to_be_visible()
        expect(badge).to_have_css('font-weight', '400')
        page.locator(".results-root").evaluate("""node => {
            const result = Alpine.$data(node).detail.results[0];
            result.standard_appearance.bold = true;
            result.senior_cuts[0].appearance.italic = true;
        }""")
        expect(badge).to_have_css('font-weight', '700')
        expect(senior_badge).to_have_css('font-style', 'italic')
        page.on("request", lambda request: requests.append(request.url))
        page.set_viewport_size({"width": 390, "height": 844})
        expect(desktop).to_have_count(0)
        expect(mobile).to_have_count(2)
        expect(mobile.first).to_contain_text(attack)
        expect(mobile.locator("img")).to_have_count(0)
        expect(mobile.first.get_by_text('Senior test cut', exact=True)).to_have_css('font-style', 'italic')
        assert not page.evaluate("window.unsafeField")
        assert not any("/api/" in url for url in requests)
        page.set_viewport_size({"width": 1280, "height": 900})
        expect(desktop).to_have_count(2)
        expect(mobile).to_have_count(0)
        assert not any("/api/" in url for url in requests)
        button = desktop.last.locator(".event-cell-button")
        button.focus()
        page.keyboard.press("Enter")
        expect(page.get_by_role("dialog", name="Swimmer analysis")).to_be_visible()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog", name="Swimmer analysis")).not_to_be_visible()
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_mobile_individual_times_keeps_offscreen_results_keyboard_accessible() -> None:
    def seed(fixture):
        connection = connect_test_db(fixture.db_path)
        try:
            connection.executemany("""
                INSERT INTO results (swimmer_id, meet_id, season_id, swimmer_age, event_age,
                    event_id, event_name, event_course, event_distance, event_stroke, num_legs,
                    round_name, time_text, time_seconds, source_url)
                VALUES (1, 10, 29, 15, '15-16', '1|100|Y|1', '100 Y Free', 'Y', 100, '1', 1,
                    'Finals', ?, ?, 'browser-long-history')
            """, [(f"{seconds}.00", seconds) for seconds in range(60, 72)])
            connection.commit()
        finally:
            connection.close()

    with browser_app(configure_current=True, fixture_hook=seed) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        errors, requests = [], []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        page.on("request", lambda request: requests.append(request.url))
        page.goto(f"{base_url}/team-results/swimmers?swimmer_id=1")
        cards = page.locator(".result-mobile-card")
        expect(cards).to_have_count(14)
        expect(cards.last).not_to_be_in_viewport()
        badge = cards.last.locator(".standard-tip").first
        badge.focus()
        expect(badge).to_be_focused()
        expect(badge).to_be_in_viewport()
        assert len([url for url in requests if "/api/v1/athletes" in url]) == 2
        assert not errors
        assert not page.evaluate("window.cspErrors")


def test_navigation_while_a_page_asset_is_loading_keeps_the_latest_destination() -> None:
    with browser_app(configure_current=True) as (base_url, _), browser_pages() as browser:
        page = browser.new_page()
        errors, requests, held = [], [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("window.cspErrors=[]; document.addEventListener('securitypolicyviolation', e => window.cspErrors.push(e.violatedDirective));")
        login(page, base_url)
        document_id = page.evaluate('window.__assetDocument = crypto.randomUUID()')
        page.on('request', lambda request: requests.append(request.url))
        page.route('**/static/roster.js?*', lambda route: held.append(route))
        with page.expect_request('**/static/roster.js?*'):
            page.evaluate("url => { window.__assetNavigation = SwimNavigation.navigate(url).catch(error => { window.__assetError = error.name; }); }", f'{base_url}/roster')
        page.evaluate('url => SwimNavigation.navigate(url)', f'{base_url}/meets')
        expect(page.locator('[x-data=meetListPage]')).to_be_visible()
        assert len(held) == 1
        held.pop().continue_()
        page.evaluate('window.__assetNavigation')
        assert page.evaluate('window.__assetError') == 'AbortError'
        expect(page.locator('[x-data=meetListPage]')).to_be_visible()
        assert not page.locator('[x-data=rosterPage]').count()
        page.evaluate('url => SwimNavigation.navigate(url)', f'{base_url}/roster')
        expect(page.locator('[x-data=rosterPage]')).to_be_visible()
        assert sum('/static/roster.js?' in url for url in requests) == 1
        assert page.evaluate('window.__assetDocument') == document_id
        assert not errors
        assert not page.evaluate('window.cspErrors')


def test_birthdate_correction_updates_past_rosters_and_import_conflicts_need_review(tmp_path):
    from swimresults.athletes.profiles.service import update_roster_swimmer
    from swimresults.platform.database import connect_results_db

    swimmer_form = {
        "first_name": "Alice", "last_name": "Example", "gender": "F",
        "birth_date": "2015-01-01", "usaswimming_id": "ABCDEF12345678",
    }

    def setup(fixture):
        fixture._configure_roster(season_id=29, course_type="short", swimmer_ids=(1,))
        with connect_results_db(fixture.db_path, club_slug="fmc") as connection:
            assert update_roster_swimmer(
                connection, 1, swimmer_form, timestamp="2026-09-01", actor="coach",
            )

    with browser_app(configure_current=True, fixture_hook=setup) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.add_init_script("window.cspViolations = []; document.addEventListener('securitypolicyviolation', e => cspViolations.push(e.violatedDirective));")
        login(page, base_url)
        detail_url = f"{base_url}/api/v1/athletes/1?include=history,standards&roster_key=29:short"

        def official_swim():
            response = page.request.get(detail_url)
            assert response.ok
            return next(row for row in response.json()["data"]["results"] if row["time_seconds"] == 52.10)

        before = official_swim()
        assert before["standards_basis"]["age_group"] == "11"
        page.goto(f"{base_url}/roster")
        page.get_by_role("button", name="More actions for Alice Example").click()
        page.get_by_role("button", name="Edit swimmer").click()
        edit = page.get_by_role("dialog").filter(has_text="Edit swimmer")
        expect(edit).to_contain_text("Changing this date updates age groups and standards for every season.")
        edit.locator('input[name="birth_date"]').fill("2011-01-01")
        edit.get_by_role("button", name="Save swimmer").click()
        expect(page.get_by_text("Swimmer updated.", exact=True)).to_be_visible()
        page.get_by_role("link", name="Alice Example").click()
        profile = page.locator(".profile-dialog")
        expect(profile).to_contain_text("Age group 15-16")
        profile.screenshot(path=tmp_path / "corrected-swimmer-profile.png", animations="disabled")
        after = official_swim()
        assert after["standards_basis"]["age_group"] == "15-16"
        assert [after[key] for key in ("meet_id", "meet_date", "time_seconds", "swimmer_age")] == [
            before[key] for key in ("meet_id", "meet_date", "time_seconds", "swimmer_age")
        ]
        assert after["standard_label"] != before["standard_label"]
        assert page.evaluate("cspViolations") == []

        contents = "\n".join([
            webapp_fixture.build_b1_line(name="Sample Invitational"),
            webapp_fixture.build_c1_line("FMC"),
            webapp_fixture.build_d1_line(
                source_member_number="20001", first_name="Alice", last_name="Example",
                preferred_name="", age="12", dob="01012015", usaswimming_id=swimmer_form["usaswimming_id"],
            ),
            webapp_fixture.build_e1_line(member_number="20001"),
            webapp_fixture.build_e2_line(time_seconds=57.50),
        ]).encode("latin-1")
        page.goto(f"{base_url}/upload/?create_meet=1")
        page.locator('input[name="files"]').set_input_files({
            "name": "sample-invitational.hy3", "mimeType": "text/plain", "buffer": contents,
        })
        page.get_by_role("button", name="Continue", exact=True).click()
        expect(page.get_by_role("heading", name="Need your decision")).to_be_visible(timeout=15000)
        expect(page.get_by_text("Date of birth differs from the roster.", exact=False)).to_be_visible()
        decision = page.get_by_role("combobox", name="Decision for Alice Example")
        expect(decision).to_have_value("")
        page.screenshot(path=tmp_path / "birthdate-conflict-review.png", animations="disabled")
        decision.select_option("match:1")
        page.get_by_role("button", name="Add only this meet").click()
        expect(page.locator(".import-upload-form")).to_be_visible(timeout=15000)
        data = page.request.get(detail_url).json()["data"]
        assert any(row["time_seconds"] == 57.50 for row in data["results"])
        page.goto(f"{base_url}/roster")
        page.get_by_role("link", name="Alice Example").click()
        expect(profile).to_contain_text("Born 2011-01-01")
        assert page.evaluate("cspViolations") == []
        assert errors == []


@pytest.mark.parametrize('navigation', ['direct', 'dynamic', 'foreground_retry'])
def test_birthday_profile_refresh_and_individual_groups_stay_stable(navigation):
    from datetime import UTC, datetime
    from unittest.mock import patch
    from swimresults.athletes.profiles.ages.service import refresh_due_ages
    from swimresults.imports.repository import upsert_identity_profile
    from swimresults.platform.database import connect_results_db

    current_day = [date(2026, 10, 16)]
    fixture_holder = []

    def setup(fixture):
        fixture_holder.append(fixture)
        with connect_results_db(fixture.db_path, club_slug='fmc') as connection:
            upsert_identity_profile(connection, 1, first_name='Alice', last_name='Example', preferred_name='',
                                    birth_date='2010-10-17', updated_at='2026-10-16')
        fixture._configure_roster(swimmer_ids=(1,))

    with patch('swimresults.platform.age_functions.age_day', side_effect=lambda: current_day[0]), \
         patch('swimresults.athletes.profiles.service.age_day', side_effect=lambda: current_day[0]), \
         patch('swimresults.shared.ages.age_day', side_effect=lambda *_: current_day[0]), \
         browser_app(configure_current=True, fixture_hook=setup) as (base_url, _), browser_pages() as browser:
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors, requests = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.add_init_script("document.addEventListener('securitypolicyviolation', e => { window.ageCspViolations = [...(window.ageCspViolations || []), e.violatedDirective]; });")
        login(page, base_url)
        page.clock.install(time=datetime(2026, 10, 17, 4, 59, 58, tzinfo=UTC))
        page.on('request', lambda request: requests.append(request.url) if '/api/v1/' in request.url else None)
        if navigation == 'dynamic':
            page.evaluate("url => SwimNavigation.navigate(url)", f'{base_url}/roster')
        else:
            page.goto(f'{base_url}/roster')
        root = page.locator('.roster-page')
        page.wait_for_function("() => document.querySelector('.roster-page') && Alpine.$data(document.querySelector('.roster-page')).swimmers.length > 0")
        saved_groups = root.evaluate("node => Alpine.$data(node).swimmers.find(row => row.swimmer_id === 1).current_groups")
        root.evaluate("node => { const c = Alpine.$data(node); c.openProfile(c.swimmers.find(row => row.swimmer_id === 1)); }")
        profile = page.locator('.profile-dialog')
        expect(profile.locator('dd').filter(has_text=re.compile('^15$'))).to_be_visible()
        assert not [url for url in requests if '/athletes/ages' in url]
        foreground = navigation == 'foreground_retry'
        if foreground:
            page.evaluate("window.ageHidden = true; Object.defineProperty(document, 'hidden', {configurable:true,get:() => window.ageHidden}); document.dispatchEvent(new Event('visibilitychange'))")
        current_day[0] = date(2026, 10, 17)
        assert refresh_due_ages(fixture_holder[0].db_path, instant=datetime(2026, 10, 17, 5, tzinfo=UTC)) == 1
        page.clock.fast_forward(2100)
        if foreground:
            assert not [url for url in requests if '/athletes/ages' in url]
            page.route('**/api/v1/athletes/ages?*', lambda route: route.fulfill(status=503, body='Retry later'), times=1)
            with page.expect_response(lambda response: '/athletes/ages' in response.url and response.status == 503):
                page.evaluate("window.ageHidden = false; document.dispatchEvent(new Event('visibilitychange'))")
            assert root.evaluate("node => Alpine.$data(node).ageDisplayDay") == '2026-10-16'
            page.wait_for_function("() => Alpine.$data(document.querySelector('.roster-page')).ageController === null")
            page.clock.fast_forward(15001)
        expect(profile.locator('dd').filter(has_text=re.compile('^16$'))).to_be_visible()
        assert len([url for url in requests if '/athletes/ages' in url]) == (2 if foreground else 1)
        assert root.evaluate("node => Alpine.$data(node).swimmers.find(row => row.swimmer_id === 1).current_groups") == saved_groups
        root.evaluate("node => { document.dispatchEvent(new Event('visibilitychange')); document.dispatchEvent(new Event('visibilitychange')); }")
        assert len([url for url in requests if '/athletes/ages' in url]) == (2 if foreground else 1)
        profile.get_by_role('button', name='Close', exact=True).last.click()
        assert root.evaluate("node => Alpine.$data(node).ageTimer === null && Alpine.$data(node).ageController === null")
        page.evaluate("url => SwimNavigation.navigate(url)", f'{base_url}/team-results/swimmers?swimmer_id=1')
        results = page.locator('.results-root')
        page.wait_for_function("() => { const root = document.querySelector('.results-root'); return root && Alpine.$data(root).detail?.results.length > 0; }")
        labels = results.evaluate("node => Alpine.$data(node).swimmers.find(row => row.swimmer_id === 1).current_groups")
        assert labels == saved_groups
        page.wait_for_timeout(100)
        page.evaluate("window.birthdayMutations = 0; window.birthdayObserver = new MutationObserver(rows => window.birthdayMutations += rows.length); window.birthdayObserver.observe(document.querySelector('.app-shell'), {subtree:true, childList:true, characterData:true});")
        settled_requests = len(requests)
        page.clock.fast_forward(86400000)
        page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
        assert len(requests) == settled_requests
        assert page.evaluate('window.birthdayMutations') == 0
        header = page.locator('.detail-header .lede')
        expect(header).to_be_visible()
        header_parts = header.inner_text().split(' • ')
        assert header_parts[:2] == ['F', ', '.join(saved_groups)]
        assert all(part.startswith('Updated ') for part in header_parts[2:])
        card_groups = page.locator('.swimmer-card[data-swimmer-id="1"] .swimmer-meta span').nth(1)
        card_groups.scroll_into_view_if_needed()
        expect(card_groups).to_have_text(', '.join(saved_groups))
        assert not errors
        assert page.evaluate('window.ageCspViolations || []') == []


def test_warm_chromium_keeps_test_contexts_isolated():
    with browser_app() as (base_url, _):
        with browser_pages() as first:
            page=first.new_page()
            assert page.context.browser is _session_browser
            page.goto(base_url)
            page.evaluate("localStorage.setItem('isolation-check','private')")
            page.context.add_cookies([{'name':'isolation-check','value':'private','url':base_url}])
        assert _session_browser.contexts == []
        with browser_pages() as second:
            page=second.new_page()
            assert page.context.browser is _session_browser
            page.goto(base_url)
            assert page.evaluate("localStorage.getItem('isolation-check')") is None
            assert all(cookie['name']!='isolation-check' for cookie in page.context.cookies())
        assert _session_browser.contexts == []


def test_standard_season_versions_correct_results_and_reject_overlapping_edits():
    with admin_browser_app(configure_current=True) as (base_url,email,password), browser_pages() as browser:
        page=browser.new_page(viewport={'width':1440,'height':1000})
        errors,violations=[],[]
        page.on('pageerror',lambda error:errors.append(str(error)))
        page.expose_function('reportSeasonViolation',lambda value:violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation',event=>window.reportSeasonViolation(event.violatedDirective))")
        page.goto(base_url+'/admin/login')
        page.get_by_label('Email').fill(email)
        page.locator('input[name="password"]').fill(password)
        page.locator('button[type="submit"]').click()
        page.goto(base_url+'/club/fmc/manage?section=standards')
        reference=page.get_by_role('table',name='Your standards',exact=True).get_by_role('row').filter(has_text='USA Swimming Motivational Standards')
        reference.get_by_role('link',name='Copy and edit',exact=True).click()
        page.get_by_label('Standard name',exact=True).fill('Season correction')
        page.get_by_label('First season',exact=True).select_option('29')
        page.get_by_label('Last season',exact=True).select_option('29')
        page.get_by_role('tab',name='Female 15-16',exact=True).click()
        panel=page.get_by_role('tabpanel',name='Female 15-16',exact=True)
        panel.get_by_role('textbox',name='AAAA 100 Free',exact=True).fill('39.00')
        panel.get_by_role('textbox',name='AAA 100 Free',exact=True).fill('40.00')
        panel.get_by_role('textbox',name='AA 100 Free',exact=True).fill('55.00')
        page.get_by_role('button',name='Save standard',exact=True).click()
        saved=page.get_by_role('table',name='Your standards',exact=True).get_by_role('row').filter(has_text='Season correction')
        expect(saved).to_contain_text('2025-2026')
        saved.get_by_role('link',name='View / edit',exact=True).click()
        expect(page.get_by_role('heading',name='Edit standard',exact=True)).to_be_visible()
        correction_url=page.url
        expect(page.get_by_label('First season',exact=True)).to_have_value('29')
        expect(page.get_by_label('Last season',exact=True)).to_have_value('29')
        page.goto(correction_url)
        expect(page.get_by_label('First season',exact=True)).to_have_value('29')
        expect(page.get_by_label('Last season',exact=True)).to_have_value('29')
        page.locator('.standard-history summary').click()
        expect(page.locator('.standard-history')).to_contain_text('Revision 1')
        page.get_by_role('link',name='New season version',exact=True).click()
        expect(page.get_by_role('heading',name='New season version',exact=True)).to_be_visible()
        expect(page.get_by_label('First season',exact=True)).to_have_value('30')
        page.get_by_role('button',name='Save standard',exact=True).click()
        versions=page.get_by_role('table',name='Your standards',exact=True).get_by_role('row').filter(has_text='Season correction')
        expect(versions).to_have_count(2)
        expect(versions.filter(has_text='2026-2027 onward')).to_have_count(1)
        page.goto(correction_url)
        page.get_by_label('Last season',exact=True).select_option('30')
        page.get_by_role('button',name='Save standard',exact=True).click()
        expect(page.get_by_role('alert')).to_contain_text('overlap')
        page.get_by_label('Last season',exact=True).select_option('29')
        page.set_viewport_size({'width':390,'height':844})
        expect(page.get_by_label('First season',exact=True)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert errors==[] and violations==[]


def test_global_standard_seasons_are_readonly_and_club_copy_uses_same_controls(tmp_path):
    with admin_browser_app(configure_current=True) as (base_url, email, password), browser_pages() as browser:
        page = browser.new_page(viewport={'width': 1280, 'height': 900})
        errors, violations = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.expose_function('reportSharedSeasonViolation', lambda value: violations.append(value))
        page.add_init_script("document.addEventListener('securitypolicyviolation', event => window.reportSharedSeasonViolation(event.violatedDirective));")
        page.goto(f'{base_url}/admin/login')
        page.fill('input[name="email"]', email)
        page.fill('input[name="password"]', password)
        page.click('button[type="submit"]')
        page.goto(f'{base_url}/club/fmc/manage?section=standards')
        row = page.get_by_role('table', name='Your standards', exact=True).get_by_role('row').filter(has_text='USA Swimming Motivational Standards')
        expect(row).to_contain_text('Global standard')
        row.get_by_role('link', name='View', exact=True).click()
        first = page.get_by_label('First season', exact=True)
        last = page.get_by_label('Last season', exact=True)
        expect(first).to_have_value('28')
        expect(last).to_have_value('31')
        expect(first).to_be_disabled()
        expect(last).to_be_disabled()
        page.screenshot(path=str(tmp_path / 'standards-global-common-seasons.png'), full_page=True)
        page.get_by_role('link', name='Copy and edit', exact=True).click()
        first = page.get_by_label('First season', exact=True)
        last = page.get_by_label('Last season', exact=True)
        expect(first).to_have_value('28')
        expect(last).to_have_value('31')
        expect(first).to_be_enabled()
        expect(last).to_be_enabled()
        first.select_option('29')
        last.select_option('30')
        page.get_by_role('button', name='Save standard', exact=True).click()
        saved_row = page.get_by_role('table', name='Your standards', exact=True).get_by_role('row').filter(has_text='USA Swimming Motivational Standards (club copy)')
        expect(saved_row).to_contain_text('Club standard')
        saved_row.get_by_role('link', name='View / edit', exact=True).click()
        expect(page.get_by_role('heading', name='Edit standard', exact=True)).to_be_visible()
        expect(page.get_by_label('First season', exact=True)).to_have_value('29')
        expect(page.get_by_label('Last season', exact=True)).to_have_value('30')
        data = page.evaluate("JSON.parse(document.querySelector('[data-standard-editor]').textContent).standard")
        assert (data['scope'], data['applies_from_season'], data['applies_through_season']) == ('club', 29, 30)
        assert errors == [] and violations == []

def test_static_demo_stays_under_one_frontend_entry_point(tmp_path) -> None:
    import subprocess
    import sys
    from pathlib import Path
    from urllib.parse import urlsplit
    from urllib.request import urlopen
    from swimresults.runtime.factory import create_app

    site = tmp_path / 'static-demo'
    exporter = Path(__file__).resolve().parents[1] / 'scripts/demo/build.py'
    subprocess.run([sys.executable, str(exporter), '--output', str(site)], check=True, capture_output=True, text=True)
    assert not (site / 'club').exists()
    for path in site.rglob('*'):
        if path.suffix in {'.html', '.js', '.json'}:
            assert '/club/' not in path.read_text(), path
            assert 'swimresults-fabricated-demo-' not in path.read_text(), path
    db = tmp_path / 'public.sqlite'
    connection = connect_test_db(db)
    connection.close()
    app = create_app(db)
    app.config['DEMO_DIR'] = str(site / 'demo')
    server = make_server('127.0.0.1', 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    origin = f'http://127.0.0.1:{server.server_port}'
    try:
        import json
        summary = json.loads((site / 'summary.json').read_text())
        sample = summary['imports'][0]
        assert summary['swimmers'] >= 60 and summary['results'] >= 1200 and summary['meets'] == 6
        hy3 = urlopen(f"{origin}{summary['asset_prefix']}files/{sample['filename']}").read().decode('latin-1')
        assert hy3.startswith('B1' + sample['name']) and hy3.count('\nE2') == sample['results']
        import gzip
        import re
        from bs4 import BeautifulSoup
        prefix = summary['asset_prefix']
        assert re.fullmatch(r'/demo/assets/[0-9a-f]{20}/', prefix)
        asset_directory = site / prefix.removeprefix('/')
        assert sorted((site / 'demo/assets').iterdir()) == [asset_directory]
        client = app.test_client()
        shell = client.get('/demo/')
        assert shell.cache_control.no_cache and not shell.cache_control.immutable
        for asset in asset_directory.rglob('*'):
            if not asset.is_file() or asset.suffix == '.gz':
                continue
            response = client.get('/demo/' + asset.relative_to(site / 'demo').as_posix(),
                                  headers={'Accept-Encoding': 'gzip'})
            assert response.status_code == 200, asset
            assert response.cache_control.public and response.cache_control.immutable, asset
            assert response.cache_control.max_age == 31536000, asset
            assert not response.cache_control.no_cache, asset
            assert 'Set-Cookie' not in response.headers
            assert response.headers['Content-Security-Policy'] == shell.headers['Content-Security-Policy']
            if asset.with_suffix(asset.suffix + '.gz').is_file():
                assert response.headers['Content-Encoding'] == 'gzip', asset
                assert gzip.decompress(response.data) == asset.read_bytes(), asset
            else:
                assert response.data == asset.read_bytes(), asset
        document = BeautifulSoup(shell.data, 'html.parser')
        asset_nodes = (
            document.find_all(href=True)
            + document.find_all(src=True)
            + document.find_all('meta', attrs={'name': 'swimresults-icons'})
        )
        for node in asset_nodes:
            value = node.get('href') or node.get('src') or node.get('content')
            if value.startswith('/demo/assets/'):
                assert value.startswith(prefix), value
                assert (site / urlsplit(value).path.removeprefix('/')).is_file(), value
        css = (asset_directory / 'app.css').read_text()
        for value in re.findall(r'url\(([^)]+)\)', css):
            assert value.startswith(prefix), value
            assert (site / urlsplit(value).path.removeprefix('/')).is_file(), value
        adapter = (asset_directory / 'demo.js').read_text()
        assert prefix + 'data/' in adapter and prefix + 'files/' in adapter
        assert '/static/' not in shell.get_data(as_text=True)
        with browser_pages() as browser:
            page = browser.new_page(viewport={'width': 1440, 'height': 900})
            errors, violations, requests = [], [], []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('request', lambda request: requests.append((request.method, request.resource_type, request.url)))
            page.expose_function('reportDemoViolation', lambda value: violations.append(value))
            page.add_init_script("document.addEventListener('securitypolicyviolation', e => window.reportDemoViolation(e.violatedDirective));")
            page.add_init_script("""
              localStorage.setItem('swimresults.sheetKeyboardHintDismissed', 'real-hint');
              localStorage.setItem('swimresults.meetFilters:/club/fmc', 'real-meets');
              localStorage.setItem('swimresults.sheetSelections:/club/fmc', 'real-sheet');
            """)
            page.goto(origin)
            cookie_before = page.context.cookies()
            buttons = page.locator('.home-buttons a')
            expect(buttons).to_have_text(['Sign in', 'Sign up', 'Try the demo'])
            expect(page.get_by_role('link', name='Sign in', exact=True)).to_have_attribute('href', '/login')
            expect(page.get_by_role('link', name='Sign up', exact=True)).to_have_attribute('href', '/signup')
            expect(buttons.first).to_be_in_viewport()
            expect(page.locator('.home-tour')).not_to_be_in_viewport()
            expect(page.locator('#fiction-note')).to_contain_text('any resemblance to actual persons, living or dead, is entirely coincidental')
            page.get_by_role('link', name='How it works').click()
            expect(page.locator('.home-tour')).to_be_in_viewport()
            expect(page.locator('.home-tour-panel:visible')).to_have_count(1)
            page.get_by_role('tab', name='Import the file').click()
            expect(page.locator('.home-tour-panel:visible img')).to_have_attribute('alt', 'Import review')
            page.get_by_role('link', name='Try the demo', exact=True).click()
            assert urlsplit(page.url).path == '/demo/'
            page.evaluate('window.demoDocumentSentinel = true')
            document_requests = [request for request in requests if request[1] == 'document']
            expect(page.locator('.meet-table-status.is-needed:visible')).to_have_count(2)
            expect(page.locator('.meet-table-status.is-complete:visible')).to_have_count(4)
            page.get_by_role('link', name='Team Results', exact=True).click()
            expect(page.locator('.swimmer-card')).to_have_count(summary['swimmers'])
            before = int(page.locator('.detail-header').get_by_text('Results', exact=True).locator('xpath=following-sibling::*').inner_text())
            page.get_by_role('link', name='Meets', exact=True).click()
            row = page.locator('.meet-table tbody tr', has_text=sample['name'])
            row.get_by_role('button', name='Upload results').click()
            expect(page.locator('#demo-import')).to_contain_text(sample['filename'])
            page.get_by_role('button', name='Upload sample file').click()
            expect(page.locator('#demo-import')).to_contain_text(f"{sample['results']}results in the file")
            page.get_by_role('button', name='Add results').click()
            expect(page.locator('#demo-import')).to_contain_text(f"{sample['bests']}personal bests set")
            expect(row.locator('.meet-table-status.is-complete')).to_be_visible()
            expect(page.locator('.meet-table-status.is-needed:visible')).to_have_count(1)
            page.get_by_role('link', name='Open Individual Times').click()
            expect(page.locator('.results-desktop-table tbody')).to_contain_text(sample['name'])
            after = int(page.locator('.detail-header').get_by_text('Results', exact=True).locator('xpath=following-sibling::*').inner_text())
            assert after > before
            page.get_by_role('link', name='Group Times', exact=True).click()
            page.locator('.sheet-age-filter label', has=page.locator('input[value="13"]')).click()
            expect(page.locator('.sheet-table tbody')).to_contain_text(sample['name'])
            page.locator('.sheet-keyboard-hint').get_by_role('button', name='Dismiss', exact=True).click()
            assert page.evaluate("localStorage.getItem('swimresults.demo.sheetKeyboardHintDismissed')") == '1'
            assert page.evaluate("localStorage.getItem('swimresults.sheetKeyboardHintDismissed')") == 'real-hint'
            single = page.locator('.sheet-table tbody tr').count()
            page.locator('.sheet-age-filter label', has=page.locator('input[value="14"]')).click()
            expect(page.locator('.sheet-table tbody tr')).not_to_have_count(single)
            assert page.locator('.sheet-table tbody tr').count() > single
            page.get_by_role('link', name='Individual Times', exact=True).click()
            page.get_by_role('button', name='Analyze', exact=True).click()
            expect(page.locator('.analysis-pane svg')).to_be_visible()
            page.locator('.analysis-pane').get_by_role('button', name='Close', exact=True).click()
            page.go_back()
            expect(page.locator('.sheet-root')).to_be_visible()
            page.get_by_role('button', name='Reset demo').click()
            page.get_by_role('link', name='Meets', exact=True).click()
            expect(page.locator('.meet-table-status.is-needed:visible')).to_have_count(2)
            assert page.evaluate('window.demoDocumentSentinel') is True
            assert document_requests == [request for request in requests if request[1] == 'document']
            assert all('/club/' not in request[2] and '/api/' not in request[2] for request in requests)
            assert page.context.cookies() == cookie_before
            assert page.evaluate("localStorage.getItem('swimresults.sheetKeyboardHintDismissed')") == 'real-hint'
            assert page.evaluate("localStorage.getItem('swimresults.meetFilters:/club/fmc')") == 'real-meets'
            assert page.evaluate("localStorage.getItem('swimresults.sheetSelections:/club/fmc')") == 'real-sheet'
            page.get_by_role('link', name='Back to home', exact=True).click()
            expect(page.locator('#homepage-title')).to_be_visible()
            page.go_back()
            expect(page.locator('.meet-table')).to_be_visible()
            page.go_forward()
            expect(page.locator('#homepage-title')).to_be_visible()
            page.get_by_role('link', name='Sign in', exact=True).click()
            expect(page.get_by_label('Password', exact=True)).to_be_visible()
            assert urlsplit(page.url).path == '/login'
            page.go_back()
            expect(page.locator('#homepage-title')).to_be_visible()
            page.go_forward()
            expect(page.get_by_label('Password', exact=True)).to_be_visible()
            for width in (320, 390, 768, 1280):
                page.set_viewport_size({'width': width, 'height': 844})
                page.goto(origin)
                actions = page.locator('.home-buttons a')
                expect(actions).to_have_text(['Sign in', 'Sign up', 'Try the demo'])
                bounds = [actions.nth(index).bounding_box() for index in range(3)]
                assert all(bound['height'] >= 44 for bound in bounds)
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                assert bounds[1]['y'] == bounds[2]['y']
                if width <= 390:
                    assert bounds[0]['y'] + bounds[0]['height'] <= bounds[1]['y']
                    assert bounds[0]['width'] > bounds[1]['width']
                else:
                    assert bounds[0]['y'] == bounds[1]['y']
                expect(page.get_by_role('link', name='Sign in', exact=True)).to_be_in_viewport()
                expect(page.get_by_role('link', name='Sign up', exact=True)).to_be_in_viewport()
                expect(page.get_by_role('link', name='Try the demo', exact=True)).to_be_in_viewport()
                page.screenshot(path=str(tmp_path / f'homepage-{width}.png'))
            page.set_viewport_size({'width': 390, 'height': 844})
            page.goto(origin)
            expect(page.get_by_role('link', name='Sign in', exact=True)).to_be_in_viewport()
            expect(page.get_by_role('link', name='Sign up', exact=True)).to_be_in_viewport()
            expect(page.locator('.home-tour')).not_to_be_in_viewport()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.get_by_role('link', name='How it works').click()
            page.get_by_role('tab', name='Plan the meet').focus()
            page.keyboard.press('End')
            expect(page.get_by_role('tab', name='Progress')).to_be_focused()
            page.keyboard.press('Home')
            expect(page.get_by_role('tab', name='Plan the meet')).to_be_focused()
            page.get_by_role('link', name='Try the demo', exact=True).click()
            expect(page.locator('.meet-table-status.is-needed:visible')).to_have_count(2)
            page.get_by_role('button', name='Open navigation', exact=True).click()
            page.locator('.mobile-drawer').get_by_role('link', name='Home', exact=True).click()
            expect(page.locator('#homepage-title')).to_be_visible()
            page.goto(origin + '/demo/?view=group')
            expect(page.locator('.sheet-root')).to_be_visible()
            page.get_by_role('link', name='Back to home', exact=True).click()
            expect(page.locator('#homepage-title')).to_be_visible()
            assert errors == [] and violations == []
    finally:
        server.shutdown()
        thread.join(timeout=5)
        server.server_close()


def test_group_times_inline_entries_keep_results_and_save_two_meets():
    from swimresults.meets.repository import create_planned_meet
    from swimresults.meets.service import validate_meet_form

    meet_ids = []

    def add_meets(fixture):
        with connect_test_db(fixture.db_path) as connection:
            connection.row_factory = sqlite3.Row
            for name in ('Spring Classic', 'Regional Finals'):
                meet_ids.append(create_planned_meet(connection, validate_meet_form(
                    {'name': name, 'start_date': '2026-03-22', 'course': 'Y'},
                    timestamp='2026-03-01', actor='test')))

    with browser_app(include_linked_meet=True, fixture_hook=add_meets) as (base, _), browser_pages() as browser:
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        errors, writes = [], []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.on('request', lambda req: writes.append(req.post_data_json) if req.url.endswith('/meets/entries') else None)
        page.add_init_script("window.violations=[]; addEventListener('securitypolicyviolation', e=>violations.push(e.violatedDirective))")
        login(page, base)
        page.goto(f'{base}/team-results/group-sheet?season=29:Y&gender=F&age_group=15-16')
        expect(page.locator('.sheet-meet-row').filter(has_text='52.10')).to_contain_text('52.10')
        page.locator('.sheet-edit-menu summary').click()
        page.get_by_role('button', name='Edit entries').click()
        expect(page.locator('.sheet-entry-row')).to_have_count(6)
        expect(page.locator('.sheet-best-label').first).to_be_visible()
        expect(page.locator('.sheet-meet-row').filter(has_text='52.10')).to_contain_text('52.10')
        expect(page.locator('.sheet-meet-row').filter(has_text='52.10').locator('[role=button]')).to_have_count(0)
        expect(page.locator('.sheet-age-filter input:checked')).to_have_count(1)
        expect(page.locator('.sheet-filters select[x-model=gender]')).to_have_value('F')
        for meet_id in meet_ids:
            cell = page.locator(f'[data-entry-meet-id="{meet_id}"][data-entry-swimmer-id="1"][data-entry-event="50 FR"]')
            cell.click()
            expect(cell).to_have_text('X')
        page.keyboard.press('ArrowRight')
        page.keyboard.press('Space')
        expect(page.get_by_role('searchbox')).to_have_count(0)
        gender = page.locator('.sheet-filters select[x-model=gender]')
        gender.select_option('M')
        expect(page.locator('.sheet-entry-row')).to_have_count(0)
        gender.select_option('F')
        expect(page.locator('.sheet-entry-row .is-entered')).to_have_count(3)
        page.get_by_role('button', name='Save and exit').click()
        expect(page.locator('.sheet-edit-menu summary')).to_be_visible()
        assert len(writes) == 1
        assert [(row['planned_meet_id'], row['event_key']) for row in writes[0]['changes']] == [
            (meet_ids[0], '50 FR'), (meet_ids[1], '50 FR'), (meet_ids[1], '100 FR'),
        ]
        for meet_id, expected in zip(meet_ids, [['50 FR'], ['100 FR', '50 FR']], strict=True):
            sheet = page.request.get(f'{base}/api/v1/meets/{meet_id}/entry-sheet').json()['data']
            assert sheet['entries'] == [{'swimmer_id': 1, 'event_key': key} for key in expected]
        assert errors == [] and page.evaluate('violations') == []
