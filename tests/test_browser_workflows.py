from __future__ import annotations

import threading
import time
from contextlib import contextmanager

import pytest
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

from tests import test_webapp as webapp_fixture
from tests._test_data import connect_test_db


@contextmanager
def browser_app():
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
    connection.commit()
    connection.close()

    app = webapp_fixture.create_app(fixture.db_path)
    client = app.test_client()
    fixture._coach_login(client)
    csrf_token = fixture._csrf_token(client, "/club/fmc/meets")
    create_response = client.post(
        "/club/fmc/meets",
        data={
            "csrf_token": csrf_token,
            "name": "Browser Future Meet",
            "start_date": "2026-09-20",
            "end_date": "2026-09-21",
            "venue": "Browser Aquatic Center",
            "course": "Y",
            "status": "draft",
        },
        follow_redirects=False,
    )
    planned_meet_id = int(create_response.headers["Location"].rsplit("/", 1)[-1])

    server = make_server("127.0.0.1", 0, app, threaded=True)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}/club/fmc", planned_meet_id
    finally:
        server.shutdown()
        thread.join(timeout=5)
        fixture.tearDown()


def launch_browser(playwright):
    try:
        return playwright.chromium.launch()
    except PlaywrightError as error:
        pytest.skip(f"Chromium is not installed for Playwright: {error}")


def login(page, base_url: str) -> None:
    page.goto(f"{base_url}/login")
    page.fill('input[name="email"]', "example@example.com")
    page.fill('input[name="password"]', "1234")
    page.click('button[type="submit"]')
    expect(page.locator(".topnav-logout")).to_be_attached()


def test_mobile_meet_and_roster_interactions() -> None:
    with browser_app() as (base_url, planned_meet_id), sync_playwright() as playwright:
        browser = launch_browser(playwright)
        page = browser.new_page(viewport={"width": 390, "height": 844})
        login(page, base_url)

        page.goto(f"{base_url}/meets")
        page.locator(".split-menu summary").click()
        menu_box = page.locator(".split-menu-panel").bounding_box()
        assert menu_box is not None
        assert menu_box["x"] >= 0
        assert menu_box["x"] + menu_box["width"] <= 390
        page.get_by_role("button", name="Plan manually").click()
        expect(page.locator("#create-meet-dialog")).to_be_visible()
        page.locator("#create-meet-dialog").click(position={"x": 2, "y": 2})
        expect(page.locator("#create-meet-dialog")).not_to_be_visible()

        title_box = page.locator(".meet-card-title-row h3").first.bounding_box()
        menu_box = page.locator(".meet-card-menu").first.bounding_box()
        assert title_box is not None
        assert menu_box is not None
        assert menu_box["x"] > title_box["x"]

        page.goto(f"{base_url}/roster")
        page.locator(".roster-row-profile").first.click()
        expect(page.locator(".profile-dialog")).to_be_visible()
        expect(page.get_by_role("link", name="Open individual times")).to_be_visible()

        page.goto(f"{base_url}/meets/{planned_meet_id}")
        expect(page.get_by_role("heading", name="Meet information")).to_be_visible()
        page.locator(".meet-workspace-actions .split-menu summary").click()
        expect(page.get_by_role("link", name="Manual entry grid")).to_be_visible()
        expect(page.get_by_role("link", name="HY3 file")).to_be_visible()
        page.locator(".meet-information-panel").click()
        expect(page.get_by_role("link", name="Manual entry grid")).not_to_be_visible()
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
        expect(page.get_by_role("button", name="Edit entries", exact=True)).to_be_visible()
        page.get_by_role("button", name="Edit entries", exact=True).click()
        page.locator(".meet-picker-dialog select").select_option(str(planned_meet_id))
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
        expect(page.locator(".export-menu form").nth(2)).to_be_visible()
        page.locator(".export-menu summary").click()
        page.get_by_role("button", name="Save and exit").click()
        expect(page.get_by_role("button", name="Edit entries", exact=True)).to_be_visible()

        results_requests = []
        page.on("request", lambda request: results_requests.append(request.url) if "/api/spreadsheet?" in request.url else None)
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
        page.locator('.sheet-filters select').nth(0).select_option("29")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        page.locator('.sheet-filters select').nth(2).select_option("Y")
        expect(page.locator(".sheet-meet-row")).to_have_count(1)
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

        page.route("**/api/spreadsheet?*", delay_first_results)
        page.locator('.sheet-filters select').nth(0).select_option("29")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        page.locator('.sheet-filters select').nth(2).select_option("Y")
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
        page.locator('.sheet-filters select').nth(0).select_option("29")
        page.locator('.sheet-filters select').nth(1).select_option("F")
        page.locator('.sheet-age-filter label:has(input[value="15-16"]) span').click()
        page.locator('.sheet-filters select').nth(2).select_option("Y")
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
