"""Run with CHROMIUM_PATH=/usr/bin/chromium python frontend/tests/test_owner_v409_browser.py.
Synthetic API, real Chromium IndexedDB; no production requests or writes.
"""
import json
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None, args=['--no-sandbox'])
        context = browser.new_context(viewport={'width': 360, 'height': 800}, service_workers='block')
        page = context.new_page()
        writes = []
        def route(r):
            from urllib.parse import urlsplit
            path = urlsplit(r.request.url).path
            if path.startswith('/api/'):
                data = {}
                if path == '/api/auth/me': data = {'role':'OWNER','user':{'id':1,'name':'Test'},'dairy':{'id':1,'name':'Test Dairy'}}
                elif path == '/api/customers': data = [{'id':1,'code':'1','name':'Test Farmer','center_id':1}]
                elif path.endswith('/centers'): data = {'centers':[{'id':1,'name':'Centre'}]}
                elif path.endswith('/centers-summary'): data = {'centers':[{'id':1,'name':'Centre','check':0,'ready':0}]}
                elif path.endswith('/owner-summary'): data={'incoming_litres':'12','incoming_amount':'480','outgoing_litres':'0','outgoing_amount':'0','advance_outstanding':'0','month_billed_interest':'0'}
                elif path.endswith('/daily-summary'): data = {'total':'12','morning':'5','evening':'7','check':0}
                elif path == '/api/feed/products': data = [{'id':1,'product_name':'Feed','unit':'BAG','selling_price':'100'}]
                elif path.endswith('/term-ledger/feed'): data = {'rows':[],'next_offset':None}
                elif path.endswith('/manual') or path == '/api/feed/sales' or path == '/api/feed/sales/bulk':
                    writes.append((path,r.request.post_data_json))
                    data = {'id':1} if path.endswith('/manual') else {'sale':{'id':2}} if path.endswith('/sales') else {'sales':[{'id':3}]}
                r.fulfill(json=data); return
            file = ROOT / ('index.html' if path in ('/','/owner/') else path.lstrip('/'))
            if file.is_file(): r.fulfill(path=str(file))
            else: r.fulfill(status=404,body='missing')
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture'); localStorage.setItem('dairyai_language','mr');")
        page.goto('http://localhost:8765/owner/')
        page.locator('.v449-milk-box.incoming strong').wait_for()
        page.wait_for_function("document.querySelector('.v449-milk-box.incoming strong').textContent.includes('12') || document.querySelector('.v449-milk-box.incoming strong').textContent.includes('१२')")
        page.wait_for_function("async()=>!!(await DairyAIOwnerOffline.get(ownerOfflineScope(),'/api/feed/products'))")
        for width in [320,360,390,430,720,1024,1366]:
            page.set_viewport_size({'width':width,'height':800})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'), width
        page.set_viewport_size({'width':360,'height':800})
        assert page.locator('#mobileNav button').count()==3
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false})")
        page.locator('.v449-milk-box.incoming').click()
        page.locator('#quickRoll').wait_for()
        page.locator('#quickRoll').fill('1');page.locator('#quickLitres').fill('12.5')
        page.locator('#quickMilkForm button[type=submit]').click()
        page.wait_for_function('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length===1')
        assert not writes
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>true})")
        page.evaluate('ownerFlushQueue()')
        assert len(writes)==1
        assert page.evaluate('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length')==0
        page.evaluate("ownerDurablePost('/api/feed/sales',{customer_id:1,sale_date:'2026-12-11',idempotency_key:'fixture-feed-1',items:[{product_id:1,quantity:'1'}]})")
        assert len(writes)==2
        assert page.evaluate('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length')==0
        browser.close()
        print('v409 responsive layout, offline milk queue and online feed acknowledgement passed')

if __name__=='__main__': main()
