"""Real Chromium checks of the actual v473 owner UI against synthetic API responses."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]

def main():
    saves=[];requests=[];errors=[]
    annual=[dict(id=1,code='1',name='Test farmer one',available='10.000',value=None),
            dict(id=10,code='10',name='Test farmer ten',available='20.000',value=None),
            dict(id=11,code='11',name='Test farmer eleven',available='15.000',value=None)]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':360,'height':800},service_workers='block')
        page.on('pageerror',lambda e:errors.append(str(e)))
        page.on('dialog',lambda d:d.accept())
        def route(r):
            url=urlsplit(r.request.url);p=url.path;q=parse_qs(url.query)
            if not p.startswith('/api/'):
                path=ROOT/('index.html' if p in ('/','/owner/') else p.lstrip('/'))
                return r.fulfill(path=str(path)) if path.is_file() else r.fulfill(status=404,body='missing')
            data={}
            if p=='/api/auth/me':
                data={'role':'OWNER','user':{'id':1,'name':'Test'},'dairy':{'id':1,'name':'Synthetic'}}
            elif p.endswith('/owner-summary'):
                data={'incoming_litres':20,'incoming_amount':855,'outgoing_litres':20,'outgoing_amount':1000,
                    'milk_margin':145,'advance_outstanding':0,'month_billed_interest':0,'feed_sales_amount':0,
                    'feed_sales_quantities':[],'pending_review_count':0,'low_stock_count':0}
            elif p.endswith('/reports'):
                requests.append(q)
                data=dict(milk_purchase='855',milk_cost='867.50',milk_revenue='1000',milk_margin='145',
                    feed_margin='0',expenses='20',annual_bonus='0',scheduled_bonus='12.50',difference='0',
                    complete=True,incomplete_milk_days=0,estimated_surplus='112.50',daily=[dict(date=q['start'][0],
                    milk_purchase='855',milk_revenue='1000',milk_margin='145',annual_bonus='0',
                    scheduled_bonus='12.50',estimated_surplus='112.50',pending_prices=0)])
            elif p.endswith('/settlement-credits/REBATE'):
                if r.request.method=='POST':
                    saves.append(r.request.post_data_json);data={'saved':True}
                else:data={'rows':annual}
            elif p.endswith('/settlement-credits/BAKSHIS'):
                data={'rows':[]}
            elif p.endswith('/bakshis-policy'):
                data={'effective_from':'2026-12-24','per_litre':'1.5','chart_basis':'BASE'}
            elif p.endswith('/billing/history'):data=[]
            elif p.endswith('/billing/preview'):
                data={'status':'PREVIEW','totals':{},'bills':[],'settlement_issues':[]}
            elif p.endswith('/centers'):data={'centers':[]}
            r.fulfill(json=data)
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        page.goto('http://localhost:8765/owner/')
        page.locator('.v451-home-grid').wait_for()
        before=page.evaluate('[state.start,state.end]')
        assert page.locator('[data-action=businessToday]').count()==0
        page.evaluate("go('reports')")
        page.locator('.v473-daily-list article').wait_for()
        assert requests[-1]['start']==[before[0]] and requests[-1]['end']==[before[1]]
        assert page.evaluate('[state.start,state.end]')==before
        assert '112.50' in page.locator('.v473-daily-list article strong').inner_text()
        def width_check():
            for w in (320,360,390,720,1440):
                page.set_viewport_size({'width':w,'height':800})
                assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),w
            page.set_viewport_size({'width':360,'height':800})
        width_check()
        if os.environ.get('V473_SCREENSHOTS'):page.screenshot(path='/tmp/v473-report.png')
        page.evaluate("go('rebates')")
        page.locator('#creditCommon').wait_for()
        assert page.locator('#creditSave').is_disabled()
        page.locator('#creditCommon').fill('1.25')
        page.locator('[data-credit-id="10"] input').fill('0')
        page.locator('#creditSearch').fill('1')
        assert page.locator('[data-credit-id]:visible').count()==1
        page.locator('#creditSearch').fill('')
        assert page.locator('[data-credit-id]:visible').count()==3
        assert '31.25' in page.locator('#creditTotal').inner_text()
        assert not page.locator('#v472BonusRelease').is_visible()
        width_check()
        if os.environ.get('V473_SCREENSHOTS'):page.screenshot(path='/tmp/v473-rebate.png')
        page.locator('#creditSave').click()
        page.wait_for_function("state.page==='billing'")
        assert saves and [(x['farmer_id'],x['value'],x['expected_litres']) for x in saves[-1]['rows']]==[
            (1,'1.25','10.000'),(11,'1.25','15.000')]
        assert not errors,errors
        browser.close()
        print('v473 dashboard, isolated report dates, responsive daily report, annual rates, exact roll, zero skip and snapshot payload passed.')
if __name__=='__main__':main()
