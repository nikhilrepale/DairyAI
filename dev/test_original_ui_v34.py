"""Local UI smoke test. Requires a running FastAPI server and Playwright Chromium.

Usage:
    python -m pip install playwright
    python -m playwright install chromium
    python dev/test_original_ui_v34.py --base http://127.0.0.1:8000

Uses ONLY ?demo=1 fictional-data mode and does not write financial records.
"""
import argparse
from pathlib import Path
from playwright.sync_api import sync_playwright


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--base', default='http://127.0.0.1:8000')
    parser.add_argument('--out', default='dev/v34_ui_screenshots')
    args = parser.parse_args()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page(viewport={'width': 1440, 'height': 900})
        page.goto(args.base.rstrip('/') + '/ecosystem/entries.html?demo=1', wait_until='domcontentloaded')
        page.locator('#gridRows tr').first.wait_for(timeout=15000)
        page.screenshot(path=str(out / 'owner_milk.png'), full_page=True)
        page.keyboard.press('f')
        assert page.evaluate("document.activeElement.id") == 'search', 'F did not focus farmer search'
        page.locator('#search').blur()
        page.keyboard.press('n')
        page.locator('#quickMilkForm').wait_for(timeout=5000)
        page.screenshot(path=str(out / 'owner_new_entry.png'), full_page=True)
        page.locator('#dialog [data-close]').first.click()
        page.locator('[data-mode=feed]').click()
        page.screenshot(path=str(out / 'owner_feed.png'), full_page=True)
        page.locator('[data-mode=term]').click()
        page.screenshot(path=str(out / 'owner_term.png'), full_page=True)
        print('UI smoke tests passed. Screenshots:', out.resolve())
        browser.close()


if __name__ == '__main__':
    main()
