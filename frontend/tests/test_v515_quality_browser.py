"""Actual Chromium acceptance. API fixtures only: no real farmer messages.
Run: CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v515_quality_browser.py
"""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from register_browser_helpers import fill_register
from test_v514_home_browser import fixture


def v515_fixture(route):
    path=urlsplit(route.request.url).path
    if path.endswith('/version'):
        return route.fulfill(json={'release':'515','pwa_release':'515','schema_ready':True})
    return fixture(route)


def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
        for mobile,size in [(True,{'width':390,'height':844}),(False,{'width':1280,'height':900})]:
            context=browser.new_context(viewport=size,has_touch=mobile,is_mobile=mobile,locale='en-GB',service_workers='block')
            page=context.new_page()
            page.route('http://localhost:8765/**',v515_fixture)
            page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');
                localStorage.setItem('dairyai_language','en');
                localStorage.setItem('dairyai-install-choice-v543-owner','later');""")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v514-home-profit').wait_for()
            assert 'Milk margin' in page.locator('.v514-home-profit').inner_text()
            page.locator('.v451-home-card[data-page="milk"]').click()
            menu=page.locator('.v514-milk-menu button')
            menu.first.wait_for()
            assert menu.count()==3
            page.locator('[data-action=milkEntryOpen]').click()
            page.locator('#quickRoll').wait_for()
            date_header=page.locator('.v515-dayline')
            assert date_header.locator('[data-v510-date]').count()==2
            assert date_header.locator('.v515-shift-icon').count()==2
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            roll=page.locator('#quickRoll')
            roll.focus()
            if mobile:
                for key in ['1','2','next']:
                    page.locator('[data-v513-key="'+key+'"]').click()
            else:
                roll.fill('12')
                roll.press('Enter')
            assert 'दिलीप' in page.locator('#quickName').inner_text()
            for field,reading in [('quickLitres','20.0'),('quickFat','3.0'),('quickSnf','5.0')]:
                fill_register(page.locator('#'+field), reading)
            assert page.locator('#quickSnf').get_attribute('aria-invalid')=='true'
            assert page.locator('#quickMilkForm [type=submit]').is_disabled()
            assert page.locator('#quickPrice').is_visible()
            assert 'SNF' in page.locator('#quickPrice').inner_text()
            if mobile:
                assert page.locator('.v513-entry-keypad:not([hidden])').count()==1
            else:
                assert page.locator('.v513-entry-keypad:not([hidden])').count()==0
            output=os.getenv('DAIRYAI_SCREENSHOTS')
            if output:
                Path(output).mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(Path(output)/('v515-invalid-'+('mobile' if mobile else 'laptop')+'.png')))
            fill_register(page.locator('#quickSnf'), '8.5')
            assert page.locator('#quickSnf').get_attribute('aria-invalid')=='false'
            assert page.locator('#quickMilkForm [type=submit]').is_enabled()
            context.close()
        browser.close()
    print('v515 actual mobile and laptop browser acceptance passed')


if __name__=='__main__':
    main()
