"""Native Chromium IndexedDB upgrade + owner billing UI; API responses are isolated fixtures."""
import datetime
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
START, END = '2026-12-21', '2026-12-23'
DRAFT = dict(key='10|2026-12-22|morning|cow', id='draft-10', farmer_id=10,
             center_id=4, roll='1', date='2026-12-22', shift='morning',
             milk_type='cow', litres='10', fat='', snf='')
OP = dict(id='old-ack', path='/api/v3/owner/workflow/manual', at=1, body=dict(
    expected_farmer_id=9, center_id=3, roll='1', collection_date='2026-12-12',
    shift='morning', milk_type='cow', quantity_litres='10', fat='3.5', snf='8.5',
    client_request_id='old-ack'))

def main():
    previous = os.environ['DAIRYAI_PREVIOUS_FRONTENDS'].split(os.pathsep)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or '/usr/bin/chromium',
                                     args=['--no-sandbox'])
        for old in previous:
            context = browser.new_context(viewport={'width': 360, 'height': 800}, service_workers='block')
            page = context.new_page()
            mutations, errors = [], []
            finalized = False
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.on('dialog', lambda dialog: dialog.accept())
            def route(r):
                nonlocal finalized
                path = urlsplit(r.request.url).path
                if not path.startswith('/api/'):
                    f = ROOT / ('index.html' if path in ('/', '/owner/') else path.lstrip('/'))
                    return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404, body='missing')
                data = {}
                if path == '/api/auth/me':
                    data = {'role':'OWNER','user':{'id':2,'name':'Fixture'},'dairy':{'id':1,'name':'Test dairy'}}
                elif path == '/api/customers':
                    data = [{'id':9,'code':'1','name':'Other centre','center_id':3},
                            {'id':10,'code':'1','name':'Correct farmer','center_id':4}]
                elif path.endswith('/centers'):
                    data = {'centers':[{'id':3,'name':'Centre A'},{'id':4,'name':'Centre B'}]}
                elif path == '/api/feed/products':
                    data = []
                elif path.endswith('/billing/history'):
                    data = [{'id':101,'start':START,'end':END,'status':'FINALIZED','count':0}] if finalized else []
                elif path.endswith('/owner-summary'):
                    data = {'incoming_litres':60,'incoming_amount':2520,'outgoing_litres':0,'outgoing_amount':0,
                            'milk_margin':-2520,'advance_outstanding':0,'month_billed_interest':0,'feed_sales_amount':0,
                            'feed_sales_quantities':[],'pending_review_count':0,'low_stock_count':0}
                elif path.endswith('/billing/preview'):
                    data = {'status':'FINALIZED' if finalized else 'DRAFT','period_id':101 if finalized else None,
                            'totals':{'total_earnings':'2520','total_deductions':'0','payable':'2520'},
                            'bills':[],'settlement_issues':[], 'unreconciled_v3_count':0, 'pending_scan_count':0}
                elif path.endswith('/platform-fees/pending'):
                    data = {'dairy_pricing':[],'farmer_overrides':[]}
                elif path.endswith('/term-ledger/milk'):
                    data = {'rows':[],'next_offset':None}
                elif path.endswith('/term-ledger/locked'):
                    data = {'periods':[{'start':START,'end':END}] if finalized else []}
                elif path.endswith('/billing/finalize'):
                    mutations.append(r.request.post_data_json)
                    finalized = True
                    data = {'period_id':101,'already_finalized':False}
                elif r.request.method != 'GET':
                    raise AssertionError('Unexpected write '+path)
                return r.fulfill(json=data)
            page.route('http://localhost:8765/**', route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
            page.clock.set_fixed_time(datetime.datetime(2026,12,23,12))
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-grid').wait_for(timeout=15000)
            # Seed old-release data using that release's actual IndexedDB writer.
            page.evaluate(Path(old,'owner-offline.js').read_text())
            page.evaluate("""async ([d,op])=>{
                const s=ownerOfflineScope(),store=window.DairyAIOwnerOffline;
                await store.draftWrite(s,d.key,d);
                await store.draftWrite('other-scope',d.key,{...d,id:'other'});
                if(store.queueAcknowledgeMany)await store.queueAcknowledgeMany(s,[{operation:op,record:{id:70,version:1,farmer_id:9,date:'2026-12-12',shift:'morning',milk_type:'cow'}}]);
            }""", [DRAFT, OP])
            page.evaluate((ROOT/'owner-offline.js').read_text())
            snap = page.evaluate("DairyAIOwnerOffline.pendingSnapshot(ownerOfflineScope())")
            assert snap['queue'] == [] and snap['drafts'] == [DRAFT], snap
            # A stale comparison must never delete or overwrite newer data.
            assert not page.evaluate("d=>DairyAIOwnerOffline.archivePending(ownerOfflineScope(),'draft',{...d,litres:'11'})", DRAFT)
            page.evaluate("async()=>{Object.assign(state,{start:'2026-12-21',end:'2026-12-23'});await go('billing')}")
            page.locator('#v480BillingPending button').wait_for()
            assert 'Drafts: 1' in page.locator('#v480BillingPending').inner_text()
            page.locator('[data-action=finalizeBills]').click()
            page.get_by_text('Missing/invalid litres, FAT or SNF').wait_for()
            assert 'Correct farmer' in page.locator('#v480PendingList').inner_text()
            assert 'Other centre' not in page.locator('#v480PendingList').inner_text()
            assert not mutations
            page.get_by_role('button',name='Open entry').click()
            field = page.locator('[data-term-key="10|2026-12-22|morning|cow"] [data-term-field=litres]')
            field.wait_for()
            assert field.input_value() == '10.0'
            assert page.evaluate("termUI.farmer") == '10'
            assert page.locator('[data-term-key="10|2026-12-22|morning|cow"] [data-term-field=fat]').input_value() == ''
            assert page.locator('[data-term-key="10|2026-12-22|morning|cow"] [data-term-field=snf]').input_value() == ''
            page.evaluate("async()=>{document.activeElement?.blur();await go('billing')}")
            page.locator('[data-action=finalizeBills]').click()
            page.get_by_text('Missing/invalid litres, FAT or SNF').wait_for()
            # A genuine draft remains until explicit owner decision. Archive/restore is lossless.
            page.get_by_role('button',name='Set aside draft').click()
            page.get_by_text('No local records pending for this selection.').wait_for()
            backup = page.evaluate("DairyAIOwnerOffline.recoverySnapshot(ownerOfflineScope())")
            assert backup['drafts'] == [] and backup['queue'] == []
            assert backup['archives'][0]['source']['draft'] == DRAFT
            archive = backup['archives'][0]['key']
            assert not page.evaluate("a=>DairyAIOwnerOffline.restoreDraft('other-scope',a).catch(()=>false)", archive)
            assert page.evaluate("a=>DairyAIOwnerOffline.restoreDraft(ownerOfflineScope(),a)", archive)
            assert page.evaluate("DairyAIOwnerOffline.draftList(ownerOfflineScope())") == [DRAFT]
            page.evaluate("openOwnerPending('2026-12-23')")
            page.get_by_role('button',name='Set aside draft').click()
            page.get_by_text('No local records pending for this selection.').wait_for()
            page.locator('#dialog [data-action=close]').click()
            # Future submissions are unrelated to this cut-off, and must remain locally durable.
            future = {**DRAFT,'key':'10|2026-12-24|morning|cow','date':'2026-12-24','id':'future'}
            page.evaluate("d=>DairyAIOwnerOffline.draftWrite(ownerOfflineScope(),d.key,d)", future)
            page.locator('[data-action=finalizeBills]').click()
            page.wait_for_function("state.billing?.status==='FINALIZED'")
            assert mutations == [{'start':START,'end':END,'early_close':True}], mutations
            assert page.evaluate("DairyAIOwnerOffline.draftList(ownerOfflineScope())") == [future]
            assert page.evaluate("DairyAIOwnerOffline.draftList('other-scope')")[0]['id'] == 'other'
            page.reload()
            page.locator('.v451-home-grid').wait_for(timeout=15000)
            backup = page.evaluate("DairyAIOwnerOffline.recoverySnapshot(ownerOfflineScope())")
            assert backup['archives'][0]['source']['draft'] == DRAFT and backup['drafts'][0]['draft'] == future
            assert not errors, errors
            print(f'PASS: {Path(old).parent.name} native IndexedDB upgrade, exact identity, preserve/restore, finalization and reload')
            context.close()
        browser.close()

if __name__ == '__main__':
    main()
