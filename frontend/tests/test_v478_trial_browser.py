"""Actual owner UI in Chromium with isolated synthetic API responses."""
import os
from pathlib import Path
from urllib.parse import urlsplit,parse_qs
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def main():
    requests=[];errors=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox'])
        page=browser.new_page(viewport={'width':360,'height':800},service_workers='block',accept_downloads=True)
        page.on('pageerror',lambda err:errors.append(str(err)))
        page.on('dialog',lambda d:d.accept())
        start,end='2026-12-21','2026-12-23'
        def route(r):
            url=urlsplit(r.request.url);path=url.path;q=parse_qs(url.query)
            if not path.startswith('/api/'):
                f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
            data={}
            if path=='/api/auth/me':
                data={'role':'OWNER','user':{'id':1,'name':'Test'},'dairy':{'id':1,'name':'Synthetic dairy'}}
            elif path in ('/api/customers','/api/feed/products') or path.endswith('/billing/history'):data=[]
            elif path.endswith('/centers'):data={'centers':[]}
            elif path.endswith('/owner-summary'):
                data={'incoming_litres':60,'incoming_amount':2520,'outgoing_litres':0,'outgoing_amount':0,
                    'milk_margin':-2520,'advance_outstanding':0,'month_billed_interest':0,'feed_sales_amount':0,
                    'feed_sales_quantities':[],'pending_review_count':0,'low_stock_count':0}
            elif path.endswith('/billing/preview'):
                data={'status':'DRAFT','totals':{'payable':'2520'},'bills':[],'settlement_issues':[]}
            elif path.endswith('/platform-fees/pending'):data={'dairy_pricing':[],'farmer_overrides':[]}
            elif path.endswith('/trial/options'):
                data={'start':start,'end':end,'bonus_per_litre':'1.50','chart_basis':'BASE','farmers':[
                     {'id':1,'code':'1','name':'Test farmer one','center':'Centre','category':'COW1','saved_anamat':'0','saved_bakshis':'KEEP','saved_difference':'0'},
                     {'id':10,'code':'10','name':'Test farmer ten','center':'Centre','category':'COW2','saved_anamat':'0','saved_bakshis':'KEEP','saved_difference':'0'}]}
            elif path.endswith('/billing/trial'):
                requests.append((q.get('format',['json'])[0],r.request.post_data_json))
                if q.get('format')==['pdf']:return r.fulfill(status=200,content_type='application/pdf',body=b'%PDF-1.4 TEST')
                if q.get('format')==['xlsx']:return r.fulfill(status=200,content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',body=b'PK TEST')
                data={'status':'TRIAL','start':start,'end':end,'digest':'a'*64,'can_export':True,'pending_count':0,'issues':[],
                      'totals':{'milk_amount':'2565','anamat_amount':'60','difference_amount':'15','payable':'2520'},
                      'bills':[{'code':'1','name':'Test farmer one','litres':'30','milk_amount':'1260','trial_milk_price_change':'0','anamat_amount':'60','difference_amount':'15','payable':'1215'},
                               {'code':'10','name':'Test farmer ten','litres':'30','milk_amount':'1305','trial_milk_price_change':'45','trial_original_milk_amount':'1260','anamat_amount':'0','difference_amount':'0','payable':'1305'}]}
            elif r.request.method!='GET':raise AssertionError('Unexpected mutated '+path)
            r.fulfill(json=data)
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        page.clock.set_fixed_time(__import__('datetime').datetime(2026,12,23,12))
        page.goto('http://localhost:8765/owner/')
        page.locator('.v451-home-grid').wait_for(timeout=15000)
        page.evaluate("go('billing')")
        page.locator('#openTrialBilling').click()
        page.locator('#trialFarmers article').first.wait_for()
        page.locator('#trialSearch').fill('1')
        assert page.locator('#trialFarmers article:visible').count()==1
        page.locator('#trialSearch').fill('')
        page.locator('#trialGroups').click()
        page.locator('[data-trial-farmer="1"] [data-difference]').fill('0.50')
        for w in (320,360,390,720,1440):
            page.set_viewport_size({'width':w,'height':800})
            assert page.locator('.trial-billing').evaluate('(e)=>e.scrollWidth<=e.clientWidth+1'),w
        page.set_viewport_size({'width':360,'height':800})
        page.locator('#trialGenerate').click()
        page.locator('#trialPDF').wait_for()
        assert requests[0][1]['rows']==[
            {'farmer_id':1,'bakshis_mode':'DEFERRED','anamat_per_litre':'2','difference_per_litre':'0.50'},
            {'farmer_id':10,'bakshis_mode':'IMMEDIATE','anamat_per_litre':'0','difference_per_litre':None}]
        for button,fmt in [('#trialPDF','pdf'),('#trialExcel','xlsx')]:
            with page.expect_download() as dl:page.locator(button).click()
            assert dl.value.suggested_filename.endswith('.'+fmt)
            assert requests[-1][1]['expected_digest']=='a'*64
        page.locator('#trialBonus').fill('2')
        assert not page.locator('#trialPDF').count()
        page.locator('#dialog [data-action=close]').click()
        assert page.evaluate('[state.start,state.end]')==[start,'2026-12-31']
        assert not errors,errors
        browser.close()
    print('v478 owner mobile: isolated settings, exact roll, old categories, responsive layout, preview/PDF/Excel and invalidation passed.')
if __name__=='__main__':main()
