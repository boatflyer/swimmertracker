"""Capture the homepage tour images from an exported demo, in Chromium with the real CSP."""
from __future__ import annotations

import argparse

from playwright.sync_api import expect, sync_playwright

from swimresults.shared.paths import STATIC_DIR

SHOTS = STATIC_DIR / 'home/shots'


def capture(origin: str) -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(args=['--disable-gpu'])
        page = browser.new_page(viewport={'width': 1280, 'height': 720}, device_scale_factor=2)
        problems = []
        page.on('pageerror', lambda error: problems.append(str(error)))
        page.add_init_script("document.addEventListener('securitypolicyviolation', e => console.error('CSP ' + e.violatedDirective));")
        page.on('console', lambda message: problems.append(message.text) if message.type == 'error' else None)

        def shot(name: str) -> None:
            page.evaluate('document.fonts.ready')
            page.wait_for_timeout(250)
            page.screenshot(path=str(SHOTS / f'{name}.png'))

        page.goto(origin + '/demo/?view=meets')
        expect(page.locator('.meet-table tbody tr:visible').first).to_be_visible()
        shot('meets')
        page.locator('[data-demo-import]').first.click()
        page.get_by_role('button', name='Upload sample file').click()
        expect(page.get_by_role('button', name='Add results')).to_be_visible()
        shot('import')
        page.get_by_role('button', name='Add results').click()
        page.get_by_role('link', name='Open Individual Times').click()
        expect(page.locator('.results-desktop-table tbody tr').first).to_be_visible()
        shot('individual')
        page.get_by_role('button', name='Analyze', exact=True).first.click()
        expect(page.locator('.analysis-pane svg').first).to_be_visible()
        shot('analysis')
        page.goto(origin + '/demo/?view=group')
        page.locator('.sheet-age-filter label', has=page.locator('input[value="13"]')).click()
        page.locator('.sheet-age-filter label', has=page.locator('input[value="14"]')).click()
        expect(page.locator('.sheet-table tbody tr').first).to_be_visible()
        shot('group')
        browser.close()
        assert not problems, problems
    print(f'Captured {len(list(SHOTS.glob("*.png")))} images in {SHOTS}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', required=True, help='Running app origin with SWIMRESULTS_DEMO_DIR configured')
    capture(parser.parse_args().origin.rstrip('/'))
