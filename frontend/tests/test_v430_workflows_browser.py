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
                elif path == '/api/v2/payroll/workers':
                    data={'workers':[{'id':1,'code':'E01','name':'Fixture Collector','role':'MILK_COLLECTOR',
                        'phone':'9000000000','collector_user_id':2,'farmer_id':None,'monthly_salary':'15000',
                        'active':True,'bank':{'configured':True,'masked_account':'••••7890','beneficiary_name':'Fixture Collector','ifsc':'SBIN0000123','payment_mode':'NEFT'}}]}
                elif path == '/api/v3/owner/collectors':
                    data={'collectors':[{'user_id':2,'name':'Fixture Collector','phone':'9000000000','center_id':1,'center_name':'Centre'}]}
                elif path.endswith('/settlement-credits/ANAMAT'):
                    data={'rows':[{'id':1,'code':'1','name':'Farmer 1','available':'88','value':None},{'id':2,'code':'2','name':'Farmer 2','available':'112','value':None}]}
                elif path.endswith('/settlement-credits/REBATE'):
                    data={'rows':[{'id':1,'code':'1','name':'Farmer 1','available':'140','value':None},{'id':2,'code':'2','name':'Farmer 2','available':'61','value':None}]}
                elif path == '/api/customers/1': data={'customer':FARMERS[0],'entries':[],'balance':0}
                elif path == '/api/v2/anamat/1': data={'balance':0}
                elif path == '/api/v2/advances': data=[]
                elif path == '/api/v2/bank/customers/1': data={'configured':True,'masked_account':'••••1234','beneficiary_name':'Farmer 1','ifsc':'SBIN0000123','bank_name':'Bank','branch_name':'Satral','account_type':'CURRENT','payment_mode':'RTGS'}
                elif path == '/api/v3/farmer-profiles/1': data={'id':1,'center_id':1,'milk_category':'COW1','bachat_per_litre':'2','term_interest_rate':None,'cow_ids':[]}
                elif path.endswith('/difference'): data={'rules':[]}
                elif path.endswith('/farmer-register'): data={'rows':FARMERS,'total':len(FARMERS),'next_offset':None}
                elif path.endswith('/centers'): data={'centers':[{'id':1,'name':'Centre'}]}
                elif path.endswith('/centers-summary'): data={'centers':[{'id':1,'name':'Centre','check':0,'ready':0}]}
                elif path.endswith('/owner-summary'): data={'incoming_litres':'12','incoming_amount':'480','outgoing_litres':'0','outgoing_amount':'0','advance_outstanding':'0','month_billed_interest':'0'}
                elif path.endswith('/daily-summary'): data={'total':'12','morning':'5','evening':'7','check':0}
                elif path == '/api/v3/banks/directory':
                    data={'complete':True,'branches':[{'bank_name':'ICICI Bank','branch_name':'Satral','ifsc':'ICIC0123456'}]}
                elif path == '/api/feed/dashboard':
                    data={'total_inventory_value':21600,'low_stock_alerts':[],'products':[{'product_name':'Feed A','product_code':'HIDDEN-123','unit':'BAG','available_quantity':18,'purchase_price':1200,'selling_price':1220}]}
                elif path == '/api/feed/products':
                    data=[{'id':1,'product_name':'Feed A','unit':'BAG','selling_price':1220,'available_quantity':18}]
                elif path.endswith('/term-ledger/feed'):
                    day=query.get('end',['2026-12-20'])[0]
                    data={'rows':[{'item_id':i,'sale_id':i,'farmer_id':1,'code':'1','name':'Farmer 1','date':day,'product':'Feed A','product_id':1,'unit':'BAG','quantity':'1','price':'1220','line_total':'1220','editable':i!=2,'voided':False} for i in range(1,13)],'next_offset':None}
                elif path == '/api/rate-charts/current':
                    data={'chart':{'id':1,'name':'Fixture chart','status':'ACTIVE','milk_type':query.get('milk_type',['cow'])[0],
                        'effective_from':'2026-12-04','match_policy':'EXACT_MATCH','chart_type':'FAT_SNF_MATRIX','version':1,
                        'entries':[{'fat_value':f/10,'snf_value':sn/10,'rate':round(28+(f-20)*.5+(sn-70)*.3,2)} for f in range(20,51) for sn in range(70,91)]}}
                elif path=='/api/v2/billing/history': data=[]
                elif path=='/api/v2/finance/platform-fees/pending': data={'dairy_pricing':[],'farmer_overrides':[]}
                elif path=='/api/v2/billing/preview':
                    data={'status':'DRAFT','unreconciled_v3_count':2,'totals':{'total_earnings':1000,'total_deductions':100,'payable':900},
                          'bills':[{'customer_id':f['id'],'code':f['code'],'name':f['name'],'center_name':'Centre','total_earnings':250,'total_deductions':25,'payable':225} for f in FARMERS]}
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
        page.locator('.v449-milk-box.incoming strong').wait_for()
        def term():
            page.evaluate("""() => {
                const previous=new Date(dairyDay()+'T12:00:00Z');previous.setUTCDate(previous.getUTCDate()-2);
                const day=previous.toISOString().slice(0,10),period=termFor(day);
                state.workflowStage='TERM';state.ledgerStart=period.start;state.ledgerEnd=period.end;
                termUI.mode='day';termUI.day=day;termUI.shift='morning';return go('check');
            }""")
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
        # v438: keyboard-height entry retains all inputs and the Save control.
        page.set_viewport_size({'width':360,'height':430})
        page.locator('#quickRoll').fill('1')
        page.locator('#quickRoll').press('Enter')
        assert page.locator('#quickLitres').evaluate('(e)=>e === document.activeElement')
        assert page.locator('#quickMilkForm [type=submit]').bounding_box()['y'] + page.locator('#quickMilkForm [type=submit]').bounding_box()['height'] < 430
        page.set_viewport_size({'width':360,'height':800})
        # Render actual register with synthetic rows, including a mixed shift.
        page.evaluate("""() => {
            const day=state.entryDay;
            const rows=Array.from({length:12},(_,i)=>({id:100+i,farmer_id:i+1,code:String(i+1),name:'Farmer '+(i+1),center_id:1,center_name:'Centre',date:day,shift:'morning',litres:10,fat:4,snf:8.5,rate:40,amount:400,version:1,editable:true,stage:'CHECK'}));
            state.page='check'; state.workflowStage='CHECK'; renderChecking({rows,total_pending:12,next_cursor:null},false);
        }""")
        assert page.locator('.review-register .workflow-table thead').is_visible()
        assert page.locator('[data-workflow-row]').first.evaluate('(e)=>getComputedStyle(e).display') == 'table-row'
        assert page.locator('[data-review-label]').first.evaluate("(e)=>getComputedStyle(e,'::before').content") == 'none'
        assert page.locator('#reviewContext').is_visible()
        assert not page.locator('.review-context-row').first.is_visible()
        assert page.locator('[data-workflow-row]').nth(7).bounding_box()['y'] < 800
        page.locator('[data-action=reviewDetails]').first.click()
        assert 'Rate / litre' in page.locator('#dialog').inner_text()
        page.locator('#dialog [data-action=close]').click()
        page.evaluate("state.workflowRows[1].shift='evening';renderChecking({rows:state.workflowRows,total_pending:12,next_cursor:null},false)")
        assert not page.locator('#reviewContext').is_visible()
        assert page.locator('.review-context-row').nth(1).is_visible()
        width_check()
        term(); width_check()
        key=page.locator('#compactTermRows [data-term-key]').first.get_attribute('data-term-key')
        row=page.locator(f'[data-term-key="{key}"]')
        assert page.locator('#compactTermRows [data-term-key]').count()==4
        row.locator('[data-term-field=litres]').fill('10')
        row.locator('[data-term-field=fat]').fill('3.5')
        row.locator('[data-term-field=snf]').fill('8.5')
        page.wait_for_function("async()=> (await DairyAIOwnerOffline.draftList(ownerOfflineScope())).length===1")
        page.locator('#termEditDone').click()
        page.locator('[data-term-shift=evening]').click()
        assert page.locator('#compactTermRows [data-term-key]').count()==4
        assert page.locator('#compactTermRows [data-term-key]').first.get_attribute('data-term-key')!=key
        evening=page.locator('#compactTermRows [data-term-key]').first
        evening.locator('[data-term-field=litres]').fill('5')
        evening.locator('[data-term-field=fat]').fill('3.5')
        evening.locator('[data-term-field=snf]').fill('8.5')
        page.wait_for_function("async()=> (await DairyAIOwnerOffline.draftList(ownerOfflineScope())).length===2")
        page.locator('#termEditDone').click()
        page.locator('[data-term-shift=morning]').click()
        # Date navigation must be independent of shift selection and draft values.
        day=page.locator('#compactTermDay').input_value()
        page.locator('#compactTermNext').click()
        page.wait_for_function("() => !termUI.loading")
        assert page.locator('#compactTermDay').input_value()!=day
        page.locator('#compactTermPrev').click()
        row.locator('[data-term-field=litres]').wait_for()
        assert row.locator('[data-term-field=litres]').input_value()=='10'
        assert '(2)' in page.locator('#compactTermSave').inner_text()
        # Exact roll lookup jumps to the row, leaving the next farmer reachable.
        assert page.locator('#breadcrumb').count()==0
        assert page.locator('#compactTermType').count()==0
        page.locator('#compactTermSearch').fill('Farmer 2')
        assert page.locator('#compactTermRows [data-term-key]').count()==1
        page.locator('#compactTermSearch').fill('2')
        assert page.locator('#compactTermRows [data-term-key]').count()==1
        page.locator('#compactTermSearch').press('Enter')
        assert page.locator('#compactTermRows [data-term-key]').count()==4
        assert page.locator('#compactTermRows input:focus').get_attribute('aria-label')=='2 litres'
        page.locator('#termEditDone').click()
        page.locator('[data-term-mode=farmer]').click()
        row.locator('[data-term-field=litres]').wait_for()
        assert row.locator('[data-term-field=litres]').input_value()=='10'
        page.reload(); page.locator('.v449-milk-box.incoming strong').wait_for(); term()
        assert row.locator('[data-term-field=litres]').input_value()=='10'
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>false})")
        page.locator('#compactTermSave').click()
        page.wait_for_function('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length===2 && (await DairyAIOwnerOffline.draftList(ownerOfflineScope())).length===0')
        assert not requests
        page.evaluate("Object.defineProperty(navigator,'onLine',{configurable:true,get:()=>true})")
        page.evaluate('ownerFlushQueue()')
        assert len(acknowledged)==2
        assert page.evaluate('async()=> (await DairyAIOwnerOffline.queueList(ownerOfflineScope())).length')==0
        page.evaluate("state.workflowStage='CHECK';go('check')")
        page.locator('#checkRows [data-workflow-row]').wait_for(); width_check()
        assert page.locator('#checkRows [data-workflow-row]').count()==2
        assert '2' in page.locator('#reviewCount').inner_text()
        page.evaluate("go('customers')")
        page.locator('#farmerRegisterBody .farmer-register-row').first.wait_for()
        assert page.locator('#farmerRegisterBody .farmer-register-row').first.locator('td').count()==6
        assert page.locator('#farmerRegisterBody .v469-farmer-roll').first.inner_text()=='1'
        assert page.locator('#farmerRegisterBody .v469-farmer-share button').count()==4
        width_check()
        page.locator('#farmerRegisterBody .farmer-register-row').first.click()
        page.locator('[data-farmer-profile]').wait_for()
        page.locator('#feName').fill('Changed Name')
        page.locator('[data-profile-tab="1"]').click()
        page.locator('[data-bank-change-account]').click()
        page.locator('#editBankNumber').fill('000012345678')
        page.locator('#editBankConfirm').fill('000012345678')
        page.locator('[data-bank-add]').click()
        page.locator('#editBankDraftBank').fill('New Bank')
        page.locator('#editBankDraftBranch').fill('New Branch')
        page.locator('#editBankDraftIfsc').fill('ABCD0123456')
        page.locator('[data-bank-cancel-draft]').first.click()
        assert page.locator('#editBankBank').input_value()=='Bank'
        assert page.locator('#editBankBranch').input_value()=='Satral'
        assert page.locator('#editBankNumber').input_value()=='000012345678'
        page.locator('[data-profile-tab="2"]').click()
        assert page.locator('#feBachat').is_visible()
        page.locator('[data-profile-tab="0"]').click()
        assert page.locator('#feName').input_value()=='Changed Name'
        page.locator('[data-profile-tab="1"]').click()
        assert page.locator('#editBankNumber').input_value()=='000012345678'
        width_check()
        page.evaluate("document.querySelector('#dialog').close()")
        page.evaluate("go('anamat')")
        page.locator('.anamat-table').wait_for()
        width_check()
        assert page.locator('.anamat-table input[type=number]').count()==0
        page.locator('#creditAll').check()
        assert '200' in page.locator('#creditTotal').inner_text()
        page.evaluate("go('rebates')")
        page.locator('.rebate-table').wait_for()
        page.locator('#creditCommon').fill('2')
        page.locator('[data-credit-id="1"] input').fill('1')
        assert '262' in page.locator('#creditTotal').inner_text()
        width_check()
        page.evaluate("go('peopleWorkers')")
        page.locator('.worker-directory-row').wait_for()
        assert 'Fixture Collector' in page.locator('.worker-directory-row').inner_text()
        width_check()
        page.locator('.worker-directory-row').click()
        page.locator('.worker-profile').wait_for()
        assert page.locator('.worker-profile [data-action="ownerInviteCollector"]').is_visible()
        page.locator('.worker-profile [data-profile-tab="1"]').click()
        assert page.locator('#workerBankNumber').is_visible()
        assert '7890' in page.locator('#workerSection1').inner_text()
        assert page.locator('#workerCode,#workerRole').count()==0
        page.locator('#workerBankBank').fill('ICICI')
        page.locator('#workerBankBranch').fill('Satral')
        page.locator('#workerBankIfsc').focus()
        page.wait_for_function("document.querySelector('#workerBankIfsc').value==='ICIC0123456'")
        assert page.locator('#workerBankNumber').input_value()==''
        width_check()
        # v440: centre creation has one name field, with no editable internal code.
        page.locator('#dialog [data-action=close]').click()
        page.evaluate("ownerNewCenter()")
        assert page.locator('#ownerCenterName').is_visible()
        assert page.locator('#ownerCenterCode').count()==0
        # v439: compact registers, controls on demand and actual focused inputs.
        page.locator('#dialog [data-action=close]').click()
        page.evaluate("go('rates')")
        page.locator('#studioScroll').wait_for()
        assert not page.locator('#studioName').is_visible()
        assert page.locator('#studioScroll').bounding_box()['y'] < 300
        assert page.locator('#studioScroll [data-studio-rate]').count()==651
        width_check()
        page.locator('.studio-settings summary').click()
        assert page.locator('#studioName').is_visible()
        page.locator('.studio-settings summary').click()
        cell=page.locator('[data-studio-rate][data-row="10"][data-col="10"]')
        cell.focus()
        assert page.locator('#shell').evaluate("(e)=>e.classList.contains('owner-term-edit')")
        page.set_viewport_size({'width':360,'height':610})
        assert page.locator('#termEditContext').is_visible()
        page.set_viewport_size({'width':360,'height':430})
        page.wait_for_function("document.querySelector('#shell').classList.contains('owner-keyboard-edit')")
        page.wait_for_function("document.activeElement.getBoundingClientRect().bottom <= document.querySelector('.studio-savebar').getBoundingClientRect().top+1")
        assert cell.evaluate('(e)=>e===document.activeElement')
        page.set_viewport_size({'width':360,'height':800})
        cell.blur()
        page.evaluate("go('feed')")
        page.locator('#feedQuickRoll').wait_for()
        page.locator('[data-action=feedTab][data-value=history]').click()
        page.locator('#feedLedgerRows [data-feed-id]').first.wait_for()
        assert page.locator('#feedLedgerRows .feed-date-group').count()==0
        assert page.locator('#feedListDay').is_visible()
        assert page.locator('#feedLedgerRows [data-feed-id]').first.locator('td').first.inner_text()=='Farmer 1'
        assert page.locator('#feedLedgerRows [data-feed-id]').first.evaluate('(e)=>getComputedStyle(e).display')=='table-row'
        assert not page.locator('#feedFrom').is_visible()
        width_check()
        page.locator('[data-action=feedSaleDetails]').first.click()
        assert 'Recorded price' in page.locator('#dialog').inner_text()
        page.locator('#dialog [data-action=close]').click()
        page.locator('[data-action=feedTab][data-value=sales]').click()
        page.locator('#feedQuickRoll').wait_for()
        page.locator('#feedQuickRoll').fill('1')
        page.locator('#feedQuickCentre').select_option('1')
        page.locator('#feedQuickProduct').select_option('1')
        page.locator('#feedQuickQty').fill('2')
        assert '2,440' in page.locator('#feedQuickPrice').inner_text()
        page.locator('[data-action="feedTab"][data-value="stock"]').click()
        page.locator('#stockQuickQty').wait_for()
        page.locator('.v456-feed-details summary').first.click()
        page.locator('.feed-stock-register table').wait_for()
        assert page.locator('.feed-stock-register .stats').count()==0
        assert 'HIDDEN-123' not in page.locator('.feed-stock-register').inner_text()
        assert page.locator('#stockQuickQty').bounding_box()['y']<400
        width_check()
        page.evaluate("go('billing')")
        page.locator('.settlement-register tbody tr').first.wait_for()
        assert page.locator('#settlementMonth').count()==0
        assert page.locator('[data-action=finalizeBills]').is_disabled()
        assert page.locator('#settlementColumns').is_hidden()
        page.locator('.settlement-options summary').click()
        page.locator('#settlementColumns').click()
        assert page.locator('.settlement-register').get_attribute('data-columns')=='all'
        page.locator('#settlementExpand').click()
        assert page.locator('#settlementRows').evaluate("(e)=>e.classList.contains('settlement-expanded')")
        page.locator('#settlementExpand').click()
        width_check()
        term()
        page.evaluate("""() => {
            state.customers.push(...Array.from({length:16},(_,i)=>({id:100+i,code:String(100+i),name:'Tall register '+i,center_id:1,milk_category:'COW1'})));
            termUI.mode='day';termUI.day=state.ledgerStart;termUI.shift='morning';termPaintRows();
        }""")
        cell=page.locator('#compactTermRows input[data-term-field=fat]').last
        cell.focus()
        page.set_viewport_size({'width':360,'height':430})
        page.wait_for_function("document.querySelector('#shell').classList.contains('owner-keyboard-edit')")
        page.wait_for_function("document.activeElement.getBoundingClientRect().bottom <= document.querySelector('.compact-term-footer').getBoundingClientRect().top+1")
        assert cell.evaluate('(e)=>e===document.activeElement')
        assert page.locator('#termEditContext').is_visible()
        assert not page.locator('#compactTermSearch').is_visible()
        assert page.locator('#compactTermRows tr:visible').count()==1
        assert page.locator('#compactTermRows tr.term-active-row').count()==1
        page.locator('#termEditPrev').click()
        assert page.locator('#compactTermRows input:focus').get_attribute('data-term-field')=='fat'
        assert page.locator('#compactTermRows tr:visible').count()==1
        page.locator('#termEditDone').click()
        assert not page.locator('#shell').evaluate("(e)=>e.classList.contains('owner-term-edit')")
        cell.blur()
        page.set_viewport_size({'width':360,'height':800})
        page.wait_for_function("!document.querySelector('#shell').classList.contains('owner-keyboard-edit')")
        assert page.locator('#compactTermSearch').is_visible()
        assert not errors, errors
        browser.close()
        print('v440 Chromium checks passed: one-shift term register, local drafts, queue and acknowledgement, compact farmer and employee profiles, Anamat and rebate')


if __name__=='__main__':
    main()
