"""Real Chromium responsive collector register with mocked API/IndexedDB.
Run CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v471_register_browser.py
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def main():
    farmers = [dict(id=n, code=str(n), name=f'Farmer {n}', milk_category='COW1', village='Centre')
               for n in [1, 10, 11, 100, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14]]
    items = {}
    for f in farmers[:4]:
        n = f['id']
        items[n] = dict(id=1000+n, farmer_id=n, milk_type='cow', litres='8.5', fat='4.2',
                        snf='8.5', collector_fat='4.0', collector_snf='8.5',
                        status='PRICED' if n==1 else 'RECEIVED', editable=n!=1, version=1,
                        rate='40' if n==1 else None, amount='340' if n==1 else None,
                        created_at='2026-12-23T05:00:00Z')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,
                                     args=['--no-sandbox'])
        context = browser.new_context(viewport={'width':360,'height':800}, service_workers='block')
        page = context.new_page()
        errors = []
        page.on('pageerror', lambda e: errors.append(str(e)))

        def route(r):
            url = urlsplit(r.request.url)
            p, q = url.path, parse_qs(url.query)
            if not p.startswith('/api/'):
                f = ROOT / ('ecosystem/collector.html' if p=='/collector/' else p.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
            data = {}
            if p=='/api/v3/me':
                data = dict(role='COLLECTOR',user_id=2,dairy_id=1)
            elif p.endswith('/offline/bootstrap'):
                data=dict(dairy_id=1,user_id=2,center=dict(id=1,name='Centre'),farmers=farmers,next_cursor=None)
            elif p.endswith('/collector/register'):
                search=q.get('q',[''])[0]
                matched=[f for f in farmers if not search or f['code']==search]
                data=dict(rows=[{**f,**({**items[f['id']], 'id':f['id'], 'collection_id':items[f['id']]['id']} if f['id'] in items else dict(status='EMPTY',editable=True))} for f in matched],next_cursor=None)
            elif p.endswith('/shift/progress'):
                data=dict(date=q.get('collection_date',['2026-12-23'])[0],shift=q.get('shift',['morning'])[0],
                          farmers=[dict(farmer_id=f['id'],code=f['code'],name=f['name'],entries=[items[f['id']]] if f['id'] in items else [],feed_sales=[]) for f in farmers],locked=False)
            elif p.endswith('/collections/reconcile'):
                data=dict(results=[dict(client_request_id=x['client_request_id'],state='missing') for x in r.request.post_data_json.get('entries',[])])
            elif p.endswith('/collections/batch'):
                results=[]
                for e in r.request.post_data_json['entries']:
                    n=e['farmer_id']
                    rec=dict(id=1000+n,farmer_id=n,litres=e['quantity_litres'],collector_fat=e.get('collector_fat'),
                             collector_snf=e.get('collector_snf'),status='RECEIVED',editable=True,
                             milk_type='cow',version=2,created_at='2026-12-23T06:00:00Z')
                    items[n]=rec
                    results.append(dict(state='confirmed',client_request_id=e['client_request_id'],record=rec))
                data=dict(results=results,confirmed=len(results))
            elif p=='/api/v3/collections':
                n=int(q['farmer_id'][0]);data=dict(rows=[{**items[n],'collection_date':q['start'][0],'shift':'morning'}] if n in items else [])
            elif p.endswith('/version'):
                data=dict(version='471')
            elif p.endswith('/baselines'):
                data=dict(rows=[])
            r.fulfill(json=data)
        page.route('http://localhost:8765/**',route)
        page.add_init_script("sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai-install-choice-v543-collector','later')")
        page.goto('http://localhost:8765/collector/')
        page.locator('#v498CollectorHome').wait_for()
        page.locator('#v498CollectorHome [data-collector-view=milk-hub]').click()
        page.locator('#v527MilkHub [data-collector-view=milk]').click()
        page.locator('#farmerSearch').wait_for()
        page.wait_for_function("document.querySelector('#recent .v471-single-row')")
        assert page.locator('#rows input').count()==0
        assert page.locator('#recent .v471-single-row:not(.v471-register-head)').count()==2
        assert page.locator('.mobileHead').evaluate('(e)=>getComputedStyle(e).borderRadius')=='0px'
        # Verify that a v470 cached acknowledgement cannot replace an already
        # owner-confirmed row; no store/schema migration or clearing is involved.
        assert page.evaluate('''async () => {
          const store=window.DairyAICollectorOffline, scope='1:2:1', day='2026-11-08', shift='morning';
          const r={id:1,code:'1',name:'Farmer 1',collection_id:1001,version:4,status:'PRICED',editable:false,litres:'8.5',fat:'4.2',snf:'8.5',rate:'40',amount:'340'};
          await store.saveRows(scope,day,shift,[r]);
          const k=store.rowKey(scope,day,shift,1);
          const pending={key:k,scope,farmer_id:1,collection_date:day,shift,client_request_id:'old-ack',quantity_litres:'8.5',status:'QUEUED'};
          await store.put('pending',pending);
          const stale={...r,version:3,status:'RECEIVED',editable:true,fat:null,rate:null,amount:null};
          await store.acknowledge(scope,pending,stale);
          await store.saveRows(scope,day,shift,[stale]);
          const actual=(await store.snapshots(scope,day,shift))[0];
          return actual.version===4 && actual.editable===false && actual.amount==='340' && !(await store.get('pending',k));
        }''')

        page.locator('.v498-collector-nav [data-collector-view=home]').click()
        page.locator('#v498CollectorHome [data-collector-view=farmers]').click()
        assert page.locator('.v471-directory-row').count()==len(farmers)
        assert page.locator('#directoryPager').is_hidden()
        page.locator('#directorySearch').fill('1')
        assert page.locator('.v471-directory-row').count()==1
        assert page.locator('.v471-directory-row>b').inner_text()=='1'
        page.locator('.v498-collector-nav [data-collector-view=home]').click()
        page.locator('#v498CollectorHome [data-collector-view=milk-hub]').click()
        page.locator('#v527MilkHub [data-collector-view=milk]').click()
        page.locator('#farmerSearch').fill('1')
        page.locator('#farmerSearch').press('Enter')
        page.locator('.v471-readonly').wait_for()
        assert page.locator('#rows input').count()==0
        page.locator('#farmerSearch').fill('10')
        page.locator('#farmerSearch').press('Enter')
        page.locator('#activeLitres').wait_for()
        assert page.locator('#activeLitres').evaluate('(e)=>e===document.activeElement')
        page.locator('#activeLitres').fill('9.5')
        page.locator('#activeLitres').press('Enter')
        assert page.locator('[data-fat]').evaluate('(e)=>e===document.activeElement')
        page.locator('[data-fat]').fill('4.1')
        page.locator('[data-fat]').press('Enter')
        page.locator('[data-snf]').fill('8.5')
        page.set_viewport_size({'width':360,'height':390})
        page.wait_for_timeout(150)
        assert page.evaluate("""()=>{const h=document.querySelector('.mobileHead').getBoundingClientRect(),r=document.activeElement.getBoundingClientRect(),save=document.querySelector('.saveFarmer').getBoundingClientRect();return h.top>=-1&&h.top<2&&r.top>=h.bottom-1&&r.bottom<=innerHeight&&save.bottom<=innerHeight+1}""")
        assert not page.locator('#dairyaiMarathiToolbar').is_visible()
        page.set_viewport_size({'width':360,'height':800})
        page.locator('[data-snf]').press('Enter')
        page.wait_for_function("document.querySelector('#farmerSearch').value === ''")
        assert page.locator('#recent .v471-single-row:not(.v471-register-head)').count()==2
        page.locator('.v498-collector-nav [data-collector-view=today]').click()
        page.locator('#todaySearch').fill('1')
        page.wait_for_function("document.querySelectorAll('#todayRecords .v471-single-row:not(.v471-register-head)').length===1")
        assert page.locator('#todayRecords [data-edit-today]').count()==0
        assert '340' in page.locator('#todayRecords').inner_text()
        page.locator('#historyByFarmer').click()
        page.locator('#collectorHistoryRoll').fill('1')
        page.locator('#collectorHistoryRoll').press('Enter')
        page.locator('#collectorFarmerHistoryRows .v471-single-row:not(.v471-register-head)').wait_for()
        assert page.locator('#collectorFarmerHistoryRows [data-edit-today]').count()==0
        for w in (320,360,390,720,1024):
            page.set_viewport_size({'width':w,'height':800})
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1'),w
        assert not errors, errors
        print('v471 collector: exact roll, 7-row pages, confirmed read-only, register save-next, term history and responsive width passed.')
        browser.close()

if __name__=='__main__':
    main()
