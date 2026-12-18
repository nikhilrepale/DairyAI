"""Synthetic API, real Chromium + IndexedDB. No deployment or production access."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FARMERS = [{'id': i, 'code': str(i), 'name': f'Farmer {i}', 'center_id': 1,
            'center_name': 'Centre', 'milk_category':'COW1', 'phone':'9000000000',
            'payout_method':'BANK'} for i in range(1,5)]


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH'), args=['--no-sandbox'])
        context = browser.new_context(viewport={'width':360,'height':800}, service_workers='block')
        page = context.new_page()
        acknowledged, requests = {}, []
        errors = []
        page.on('pageerror', lambda err: errors.append(str(err)))
        def route(r):
            url = urlsplit(r.request.url); path=url.path; query=parse_qs(url.query)
            if path.startswith('/api/'):
                data={}
                if path == '/api/auth/me': data={'role':'OWNER','user':{'id':1,'name':'Fixture'},'dairy':{'id':1,'name':'Fixture Dairy'}}
                elif path == '/api/customers': data=FARMERS
                elif path == '/api/customers/1': data={'customer':FARMERS[0],'entries':[],'balance':0}
                elif path == '/api/v2/anamat/1': data={'balance':0}
                elif path == '/api/v2/advances': data=[]
                elif path == '/api/v2/bank/customers/1': data={'configured':True,'masked_account':'••••1234','beneficiary_name':'Farmer 1','ifsc':'SBIN0000123','bank_name':'Bank','payment_mode':'NEFT'}
                elif path == '/api/v3/farmer-profiles/1': data={'id':1,'center_id':1,'milk_category':'COW1','bachat_per_litre':'2','term_interest_rate':None,'cow_ids':[]}
                elif path.endswith('/difference'): data={'rules':[]}
                elif path.endswith('/farmer-register'): data={'rows':FARMERS,'total':len(FARMERS),'next_offset':None}
                elif path.endswith('/centers'): data={'centers':[{'id':1,'name':'Centre'}]}
                elif path.endswith('/centers-summary'): data={'centers':[{'id':1,'name':'Centre','check':0,'ready':0}]}
                elif path.endswith('/daily-summary'): data={'total':'12','morning':'5','evening':'7','check':0}
                elif path == '/api/feed/products': data=[]
                elif path.endswith('/term-ledger/locked'): data={'periods':[]}
                elif path.endswith('/term-ledger/milk'):
                    rows=list(acknowledged.values())
                    rows=[a for a in rows if query['start'][0]<=a['date']<=query['end'][0] and ('farmer_id' not in query or a['farmer_id']==int(query['farmer_id'][0]))]
                    data={'rows':rows,'next_offset':None}
                elif path.endswith('/pending-entries'):
                    data={'rows':list(acknowledged.values()),'total_pending':len(acknowledged),'next_cursor':None}
                elif path.endswith('/pending-days'): data={'days':[]}
                elif path.endswith('/manual/batch'):
                    payload=r.request.post_data_json
                    requests.append(payload)
                    results=[]
                    for item in payload['entries']:
                        key=item['client_request_id']
                        if key not in acknowledged:
                            f=next(f for f in FARMERS if f['id']==item['expected_farmer_id'])
                            acknowledged[key]={'id':len(acknowledged)+1,'version':1,'farmer_id':f['id'],'code':f['code'],'name':f['name'],'center_id':1,'center_name':'Centre','date':item['collection_date'],'shift':item['shift'],'milk_type':item.get('milk_type','cow'),'litres':item['quantity_litres'],'fat':item['fat'],'snf':item['snf'],'rate':40,'amount':400,'editable':True,'stage':'CHECK','state':'CHECK'}
                        results.append({'client_request_id':key,'state':'confirmed','record':acknowledged[key]})
                    data={'results':results,'confirmed':len(results),'needs_review':0}
                r.fulfill(json=data); return
            f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
            if f.is_file(): r.fulfill(path=str(f))
            else: r.fulfill(status=404,body='missing')
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai_token','fixture'); localStorage.setItem('dairyai_language','en');")
        page.goto('http://localhost:8765/owner/')
        page.locator('#daily-total').wait_for()
        def term():
            page.evaluate("state.workflowStage='TERM';go('check')")
            page.locator('#compactTermRows [data-term-key]').first.wait_for()
        def width_check():
            for width in [320,360,390,720,1024,1366]:
                page.set_viewport_size({'width':width,'height':800})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+1'),width
            page.set_viewport_size({'width':360,'height':800})
        page.evaluate("go('milk')")
        page.locator('#quickRoll').wait_for()
        width_check()
        assert page.locator('#quickRoll').bounding_box()['y'] < 350
        term(); width_check()
        key=page.locator('#compactTermRows [data-term-key]').first.get_attribute('data-term-key')
        row=page.locator(f'[data-term-key="{key}"]')
        assert page.locator('#compactTermRows [data-term-key]').count()==4
        row.locator('[data-term-field=litres]').fill('10')
        row.locator('[data-term-field=fat]').fill('3.5')
        row.locator('[data-term-field=snf]').fill('8.5')
        page.wait_for_function("async()=> (await DairyAIOwnerOffline.draftList(ownerOfflineScope())).length===1")
        page.locator('[data-term-mode=farmer]').click()
        row.locator('[data-term-field=litres]').wait_for()
        assert row.locator('[data-term-field=litres]').input_value()=='10'
        page.reload(); page.locator('#daily-total').wait_for(); term()
        assert row.locator('[data-term-field=litres]').input_value()=='10'
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false})")
        page.locator('#compactTermSave').click()
        page.wait_for_function('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length===1 && (await DairyAIOwnerOffline.draftList(ownerOfflineScope())).length===0')
        assert not requests
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>true})")
        page.evaluate('ownerFlushQueue()')
        assert len(acknowledged)==1
        assert page.evaluate('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length')==0
        page.evaluate("state.workflowStage='CHECK';go('check')")
        page.locator('#checkRows [data-workflow-row]').wait_for(); width_check()
        assert page.locator('#checkRows [data-workflow-row]').count()==1
        assert '1' in page.locator('#reviewCount').inner_text()
        page.evaluate("go('customers')")
        page.locator('#ownerFarmerCards .farmer-compact-row').first.wait_for()
        width_check()
        page.locator('#ownerFarmerCards .farmer-compact-row').first.click()
        page.locator('[data-farmer-profile]').wait_for()
        page.locator('#feName').fill('Changed Name')
        page.locator('[data-profile-tab="1"]').click()
        page.locator('#editBankNumber').fill('000012345678')
        page.locator('#editBankConfirm').fill('000012345678')
        page.locator('[data-profile-tab="2"]').click()
        assert page.locator('#feBachat').is_visible()
        page.locator('[data-profile-tab="0"]').click()
        assert page.locator('#feName').input_value()=='Changed Name'
        page.locator('[data-profile-tab="1"]').click()
        assert page.locator('#editBankNumber').input_value()=='000012345678'
        width_check()
        assert not errors, errors
        browser.close()
        print('v430 Chromium checks passed: responsive daily/checking/directory/profile, term draft switching and reload, atomic queue and acknowledgement')


if __name__=='__main__':
    main()
