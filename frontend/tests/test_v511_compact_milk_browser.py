"""Chromium check of real v511 UI with compact registers.
Synthetic API; no production account or writes. CHROMIUM_PATH=/usr/bin/chromium.
Set DAIRYAI_SCREENSHOTS to save sample screen captures.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.environ['DAIRYAI_SCREENSHOTS']) if os.getenv('DAIRYAI_SCREENSHOTS') else None
FARMERS = [
    dict(id=20, code='20', name='संजय विठ्ठल पाटील', center_id=1, center_name='निंभेरे', milk_category='COW1', active=True),
    dict(id=40, code='40', name='मंगेश प्रभाकर शिंदे', center_id=1, center_name='निंभेरे', milk_category='COW1', active=True),
    dict(id=41, code='41', name='विनोद अशोक जाधव', center_id=1, center_name='निंभेरे', milk_category='COW1', active=True),
]
def main():
    if OUT: OUT.mkdir(parents=True, exist_ok=True)
    def snap(p, name):
        if OUT: p.screenshot(path=str(OUT/name), animations='disabled')
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'), args=['--no-sandbox'])
        c = browser.new_context(viewport={'width':390,'height':844}, is_mobile=True, has_touch=True, locale='en-GB', service_workers='block')
        p = c.new_page()
        errors=[]; mutations=[]; p.on('pageerror',lambda e:errors.append(str(e)));p.on('dialog',lambda d:d.accept())
        day='2026-12-26'
        records=[dict(id=101+i,farmer_id=f['id'],code=f['code'],name=f['name'],center_id=1,center_name='निंभेरे',date=day,shift='evening',milk_type='cow',litres=str([20,30][i]),fat=str([3,5][i]),snf='8.0',rate=str([40,44.5][i]),amount=str([800,1335][i]),editable=True,version=1,state='PRICED',stage='READY',request_id='fixture-'+str(i)) for i,f in enumerate(FARMERS[:2])]
        recent=[{**records[1],'id':103,'stage':'READY','editable':True,'request_id':'fixture-recent'}, {**records[0],'stage':'SENT','editable':False}]
        sales=[dict(id=300,version=1,buyer='ज्ञानेश्वर दूध संकलन केंद्र',dispatch_date=day,shift='evening',milk_type='cow',litres='50',fat='3.5',snf='8.5',rate_per_litre='44.25',amount='2212.50',approval_status='PENDING',center_id=1,can_delete=True)]
        def route(r):
            u=urlsplit(r.request.url); path=u.path; q=parse_qs(u.query); method=r.request.method
            if not path.startswith('/api/'):
                f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
            data={}
            if path=='/api/auth/me': data={'role':'OWNER','user':{'id':1,'name':'नमुना'},'dairy':{'id':1,'name':'नमुना डेअरी'}}
            elif path=='/api/customers': data=FARMERS
            elif path=='/api/feed/products': data=[]
            elif path.endswith('/centers'): data={'centers':[{'id':1,'name':'निंभेरे'}]}
            elif path.endswith('/owner-summary'): data=dict(incoming_litres='50',incoming_amount='2135',outgoing_litres='0',outgoing_amount='0',advance_outstanding=0,month_billed_interest=0,feed_sales_amount=0,feed_sales_quantities=[],pending_review_count=len(records),low_stock_count=0)
            elif path.endswith('/pending-days'): data={'days':[{'date':day,'check':0,'ready':len(records)}], 'total_pending':len(records)}
            elif path.endswith('/pending-entries'): data={'rows':records,'total_pending':len(records),'next_cursor':None}
            elif path.endswith('/register-recent'): data={'rows':recent,'count':12,'litres':'50','priced_count':2,'priced_amount':'2135'}
            elif path.endswith('/centers-summary'): data={'centers':[]}
            elif path.endswith('/progress') or path.endswith('/register-progress'): data={'expected':183,'completed':6,'no_milk':0,'missing':[],'entry_count':12,'today_count':12,'remaining':177,'farmers':[],'rows':[]}
            elif path.endswith('/milk-sales/buyers'): data={'buyers':['ज्ञानेश्वर दूध संकलन केंद्र']}
            elif path.endswith('/milk-sales/preview'): data={'rate_per_litre':'44.50','amount':'445.00','chart_id':1}
            elif '/api/v2/milk-sales/' in path and method=='DELETE':
                n=int(path.split('/')[-1]);mutations.append(('sale-delete',n,q));sales[:]=[x for x in sales if x['id']!=n];data={'deleted':True}
            elif path.endswith('/milk-sales'): data={'rows':sales}
            elif path.endswith('/preview'): data={'rate_per_litre':'41.50','amount':'415.00','chart_id':1}
            elif path.endswith('/entry-lookup') or path.endswith('/existing'): data={'entry':None}
            elif path.endswith('/recent'): data={'last_three_days':[],'last_ten_days':[]}
            elif path.endswith('/baselines'): data={'rows':[]}
            elif path.endswith('/confirm-send'):
                n=int(path.split('/')[-2]); mutations.append(('send',n,r.request.post_data_json)); records[:]=[x for x in records if x['id']!=n]; data={'rate':'40','amount':'800'}
            elif '/api/v3/register/milk/' in path and method=='DELETE':
                n=int(path.split('/')[-1]);mutations.append(('delete',n,q)); records[:]=[x for x in records if x['id']!=n];recent[:]=[x for x in recent if x['id']!=n];data={'deleted':True}
            elif path.endswith('/version'): data={'release':'511','pwa_release':'511','schema_ready':True}
            elif path.endswith('/locked'): data={'periods':[]}
            r.fulfill(json=data)
        p.route('http://localhost:8765/**',route)
        p.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
        p.goto('http://localhost:8765/owner/')
        p.locator('.v451-home-grid').wait_for()
        p.evaluate("async()=>{await go('check')}")
        p.locator('#checkRows tr').first.wait_for()
        p.wait_for_function("document.querySelector('.review-register').classList.contains('review-shared-context')&&!document.querySelector('#checkRows input').disabled")
        # Mobile and laptop: a monetary pair in one cell, no numeric wrap, delete in first cell, send in last.
        for width in (320,360,390,412,1280):
            p.set_viewport_size({'width':width,'height':844})
            p.wait_for_timeout(100)
            geom=p.locator('#checkRows tr').first.evaluate("""r=>{const m=r.querySelector('.v511-money'),a=r.querySelector('.v511-review-actions'),d=a.querySelector('.v486-delete'),s=r.querySelector('[data-cell=confirm]'),v=[...m.children].map(x=>x.getBoundingClientRect());return {cols:r.children.length,moneyFits:m.scrollWidth<=m.clientWidth+1,moneyOneLine:Math.abs(v[0].top-v[2].top)<3,actionsOneLine:Math.abs(d.getBoundingClientRect().top-s.getBoundingClientRect().top)<3,deleteLeft:s.getBoundingClientRect().left-d.getBoundingClientRect().right>=150&&d.getBoundingClientRect().left>=a.getBoundingClientRect().left-1,rowHeight:r.getBoundingClientRect().height,pageFits:document.documentElement.scrollWidth<=innerWidth+1}}""")
            print('review',width,geom,flush=True)
            assert geom['cols']==7 and geom['moneyFits'] and geom['moneyOneLine'] and geom['actionsOneLine'] and geom['deleteLeft'] and geom['pageFits'],(width,geom)
            if width==390:snap(p,'DairyAI_v511_final_tapasani_mobile.png')
            if width==1280:snap(p,'DairyAI_v511_final_tapasani_laptop.png')
        p.set_viewport_size({'width':390,'height':390})
        p.locator('#checkRows input[data-cell=fat]').first.focus()
        p.wait_for_function("document.querySelector('#shell').classList.contains('owner-review-edit')")
        p.wait_for_timeout(200)
        assert p.locator('#checkRows tr.review-active-row').evaluate("r=>{const d=r.querySelector('.v486-delete').getBoundingClientRect(),s=r.querySelector('[data-cell=confirm]').getBoundingClientRect();return s.left-d.right>=150&&Math.abs(s.top-d.top)<3}")
        snap(p,'DairyAI_v511_final_tapasani_edit.png')
        p.locator('#checkRows input[data-cell=fat]').first.evaluate('e=>e.blur()')
        # Actual send/delete endpoints are still wired to the correct record/version.
        p.set_viewport_size({'width':390,'height':844})
        p.locator('#checkRows tr').first.locator('[data-cell=confirm]').click()
        p.wait_for_function("document.querySelectorAll('#checkRows tr').length===1")
        p.locator('#checkRows tr').first.locator('.v486-delete').click()
        p.wait_for_function("document.querySelectorAll('#checkRows tr').length===0")
        assert mutations[0][0:2]==('send',101) and mutations[0][2]['expected_version']==1
        assert mutations[1][0:2]==('delete',102) and mutations[1][2]['expected_version']==['1']
        p.evaluate("async()=>{await go('milk',{entry:true})}")
        p.locator('#quickRegister .v510-ledger-row').last.wait_for()
        assert p.locator('#quickRegister .v486-delete').count()==1
        assert p.locator('#quickRegister .v486-delete').get_attribute('data-record')=='103'
        assert p.locator('#quickRegister .v486-delete').evaluate("b=>b.closest('.v510-ledger-row').firstElementChild.contains(b)")
        p.locator('#quickRoll').focus()
        p.wait_for_timeout(3100)  # prior test mutation toast expires
        p.set_viewport_size({'width':390,'height':420})
        p.wait_for_function("document.querySelector('#shell').classList.contains('owner-quick-edit')")
        p.wait_for_timeout(200)
        # A resized content viewport represents the space left by the Android keyboard.
        def fits():
            return p.evaluate("""()=>{let ids=['quickRoll','quickLitres','quickFat','quickSnf'];return ids.map(id=>{const r=document.getElementById(id).getBoundingClientRect();return [id,Math.round(r.top),Math.round(r.bottom)]}).concat([['save',Math.round(document.querySelector('#quickMilkForm button[type=submit]').getBoundingClientRect().top),Math.round(document.querySelector('#quickMilkForm button[type=submit]').getBoundingClientRect().bottom)]])}""")
        print('keyboard empty',fits(),flush=True)
        assert all(0<=top<bottom<=420 for _,top,bottom in fits())
        snap(p,'DairyAI_v511_final_register_keyboard.png')
        p.locator('#quickRoll').fill('41')
        p.locator('#quickRoll').press('Enter')
        p.locator('#quickLitres').fill('10')
        p.locator('#quickLitres').press('Enter')
        p.locator('#quickFat').fill('3.5')
        p.locator('#quickFat').press('Enter')
        p.locator('#quickSnf').fill('8.5')
        p.wait_for_timeout(600)
        print('keyboard priced',fits(),flush=True)
        assert p.locator('#quickName').inner_text()=='विनोद अशोक जाधव'
        snap(p,'DairyAI_v511_final_register_priced_keyboard.png')
        assert p.evaluate("()=>{const active=document.activeElement.getBoundingClientRect(),save=document.querySelector('#quickMilkForm button[type=submit]').getBoundingClientRect();return active.top>=0&&active.bottom<=innerHeight+1&&save.top>=active.bottom-1&&save.bottom<=innerHeight+1}")
        p.locator('#quickSnf').evaluate('e=>e.blur()')
        p.set_viewport_size({'width':390,'height':844})
        p.wait_for_timeout(200)
        snap(p,'DairyAI_v511_final_register_mobile.png')
        p.set_viewport_size({'width':1280,'height':844})
        p.wait_for_timeout(200)
        snap(p,'DairyAI_v511_final_register_laptop.png')
        assert p.locator('#quickRegister .v510-short').first.evaluate("e=>getComputedStyle(e).display==='none'")
        assert p.locator('#quickRegister .v510-full').first.is_visible()
        p.locator('#quickRegister .v486-delete').click()
        p.wait_for_function("document.querySelectorAll('#quickRegister .v486-delete').length===0")
        assert mutations[-1][:2]==('delete',103)
        p.evaluate("async()=>{await go('milkSales');await milkSaleCheck()}")
        p.locator('.v510-sale-check .v510-ledger-row:not(.v510-ledger-head)').first.wait_for()
        p.wait_for_function("!document.getElementById('toast').classList.contains('show')")
        for width in (360,390,1280):
            p.set_viewport_size({'width':width,'height':844})
            r=p.locator('.v510-sale-check .v510-ledger-row:not(.v510-ledger-head)').first
            assert r.evaluate("e=>e.children.length===7&&e.querySelector('.v511-money').scrollWidth<=e.querySelector('.v511-money').clientWidth+1")
            if width==390:snap(p,'DairyAI_v511_final_vikri_review_mobile.png')
        assert p.locator('.v510-sale-check .v510-ledger-row:not(.v510-ledger-head)').first.evaluate("r=>r.firstElementChild.querySelector('.v486-delete')&&r.lastElementChild.matches('[data-sale-review]')")
        p.locator('.v510-sale-check .v486-delete').click()
        p.wait_for_function("!document.querySelector('.v510-sale-check .v486-delete')")
        assert mutations[-1][:2]==('sale-delete',300)
        print('page errors',errors,flush=True)
        assert not errors,errors
        c.close();browser.close()
def collector():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
        c=browser.new_context(viewport={'width':390,'height':844},service_workers='block',is_mobile=True,has_touch=True)
        p=c.new_page();errors=[];deleted=[];p.on('pageerror',lambda e:errors.append(str(e)))
        records={f['id']:dict(id=500+f['id'],farmer_id=f['id'],milk_type='cow',litres=l,fat=fat,snf='8.0',rate=rate,amount=amt,collector_fat=fat,collector_snf='8.0',status='PRICED',editable=False,version=1,delivery_state='SENT',created_at='2026-12-26T09:00:00Z') for f,l,fat,rate,amt in zip(FARMERS[:2],['20','30'],['3','5'],['40','44.5'],['800','1335'])}
        records[40].update(editable=True,status='RECEIVED',delivery_state='PENDING')
        def route(r):
            path=urlsplit(r.request.url).path
            if not path.startswith('/api/'):
                f=ROOT/('ecosystem/collector.html' if path=='/collector/' else path.lstrip('/'))
                return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
            data={}
            if '/api/v3/register/milk/' in path and r.request.method=='DELETE':
                identifier=int(path.rsplit('/',1)[-1]);deleted.append(identifier);records.pop(40,None);data={'deleted':True}
            elif path=='/api/v3/me':data={'role':'COLLECTOR','user_id':2,'dairy_id':1}
            elif path.endswith('/offline/bootstrap'):data={'dairy_id':1,'user_id':2,'center':{'id':1,'name':'निंभेरे'},'farmers':FARMERS,'next_cursor':None}
            elif path.endswith('/collector/register'):data={'rows':[{**f,**records[f['id']],'id':f['id'],'collection_id':records[f['id']]['id']} if f['id'] in records else {**f,'status':'EMPTY','editable':True} for f in FARMERS],'next_cursor':None}
            elif path.endswith('/shift/progress'):data={'farmers':[{'farmer_id':f['id'],'code':f['code'],'name':f['name'],'entries':[records[f['id']]] if f['id'] in records else [],'feed_sales':[]} for f in FARMERS],'locked':False}
            elif path.endswith('/baselines'):data={'rows':[]}
            elif path.endswith('/register/progress'):data={'expected':3,'today_count':2,'completed':2,'remaining':1,'no_milk':0,'missing':[]}
            elif path.endswith('/today-counts'):data={'milk':2,'feed':0}
            elif path.endswith('/version'):data={'release':'511','pwa_release':'511','schema_ready':True}
            return r.fulfill(json=data)
        p.route('http://localhost:8765/**',route)
        p.add_init_script("sessionStorage.setItem('dairyai_token','fixture');sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai-install-choice-v463-collector','later');")
        p.goto('http://localhost:8765/collector/')
        p.locator('#v498CollectorHome [data-collector-view=milk]').click()
        p.locator('#recent .v510-collector-row:not(.v510-collector-head)').first.wait_for()
        for w in (320,360,390,412,1280):
            p.set_viewport_size({'width':w,'height':844})
            row=p.locator('#recent .v510-collector-row:not(.v510-collector-head)').first
            assert row.evaluate("e=>e.children.length===7&&e.querySelector('.v511-money').scrollWidth<=e.querySelector('.v511-money').clientWidth+1"),w
            if w==390 and OUT:p.screenshot(path=str(OUT/'DairyAI_v511_final_collector_mobile.png'))
        assert p.locator('#recent .v486-delete').count()==1
        assert p.locator('#recent .v486-delete').evaluate("b=>b.closest('.v510-collector-row').firstElementChild.contains(b)")
        p.set_viewport_size({'width':390,'height':844})
        p.locator('#recent .v486-delete').click()
        p.wait_for_function("document.querySelectorAll('#recent .v486-delete').length===0")
        assert deleted==[540],deleted
        assert p.locator('#recent .v510-tick.sent').count()==1
        assert not errors,errors
        print('collector compact rows verified 320–1280px',flush=True);browser.close()
if __name__=='__main__':main();collector()
