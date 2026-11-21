"""Small browser regression test. Run: python dev/tests/browser_ecosystem_v32.py
Uses a local static server and intercepts fake API responses: never touches customer data.
Requires chromium and playwright. Screenshots are illustrative, not live production data.
"""
from pathlib import Path
from threading import Thread
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
import json
from functools import partial
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/'dev'/'tests'/'screenshots'
OUT.mkdir(parents=True,exist_ok=True)
server=ThreadingHTTPServer(('127.0.0.1',0), partial(SimpleHTTPRequestHandler,directory=str(ROOT/'frontend'/'ecosystem')))
Thread(target=server.serve_forever,daemon=True).start()
BASE=f'http://127.0.0.1:{server.server_port}'

def j(route,data,status=200):
    route.fulfill(status=status,content_type='application/json',body=json.dumps(data,ensure_ascii=False))

def capture(page,name):
    page.screenshot(path=str(OUT/name),full_page=True)

with sync_playwright() as pw:
    browser=pw.chromium.launch(headless=True,args=['--no-sandbox'])
    page=browser.new_page(viewport={'width':430,'height':920},device_scale_factor=1)
    page.goto(BASE+'/collector.html?demo=1')
    page.locator('.rrow input[data-litre]').first.wait_for()
    assert page.get_by_text('गणेश पाटील').count()>0
    page.locator('.rrow input[data-litre]').first.click()
    page.locator('.rrow input[data-litre]').first.fill('8.75')
    page.locator('.rrow input[data-litre]').first.press('ArrowDown')
    assert page.locator('.rrow input[data-litre]').nth(1).evaluate('(e)=>document.activeElement===e')
    page.locator('.rrow input[data-litre]').nth(1).press('ArrowUp')
    assert page.locator('.rrow input[data-litre]').first.evaluate('(e)=>document.activeElement===e')
    capture(page,'collector_mobile.png')
    page.get_by_role('button',name='＋ शेतकरी').click()
    assert page.locator('#regForm').is_visible()
    capture(page,'collector_registration_mobile.png')
    page.close()

    page=browser.new_page(viewport={'width':1440,'height':850},device_scale_factor=1)
    page.goto(BASE+'/owner.html?demo=1')
    page.locator('#qualityRows tr').first.wait_for()
    assert page.locator('#qualityRows tr').count()==4
    page.locator('[data-field=fat]').first.fill('4.2')
    page.locator('[data-field=fat]').first.press('ArrowRight')
    assert page.locator('[data-field=snf]').first.evaluate('(e)=>document.activeElement===e')
    page.locator('[data-field=snf]').first.fill('8.5')
    capture(page,'owner_testing_desktop.png')
    page.get_by_role('button',name='केंद्र व्यवस्थापन').click()
    assert page.locator('#createCenter').is_visible()
    capture(page,'owner_centers_desktop.png')
    page.close()

    # Exercise real-mode API wiring with mocked HTTP responses.
    approved=[]
    page=browser.new_page(viewport={'width':1400,'height':810})
    page.add_init_script("sessionStorage.setItem('dairyai-v3-token','fake-local-test-token')")
    def route_owner(route):
        url=route.request.url
        if '/api/v3/me' in url:return j(route,{'role':'OWNER','name':'Owner'})
        if '/api/v3/centers' in url:return j(route,{'centers':[{'id':1,'code':'MAIN','name':'मुख्य केंद्र'}]})
        if '/api/v3/owner/quality-grid' in url:return j(route,{'rows':[{'id':77,'code':'101','name':'गणेश पाटील','center_id':1,'litres':'8.5','fat':None,'snf':None,'rate':None,'amount':None,'status':'RECEIVED'}],'next_cursor':None})
        if '/quality' in url and route.request.method=='POST':
            approved.append(route.request.post_data_json)
            return j(route,{'id':77,'status':'PRICED','fat':'4.20','snf':'8.50','rate':'38.50','amount':'327.25'})
        return j(route,{'detail':'unmocked '+url},404)
    page.route('**/api/**',route_owner)
    page.goto(BASE+'/owner.html')
    page.locator('[data-field=fat]').fill('4.2')
    page.locator('[data-field=snf]').fill('8.5')
    page.locator('[data-field=snf]').press('Enter')
    page.wait_for_timeout(250)
    assert approved==[{'fat':'4.2','snf':'8.5'}],approved
    assert '₹327.25' in page.locator('#qualityRows').inner_text()
    page.close()

    page=browser.new_page(viewport={'width':430,'height':850})
    page.goto(BASE+'/farmer.html?demo=1')
    page.locator('.farmer-identity').wait_for()
    assert 'Cow ID' in page.locator('.farmer-facts').inner_text()
    assert page.locator('#printStatement').is_visible()
    capture(page,'farmer_mobile.png')
    page.close()
    browser.close()
server.shutdown()
print('Browser checks passed; screenshots in',OUT)
