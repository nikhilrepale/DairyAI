"""Real collector split-payment controls, isolated API fixtures on both viewports."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_v500_register_browser import FARMERS

ROOT=Path(__file__).resolve().parents[1]

def route(r):
    path=urlsplit(r.request.url).path
    if not path.startswith('/api/'):
        f=ROOT/('ecosystem/collector.html' if path=='/collector/' else path.lstrip('/'))
        return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
    data={}
    if path=='/api/v3/me':data={'role':'COLLECTOR','user_id':2,'dairy_id':1}
    elif path.endswith('/version'):data={'release':'533','pwa_release':'533','schema_ready':True}
    elif path.endswith('/offline/bootstrap'):data={'dairy_id':1,'user_id':2,'center':{'id':1,'name':'Main'},'farmers':FARMERS,'next_cursor':None}
    elif path.endswith('/collector/register'):data={'rows':[],'next_cursor':None}
    elif path.endswith('/shift/progress'):data={'farmers':[],'locked':False}
    elif path.endswith('/collector/feed-products'):data={'products':[dict(id=1,name='Kandi',unit='BAG',price='1220',available='100',sales_count=10)]}
    elif path.endswith('/collector-history'):data={'rows':[],'next_offset':None}
    elif path.endswith('/today-counts'):data={'feed':0,'milk':0}
    elif path.endswith('/baselines') or path.endswith('/day-entries'):data={'rows':[]}
    elif path.endswith('/quantity-warning'):data={'warning':False}
    return r.fulfill(json=data)

if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False,True):
            ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai-install-choice-v463-collector','later');")
            page.goto('http://localhost:8765/collector/')
            page.locator('[data-collector-view=feed]').first.click()
            page.locator('[data-v487-feed-tab=quick]').first.click()
            page.locator('#v525CollectorOpen').click()
            host=page.locator('#v487CollectorFeedQuickForm')
            host.locator('[data-field=roll]').wait_for()
            def fill(field,value):
                e=host.locator('[data-field="'+field+'"]')
                if mobile:
                    e.focus();page.locator('[data-v513-key=clear]').click()
                    for c in value:page.locator('[data-v513-key="'+c+'"]').click()
                else:e.fill(value)
            fill('roll','10')
            assert 'Farmer Ten' in host.locator('.v487-roll-name').inner_text()
            fill('quantity','1')
            host.locator('.v533-payment-modes button').nth(1).click()
            fill('payment_amount','500')
            assert '₹500' in host.locator('[data-v533-payment-result]').inner_text()
            assert '₹720' in host.locator('[data-v533-payment-result]').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            assert not errors,errors
            print('PASS collector', 'mobile' if mobile else 'laptop',flush=True)
            ctx.close()
        browser.close()
