"""Real collector split-payment controls, isolated API fixtures on both viewports."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright
from test_v500_register_browser import FARMERS

ROOT=Path(__file__).resolve().parents[1]

MILK = {}

def route(r):
    parsed = urlsplit(r.request.url)
    path=parsed.path
    query=parse_qs(parsed.query)
    if not path.startswith('/api/'):
        f=ROOT/('ecosystem/collector.html' if path=='/collector/' else path.lstrip('/'))
        return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
    data={}
    if path=='/api/v3/me':data={'role':'COLLECTOR','user_id':2,'dairy_id':1}
    elif path.endswith('/version'):data={'release':'537','pwa_release':'537','schema_ready':True}
    elif path.endswith('/offline/bootstrap'):data={'dairy_id':1,'user_id':2,'center':{'id':1,'name':'Main'},'farmers':FARMERS,'next_cursor':None}
    elif path.endswith('/collector/register'):
        rows=[]
        for farmer in FARMERS:
            if query.get('q',[''])[0] and farmer['code']!=query['q'][0]:continue
            rec=next((v for v in MILK.values() if v['farmer_id']==farmer['id']),None)
            rows.append({**farmer, 'status':'RECEIVED' if rec else 'EMPTY','editable':True,
                         **({'collection_id':rec['id'],'version':rec['version'],'litres':rec['litres'],
                             'collector_fat':rec['collector_fat'],'collector_snf':rec['collector_snf']} if rec else {})})
        data={'rows':rows,'next_cursor':None}
    elif path.endswith('/collections/batch'):
        results=[]
        for body in r.request.post_data_json['entries']:
            key=body['client_request_id']
            rec=MILK.setdefault(key,{**body,'id':31+len(MILK),'version':1,
                'status':'RECEIVED','litres':body['quantity_litres'],'stage':'CHECK','editable':True})
            results.append({'client_request_id':key,'state':'confirmed','record':rec})
        data={'results':results,'confirmed':len(results),'needs_review':0}
    elif path.endswith('/shift/progress'):
        data={'date':query.get('collection_date',[''])[0], 'shift':query.get('shift',['morning'])[0],
              'center_id':1,'locked':False,'farmers':[
                {'farmer_id':f['id'],'code':f['code'],'name':f['name'],
                 'entries':[v for v in MILK.values() if v['farmer_id']==f['id']]}
                for f in FARMERS]}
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
            MILK.clear()
            ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');sessionStorage.setItem('dairyai-collector-token','fixture');localStorage.setItem('dairyai-install-choice-v543-collector','later');")
            page.goto('http://localhost:8765/collector/')
            page.locator('[data-dai-install-entry]').click()
            page.locator('#dairyai-install-dialog .dai-pwa-action').wait_for()
            page.locator('#dairyai-install-dialog .dai-pwa-later').click()
            page.locator('[data-collector-view=milk-hub]').first.click()
            page.locator('#v527MilkHub [data-collector-view=milk]').click()
            roll=page.locator('#farmerSearch')
            if mobile:
                roll.focus()
                page.locator('[data-v513-key=clear]').click()
                for key in '10':page.locator('[data-v513-key="'+key+'"]').click()
                page.locator('[data-v513-key=next]').click()
            else:
                roll.fill('10');roll.press('Enter')
            page.locator('#activeLitres').wait_for()
            for selector,value in (('#activeLitres','8.5'),('.entryEditor [data-fat]','3.5'),('.entryEditor [data-snf]','8.5')):
                field=page.locator(selector)
                if mobile:
                    field.focus();page.locator('[data-v513-key=clear]').click()
                    for key in value:page.locator('[data-v513-key="'+key+'"]').click()
                else:field.fill(value)
            if mobile:page.locator('[data-v513-key=next]').click()
            else:page.locator('[data-save-farmer]').click()
            page.wait_for_function("document.querySelector('#farmerSearch').value===''",timeout=12000)
            page.wait_for_timeout(2500)
            assert len(MILK)==1 and next(iter(MILK.values()))['stage']=='CHECK'
            assert float(next(iter(MILK.values()))['litres'])==8.5
            page.locator('#collectorBack').click()
            page.locator('#v527MilkHub [data-collector-view=today]').click()
            page.locator('#todayRecords').get_by_text('Farmer Ten',exact=False).wait_for()
            assert page.locator('#todayRecords input').count()==0
            page.locator('[data-collector-view=home]:visible').first.click()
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
            assert host.locator('.v533-payment-modes').count()==0
            assert '₹1220' in host.locator('[data-v533-payment-result]').inner_text()
            fill('payment_amount','500')
            assert host.locator('[data-v533-amount]').input_value()=='500'
            assert '₹720' in host.locator('[data-v533-payment-result]').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            assert not errors,errors
            print('PASS collector', 'mobile' if mobile else 'laptop',flush=True)
            ctx.close()
        browser.close()
