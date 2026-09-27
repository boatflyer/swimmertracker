from __future__ import annotations
from tests._submission_helpers import save_meet_form

import os
import re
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
def admin_browser_app():
    fixture = webapp_fixture.WebAppTests(methodName="runTest")
    fixture.setUp()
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


def launch_browser(playwright):
    try:
        return playwright.chromium.launch()
    except PlaywrightError as error:
        pytest.skip(f"Chromium is not installed for Playwright: {error}")


def login(page, base_url: str) -> None:
    origin, club_path = base_url.split("/club/", 1)
    page.goto(f"{origin}/login?next=/club/{club_path}/")
    page.fill('input[name="email"]', "example@example.com")
    page.fill('input[name="password"]', "1234")
    page.click('button[type="submit"]')
    expect(page.locator(".topnav-logout")).to_be_attached()


def test_login_password_toggle_survives_dynamic_navigation_and_csp() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_mobile_navigation_keeps_focus_and_club_context() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_relay_editor_applies_a_custom_lineup() -> None:
    with browser_app(include_relay_results=True, configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_diagnostics_automatically_samples_response_time_without_refresh() -> None:
    with admin_browser_app() as (base_url, email, password), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_home_and_season_setup_are_boxed_and_interactive() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_edit_season_has_large_filtered_preview_and_correction_upload() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_mobile_meet_and_roster_interactions() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_meet_list_workspace_filters_status_and_creation_paths() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_individual_times_filters_entry_gender_and_upload_navigation() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        page.locator('.detail-toolbar select[x-model="resultSeasonKey"]').select_option("29:short")
        meet_trigger = page.locator(".results-meet-trigger")
        meet_trigger.click()
        expect(page.locator(".results-meet-menu")).to_be_visible()
        page.locator(".results-meet-search input").fill("no matching meet")
        expect(page.locator(".results-meet-options label")).to_have_count(0)
        page.locator(".results-meet-search input").fill("spring")
        expect(page.locator(".results-meet-options label")).to_have_count(1)
        expect(page.locator(".results-meet-options label")).to_contain_text("Spring Invite")
        detail_requests = []
        page.on("request", lambda request: detail_requests.append(request.url) if "/api/v1/athletes/1?" in request.url else None)
        page.locator(".results-meet-options input").check()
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
        browser.close()


def test_individual_times_zero_result_swimmer_and_roster_navigation_are_isolated() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_switching_team_result_views_resets_page_filters() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_individual_times_all_seasons_applies_on_first_change() -> None:
    with browser_app(configure_current=True, include_summer_scy=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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

        browser.close()


def test_individual_times_roster_selector_changes_exact_membership() -> None:
    with browser_app(configure_current=True, split_rosters=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/team-results/swimmers")

        roster_select = page.locator('.filters select[name="roster_key"]')
        expect(roster_select).to_have_value("30:short")
        expect(page.locator(".swimmer-card-name")).to_have_text(["Alice Example"])
        roster_select.select_option("29:long")
        expect(page.locator(".swimmer-card-name")).to_have_text(["Browser Swimmer 03"])
        assert "roster_key=29%3Along" in page.url
        browser.close()


def test_roster_page_upload_posts_to_registered_import_route() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_meet_entry_filters_have_layout_and_no_csp_violations() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.add_init_script(
            """
            window.__entryCspViolations = [];
            document.addEventListener('securitypolicyviolation', event => {
              window.__entryCspViolations.push(`${event.violatedDirective}: ${event.blockedURI}`);
            });
            """
        )
        login(page, base_url)
        page.goto(f"{base_url}/team-results/group-sheet?planned_meet_id={planned_meet_id}")

        search = page.locator('.sheet-entry-filters input[type="search"]')
        gender = page.locator(".sheet-entry-filters select")
        expect(search).to_be_visible()
        expect(gender).to_be_visible()
        for control in (search, gender):
            box = control.bounding_box()
            assert box is not None and box["width"] >= 140 and box["height"] >= 36
            assert control.evaluate("element => getComputedStyle(element).borderTopStyle") == "solid"
        search.fill("Browser Swimmer 03")
        expect(page.locator(".sheet-entry-row")).to_have_count(1)
        gender.select_option("F")
        expect(page.locator(".sheet-entry-row")).to_have_count(1)
        assert page.evaluate("window.__entryCspViolations") == []
        browser.close()


def test_successful_meet_edit_clears_edit_intent_but_validation_keeps_it() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/meets/{planned_meet_id}?edit=1")
        dialog = page.locator("#edit-meet-dialog")
        expect(dialog).to_be_visible()
        dialog.locator('input[name="venue"]').fill("Updated Pinpoint Pool")
        dialog.get_by_role("button", name="Save details").click()

        expect(page.get_by_role("status")).to_contain_text("Meet details saved")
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
        browser.close()


def test_group_times_export_is_available_before_generating_a_sheet() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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

        browser.close()


def test_coach_edits_previous_best_and_sees_it_only_in_personal_bests() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_roster_table_filters_continuous_scroll_and_bulk_confirmation() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_mobile_team_results_switch_hides_previous_view() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_filters_accessibility_and_mobile_results_reset_across_cached_views() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_entry_changes_warn_before_cancel_and_return_to_meet_context() -> None:
    with browser_app(configure_current=True) as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f"{base_url}/meets/{planned_meet_id}")
        page.get_by_role("link", name="Mark entries").click()
        expect(page.locator(".sheet-entry-return")).to_contain_text("Back to Browser Future Meet")
        entry_cell = page.locator(".sheet-entry-cell").first
        entry_cell.click()

        page.once("dialog", lambda dialog: dialog.dismiss())
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.locator(".sheet-entry-workspace")).to_be_visible()

        page.once("dialog", lambda dialog: dialog.accept())
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(page.get_by_role("heading", name="Browser Future Meet")).to_be_visible()

        page.get_by_role("button", name=re.compile("More actions")).click()
        action_dialog = page.locator("#meet-action-dialog")
        expect(action_dialog).to_have_attribute("aria-labelledby", re.compile(r"app-dialog-title-"))
        first_focusable = action_dialog.locator("button, a[href]").first
        first_focusable.focus()
        page.keyboard.press("Shift+Tab")
        assert action_dialog.evaluate("dialog => dialog.contains(document.activeElement)")
        browser.close()


def test_multi_meet_import_review_navigation_and_leave_confirmation() -> None:
    with browser_app() as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        expect(page.locator('.import-review-form fieldset')).to_have_count(0)
        assert page.locator('.page-back-button').get_attribute('data-confirm-leave')
        assert not page.evaluate('window.__importCspViolations')
        assert not errors
        browser.close()


def test_sequential_review_preserves_choices_and_recovers_stale_revision() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        expect(page.locator('.import-preview').first.locator('[data-source-key]')).to_have_value('create')
        page.get_by_role('button', name='Add only this meet').click()
        expect(page.locator('.import-preview[data-review-index="1"]')).to_be_visible()
        page.wait_for_function('''async url => {
            const response = await fetch(url);
            return (await response.json()).data.status === 'completed';
        }''', arg=f'{base_url}/api/v1/meet-results/submissions/{first_id}', timeout=20000)
        page.get_by_role('button', name='Add only this meet').click()
        alert = page.locator('[x-ref="reviewError"]')
        expect(alert).to_contain_text('Swimmer information changed')
        expect(alert).to_be_in_viewport()
        expect(page.locator('.import-preview[data-review-index="1"] [data-source-key]')).to_have_value('create')
        page.get_by_role('button', name='Add only this meet').click()
        expect(page.locator('.import-upload-form')).to_be_visible(timeout=20000)
        assert not errors
        browser.close()


def test_group_times_multi_age_entry_editing_and_export() -> None:
    with browser_app() as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        page.locator('.meet-picker-dialog input[type="search"]').fill("future")
        expect(page.locator(".meet-picker-options button")).to_have_count(1)
        page.locator(".meet-picker-options button").filter(has_text="Browser Future Meet").click()
        page.get_by_role("button", name="Start editing").click()
        expect(page.locator(".sheet-entry-title")).to_contain_text("Browser Future Meet")
        expect(page.locator(".sheet-entry-edit-banner")).to_contain_text("swimmers")
        assert "/spreadsheet" in page.url
        assert page.locator(".meet-sheet-selector").count() == 0
        assert page.locator(".sheet-fixed-handle").count() == 0
        expect(page.locator(".sheet-results-workspace")).not_to_be_visible()
        expect(page.locator(".sheet-standards-band")).not_to_be_visible()
        expect(page.locator(".cell-inspector")).not_to_be_visible()
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        page.locator(".sheet-entry-filters select").select_option("M")
        page.locator('.sheet-entry-age-filter label:has(input[value="12"]) span').click()
        expect(page.locator(".sheet-entry-row")).to_have_count(2)
        assert page.locator(".sheet-entry-table thead th").count() == page.locator(".sheet-entry-cell").count() // 2 + 1

        entry_cell = page.locator(".sheet-entry-cell").first
        entry_cell.click()
        expect(entry_cell).to_have_text("X")
        page.locator(".sheet-entry-wrap").focus()
        page.keyboard.press("Space")
        expect(entry_cell).to_have_text("")
        page.keyboard.press("Enter")
        expect(entry_cell).to_have_text("X")

        page.locator(".export-menu summary").click()
        expect(page.locator(".export-menu .split-menu-panel")).to_be_visible()
        expect(page.locator(".export-menu form").nth(0)).to_be_visible()
        page.locator(".export-menu summary").click()
        page.get_by_role("button", name="Save and exit").click()
        expect(page.locator(".sheet-edit-menu summary")).to_be_visible()

        results_requests = []
        page.on("request", lambda request: results_requests.append(request.url) if "/api/v1/reports/group-times?" in request.url else None)
        page.goto(f"{base_url}/spreadsheet?planned_meet_id={planned_meet_id}")
        expect(page.locator(".sheet-entry-title")).to_contain_text("Browser Future Meet")
        expect(page.locator(".sheet-entry-row")).to_have_count(2)
        assert results_requests == []
        page.get_by_role("button", name="Cancel", exact=True).click()

        page.evaluate("window.localStorage.clear()")
        page.goto(f"{base_url}/spreadsheet?planned_meet_id={planned_meet_id}")
        expect(page.locator(".sheet-entry-title")).to_contain_text("Browser Future Meet")
        expect(page.locator(".sheet-entry-row")).to_have_count(41)
        page.locator(".export-menu summary").click()
        export_box = page.locator(".export-menu .split-menu-panel").bounding_box()
        assert export_box is not None
        assert export_box["x"] >= 0
        assert export_box["x"] + export_box["width"] <= 390
        page.locator(".sheet-panel").click(position={"x": 2, "y": 2})
        expect(page.locator(".export-menu")).not_to_have_attribute("open", "")
        page.get_by_role("button", name="Cancel", exact=True).click()
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
        browser.close()


def test_group_times_inspector_layout_colors_and_mobile_dismissal() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_group_times_clearing_required_filter_aborts_stale_results() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        page.locator('.sheet-filters select').nth(1).select_option("")
        page.wait_for_timeout(600)
        expect(page.locator(".sheet-meet-row")).to_have_count(0)
        expect(page.get_by_role("heading", name="Choose a group")).to_be_visible()
        browser.close()


def test_group_times_large_grid_virtualizes_and_keeps_keyboard_rows_reachable() -> None:
    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_analysis_uses_populated_swimmer_query_and_renders_chart_and_goal() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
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
        goal = str(data["history"]["swims"][0]["time_seconds"])
        pane.get_by_label("Goal time").fill(goal)
        expect(pane.locator(".analysis-goal-line")).to_have_count(1)
        component = page.locator('[x-data="analysisPanel"]')
        assert component.evaluate("node => Alpine.$data(node).payload.swims[0].is_pb") is True
        pane.get_by_role("button", name="Close", exact=True).click()
        expect(pane).not_to_be_visible()
        browser.close()


def test_25_file_review_returns_after_meet_deletion() -> None:
    from uuid import uuid4

    with browser_app() as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


@pytest.mark.parametrize("width", [1280, 390])
def test_individual_local_search_preserves_selection_and_row_insights(width) -> None:
    with browser_app(configure_current=True, include_summer_scy=True, include_insight_results=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_individual_replacement_requests_and_closed_detail_ignore_late_responses() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_first_dynamic_selected_swimmer_loads_once_and_history_reuses_scope() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_closing_detail_during_first_dynamic_initialization_stays_closed() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.goto(f'{base_url}/team-results/group-sheet')
        expect(page.locator('.sheet-root')).to_be_visible()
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
        browser.close()


def test_initial_standards_response_cannot_reset_early_scope_choices() -> None:
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 1280, "height": 900})
        login(page, base_url)
        page.add_init_script("""const originalFetch = window.fetch;
          window.fetch = async (...args) => {
            const response = await originalFetch(...args);
            if (String(args[0]).endsWith('/api/v1/standards')) {
              await new Promise(resolve => { window.releaseStandards = resolve; });
            }
            return response;
          };
        """)
        page.goto(f'{base_url}/team-results/swimmers')
        page.wait_for_function('Boolean(window.releaseStandards)')
        page.locator('.results-age-filter label:has(input[value="10"]) span').click()
        page.locator('.results-age-filter label:has(input[value="12"]) span').click()
        page.evaluate('window.releaseStandards()')
        page.locator('.results-root').evaluate('node => Alpine.$data(node).initialization')
        expect(page.locator('.results-age-filter input:checked')).to_have_count(2)
        page.wait_for_function("!Alpine.$data(document.querySelector('.results-root')).swimmersLoading")
        assert page.locator('.results-root').evaluate("node => Alpine.$data(node).swimmers.every(s => s.current_groups.some(g => ['10', '12'].includes(g)))")
        browser.close()


def test_audit_mobile_group_times_share_scope_and_reference_cache():
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        assert len(standards_requests) == 1
        page.locator('.swimmer-card').filter(has_text='Alice Example').click()
        page.get_by_role('button', name='Analyze', exact=True).click()
        analysis = page.get_by_role('dialog', name='Swimmer analysis')
        expect(analysis).to_be_visible()
        page.keyboard.press('Escape')
        expect(analysis).not_to_be_visible()
        assert errors == [] and page.evaluate('window.auditCsp') == []
        browser.close()


def test_meet_entries_use_full_course_catalog_without_program_editor():
    with browser_app(configure_current=True) as (base_url, meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()


def test_meet_results_context_lists_only_participants_and_hides_general_controls():
    with browser_app(configure_current=True) as (base_url, meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        expect(back).to_have_attribute('href', f'/club/fmc/meets/{meet_id}')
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
        browser.close()


def test_meet_results_context_with_no_participants_is_empty():
    with browser_app(configure_current=True) as (base_url, meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page()
        login(page, base_url)
        page.goto(f'{base_url}/team-results/swimmers?roster_key=29:short&result_season_key=29:short&planned_meet_id={meet_id}&meet_id=999999')
        expect(page.locator('.swimmer-card')).to_have_count(0)
        expect(page.get_by_role('heading', name='No swimmers found')).to_be_visible()
        browser.close()


def test_outdated_open_tab_blocks_api_mutation_before_post():
    with browser_app(configure_current=True) as (base_url, _), sync_playwright() as playwright:
        browser = launch_browser(playwright)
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
        browser.close()
