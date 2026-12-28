"""Real Chromium interaction test with mocked server (no real diary data)."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]


def main():
    rows=[]
    calls=[]
    policy_calls=[]
    policy={'per_litre':'1.5000','chart_basis':'BASE','effective_from':'2026-12-25',
            'next_allowed_from':'2026-12-25','active_rule':None,
            'scheduled_rules':[{'per_litre':'1.5000','chart_basis':'BASE','effective_from':'2026-12-25'}],
            'open_term':{'start':'2026-12-21','end':'2026-12-31','available':True}}
    farmer=dict(id=1,code='1',name='Synthetic farmer',center_id=1,center_name='Centre',
                milk_category='COW1',payout_method='CASH',bachat_per_litre='2',bakshis_rate='0',
                bakshis_mode='DEFERRED',version=1,phone='',cow_ids=[])
    def route(r):
        path=urlsplit(r.request.url).path
        method=r.request.method
        if not path.startswith('/api/'):
            f=ROOT/({'/owner/':'index.html','/collector/':'ecosystem/collector.html'}.get(path,path.lstrip('/')))
            return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='Missing')
        data={}
        if path=='/api/auth/me':
            data=dict(role='OWNER',user=dict(id=1,name='Owner'),dairy=dict(id=1,name='Synthetic dairy'))
        elif path=='/api/v3/me':
            data=dict(role='COLLECTOR',user_id=2,dairy_id=1)
        elif path=='/api/customers':
            data=[farmer]
        elif path.endswith('/centers'):
            data={'centers':[dict(id=1,name='Centre')]}
        elif path.endswith('/owner-summary'):
            approved=[x for x in rows if x['approval_status']=='APPROVED']
            data=dict(incoming_litres='10',incoming_amount='400',incoming_fat='3.75',incoming_snf='8.75',
                outgoing_litres='10' if approved else '0',outgoing_amount='450' if approved else '0',
                outgoing_fat='3.5' if approved else None,outgoing_snf='8.5' if approved else None,
                milk_approval_complete=bool(approved),milk_margin='50' if approved else None,
                pending_sales_count=len(rows)-len(approved),pending_prices=0,pending_review_count=0,
                low_stock_count=0,feed_sales_amount=0,feed_sales_quantities=[],advance_outstanding=0,month_billed_interest=0)
        elif path.endswith('/offline/bootstrap'):
            data=dict(dairy_id=1,user_id=2,center=dict(id=1,name='Centre'),farmers=[farmer],next_cursor=None)
        elif path.endswith('/collector/register'):
            data=dict(rows=[dict(**farmer,status='EMPTY',editable=True)],next_cursor=None)
        elif path.endswith('/shift/progress'):
            data=dict(farmers=[dict(farmer_id=1,code='1',name='Synthetic farmer',entries=[],feed_sales=[])],locked=False)
        elif path.endswith('/baselines') or path.endswith('/quantity-baselines'):
            data={'rows':[]}
        elif path.endswith('/milk-sales/buyers'):
            data={'buyers':['Buyer']}
        elif path.endswith('/milk-sales/preview'):
            data=dict(chart_id=1,rate_per_litre='45',amount='450')
        elif path.endswith('/milk-sales') and method=='POST':
            body=r.request.post_data_json
            calls.append(body)
            data={**body,'id':1,'version':1,'rate_per_litre':'45','amount':'450','chart_id':1,'approval_status':'PENDING','center_id':1}
            rows.append(data)
        elif path.endswith('/milk-sales'):
            data={'rows':rows}
        elif path.endswith('/milk-sales/1/review'):
            assert r.request.post_data_json=={'expected_version':1,'decision':'APPROVED','note':''}
            rows[0].update(approval_status='APPROVED',version=2)
            data=rows[0]
        elif path.endswith('/farmer-register'):
            data={'rows':[farmer],'total':1,'next_offset':None}
        elif path.endswith('/farmer-profiles/1'):
            data=farmer
        elif path.endswith('/difference'):
            data={'rules':[]}
        elif path.endswith('/register-recent'):
            data={'count':0,'litres':'0','priced_count':0,'priced_amount':'0','rows':[]}
        elif path.endswith('/pending-days'):
            data={'days':[]}
        elif path.endswith('/pending-entries'):
            data={'rows':[],'total_pending':0}
        elif path.endswith('/centers-summary'):
            data={'centers':[]}
        elif path.endswith('/term-ledger/locked'):
            data={'periods':[]}
        elif path.endswith('/term-ledger/milk'):
            data={'rows':[],'next_offset':None}
        elif path.endswith('/billing/history'):
            data=[]
        elif '/settlement-credits/' in path:
            data={'rows':[]}
        elif path.endswith('/bakshis-policy') and method=='GET':
            data=policy
        elif path.endswith('/bakshis-policy') and method=='PUT':
            request=r.request.post_data_json
            policy_calls.append(('future',request))
            assert request['effective_from']=='2026-12-26'
            data=policy
        elif path.endswith('/bakshis-policy/apply-open-term'):
            request=r.request.post_data_json
            policy_calls.append(('term',request))
            assert request['per_litre']=='1.5000' and request['chart_basis']=='BASE'
            data=dict(start='2026-12-21',end='2026-12-24',term_end='2026-12-31',rate='1.5000',
                      rows=1,increase='15.00',digest='a'*64,scheduled_dates_changed=[],
                      farmers=[dict(code='1',name='Synthetic farmer',count=1,
                                    held_increase='0.00',increase='15.00')])
            if request.get('expected_digest'):
                assert request['expected_digest']=='a'*64
                policy['active_rule']={'per_litre':'1.5000','chart_basis':'BASE','effective_from':'2026-12-21'}
                data['applied']=True
        elif path.endswith('/version'):
            data={'release':'487','pwa_release':'487'}
        elif path.endswith('/banks/directory'):
            data={'branches':[]}
        elif path=='/api/feed/products':
            data=[]
        r.fulfill(json=data)

    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH') or None,args=['--no-sandbox'])
        errors=[]
        def open(role):
            ctx=browser.new_context(viewport={'width':360,'height':800},service_workers='block')
            page=ctx.new_page()
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.on('dialog',lambda d:d.accept())
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');localStorage.setItem('dairyai-install-choice-v463-collector','later');")
            page.goto('http://localhost:8765/'+role+'/')
            return page
        col=open('collector')
        col.locator('#v498CollectorHome').wait_for()
        col.locator('#v498CollectorHome [data-collector-view=sales-hub]').click()
        col.locator('#v527SalesHub [data-collector-view=sales]').click()
        col.locator('#csBuyer').fill('Buyer')
        col.locator('#csLitres').fill('10')
        col.locator('#csFat').fill('3.5')
        col.locator('#csSnf').fill('8.5')
        col.locator('#csSave').click()
        col.locator('.v482-collector-sale-row').wait_for()
        assert rows[0]['approval_status']=='PENDING' and len(calls)==1
        assert calls[0]['fat']=='3.5' and calls[0]['snf']=='8.5'
        assert col.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        col.locator('#collectorSaleBack').click()
        assert col.locator('#milkPanel').is_visible()

        owner=open('owner')
        owner.locator('.v451-home-grid').wait_for()
        assert owner.locator('.v464-margin strong').inner_text()=='—'
        assert owner.locator('.dai-metric-incoming .v483-quality').inner_text().replace('\n',' ').startswith('FAT 3.75')
        assert owner.locator('[data-action=businessToday]').count()==0
        owner.locator('#view [data-page=milk]').click()
        owner.locator('.v482-milk-landing').wait_for()
        assert owner.locator('.milk-work-tabs [role=tab]').count()==3
        assert owner.locator('#quickMilkForm').count()==0
        owner.locator('[data-action=milkEntryOpen]').click()
        owner.locator('#quickMilkForm').wait_for()
        for key in ['quickLitres','quickFat','quickSnf']:
            el=owner.locator('#'+key)
            assert el.get_attribute('autocomplete')=='off'
            assert el.get_attribute('inputmode')=='decimal'
            assert el.get_attribute('spellcheck')=='false'
        owner.locator('#ownerPageBack').click()
        owner.locator('.v482-milk-landing').wait_for()
        owner.locator('[data-action=openTermLedger]').click()
        owner.locator('#v471HistoryLanding').wait_for()
        owner.locator('#ownerPageBack').click()
        owner.locator('.v482-milk-landing').wait_for()
        owner.locator('#ownerPageBack').click()
        owner.locator('.v451-home-grid').wait_for()
        owner.locator('#view [data-page=milkSales]').click()
        owner.locator('#milkSaleForm').wait_for()
        assert owner.locator('.milk-work-tabs [role=tab]').count()==3
        owner.locator('[data-action=milkSaleCheck]').click()
        owner.locator('[data-sale-review=APPROVED]').click()
        owner.locator('.v482-review-card').wait_for(state='detached')
        assert rows[0]['approval_status']=='APPROVED'
        owner.locator('#ownerPageBack').click()
        owner.locator('#milkSaleForm').wait_for()
        owner.locator('#ownerPageBack').click()
        owner.locator('.v451-home-grid').wait_for()
        owner.wait_for_function("document.querySelector('.v464-margin strong')?.textContent.includes('50.00')")
        assert '3.50' in owner.locator('.dai-metric-outgoing .v483-quality').inner_text()
        assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
        # Real profile UI: exclusive checkbox choices and retained NONE option.
        owner.locator('#mobileNav [data-action=mobileMenu]').click()
        owner.locator('#view [data-page=customers]').click()
        owner.locator('#farmerRegisterBody tr').first.wait_for()
        owner.locator('#farmerRegisterBody [data-action=customerDetail]').first.click()
        owner.locator('#dialog [data-profile-tab="2"]').click()
        daily=owner.locator('[data-bakshis-choice=feBakshis][value=IMMEDIATE]')
        annual=owner.locator('[data-bakshis-choice=feBakshis][value=DEFERRED]')
        assert annual.is_checked() and not daily.is_checked()
        assert daily.is_enabled() and annual.is_enabled()
        assert owner.locator('.v483-bonus-rate').inner_text()=='Rate not set'
        for width in (320,360,390,412):
            owner.set_viewport_size({'width':width,'height':800})
            assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert owner.locator('.v483-bakshis-choice').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            assert owner.locator('.v472-bakshis-mode').evaluate('e=>Math.abs(e.getBoundingClientRect().width-e.parentElement.getBoundingClientRect().width)<3')
            assert daily.bounding_box()['height']<=24
        owner.set_viewport_size({'width':390,'height':800})
        daily.check();assert not annual.is_checked()
        assert owner.locator('#feBakshis').input_value()=='IMMEDIATE'
        annual.check();assert not daily.is_checked()
        assert owner.locator('#feBakshis').input_value()=='DEFERRED'
        annual.uncheck();assert owner.locator('#feBakshis').input_value()=='NONE'
        # Policy screen: the future rule must not masquerade as an active rule.
        owner.locator('#dialog .dialog-title [data-action=close]').click()
        owner.evaluate("go('rebates')")
        owner.locator('.v485-bakshis-title').wait_for()
        assert owner.locator('.v485-bakshis-status.current strong').inner_text()=='Not active'
        assert '25/12/2026' in owner.locator('.v485-bakshis-status.scheduled').inner_text()
        term=owner.locator('[name=v485BakshisStart][value=TERM]')
        future=owner.locator('[name=v485BakshisStart][value=FUTURE]')
        assert term.is_checked() and owner.locator('#v485BonusNewDate').is_hidden()
        assert owner.locator('#v472BonusSave').inner_text()=='Preview rates'
        for width in (320,360,390,412):
            owner.set_viewport_size({'width':width,'height':800})
            assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert owner.locator('.v485-bakshis-from').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
            assert term.bounding_box()['width']<=24
        owner.set_viewport_size({'width':390,'height':800})
        future.check()
        assert owner.locator('#v485BonusNewDate').is_visible()
        assert owner.locator('#v472BonusFrom').get_attribute('min')=='2026-12-25'
        owner.locator('#v472BonusFrom').fill('2026-12-26')
        owner.locator('#v472BonusSave').click()
        owner.wait_for_function("document.querySelector('.v485-bakshis-title')&&document.querySelector('[name=v485BakshisStart][value=TERM]').checked")
        assert policy_calls==[('future',{'per_litre':'1.5000','chart_basis':'BASE','effective_from':'2026-12-26'})]
        owner.locator('#v472BonusSave').click()
        owner.locator('#v485BonusPreview').wait_for()
        assert '2026-12-21' in owner.locator('#v485BonusPreview').inner_text()
        assert len(policy_calls)==2 and 'expected_digest' not in policy_calls[-1][1]
        owner.locator('#v485BonusApply').click()
        owner.wait_for_function("document.querySelector('.v485-bakshis-status.current')?.textContent.includes('21/12/2026')")
        assert len(policy_calls)==3 and policy_calls[-1][1]['expected_digest']=='a'*64
        assert owner.locator('.v485-bakshis-status.scheduled').count()==0
        owner.evaluate("state.lang='mr'; go('rebates')")
        owner.wait_for_function("document.querySelector('.v485-bakshis-title')?.textContent==='बक्षीस दर'")
        assert 'सध्या लागू असलेली तारीख' in owner.locator('.v485-bakshis-status.current').inner_text()
        assert 'चालू टर्मच्या सुरुवातीपासून' in owner.locator('.v485-bakshis-from').inner_text()
        for width in (320,360,390,412):
            owner.set_viewport_size({'width':width,'height':800})
            assert owner.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            assert owner.locator('.v485-bakshis-from').evaluate('e=>e.scrollWidth<=e.clientWidth+1')
        owner.set_viewport_size({'width':390,'height':800})
        if os.getenv('BAKSHIS_SCREENSHOT'):
            owner.screenshot(path=os.environ['BAKSHIS_SCREENSHOT'],full_page=True)
        assert not errors,errors
        browser.close()
    print('v485 owner/collector browser flow, date settings and open-term confirmation passed')


if __name__=='__main__':
    main()
