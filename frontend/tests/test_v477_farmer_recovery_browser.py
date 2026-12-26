"""Actual mobile Chromium, synthetic API. No real farmer records or credentials."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
ORIGIN='http://localhost:8777'
IDENTITY=dict(role='FARMER',dairy_id=1,user_id=2,farmer_id=3,name='चाचणी शेतकरी',dairy='चाचणी डेअरी',dairy_phone='9876543210')
REFRESH='/api/v3/onboarding/session/refresh'
TOKEN='dairyai-farmer-token'
BLOCK='dairyai-farmer-auth-block-v477'
def main():
    flags={'refresh':200,'reason':'','resource':200,'me':200,'token':'fixture-access','retry_status':200}
    calls=[]
    def route(r):
        u=urlsplit(r.request.url); p=u.path
        if u.netloc!='localhost:8777':
            return r.abort()
        if not p.startswith('/api/'):
            f=ROOT/('ecosystem/farmer.html' if p=='/farmer/' else p.lstrip('/'))
            return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
        calls.append(p)
        headers={'x-request-id':'1234567890abcdef'}
        status=200; data={}
        if p==REFRESH:
            status=flags['refresh'];data={'role':'FARMER','access_token':flags['token'],'identity':IDENTITY} if status==200 else {'detail':'refresh fixture'}
            if flags['reason']: headers['x-farmer-session-reason']=flags['reason']
        elif p=='/api/auth/device-session/farmer/passwordless':status=401;data={'detail':'no legacy cookie'}
        elif p=='/api/auth/install/farmer/claim':status=404
        elif p=='/api/v3/me':
            status=flags['me'];data=IDENTITY if status==200 else {'detail':'identity fixture'}
        elif p=='/api/v3/farmer/dashboard':
            status=flags['resource'];q=parse_qs(u.query)
            if status==401 and r.request.headers.get('authorization')=='Bearer renewed-test':
                status=flags['retry_status']
            data={'collections':{'rows':[]},'summary':{'start':q['start'][0],'end':q['end'][0],'litres':'8.5','milk_earnings':'340'},'profile':{'name':IDENTITY['name'],'code':'3'},'finance':{'available':False},'finalized_bills':[]} if status==200 else {'detail':'resource fixture'}
        elif p=='/api/v3/farmer/bill-history': data={'bills':[]}
        elif p=='/api/v3/notifications':data={'notifications':[]}
        elif p=='/api/v3/messages/mine':data={'messages':[]}
        elif p.endswith('/logout'):data={'ok':True}
        else:status=404
        r.fulfill(status=status,json=data,headers=headers)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox'])
        c=browser.new_context(viewport={'width':360,'height':800},service_workers='block',has_touch=True,is_mobile=True)
        c.route('**/*',route)
        def open_app():
            p=c.new_page();p.goto(ORIGIN+'/farmer/',wait_until='domcontentloaded');return p
        def home(p):
            p.locator('.farmer-app').wait_for()
            assert p.get_by_text(IDENTITY['name'],exact=True).count()>0
        p=open_app();home(p)
        assert p.evaluate("!!localStorage.getItem('dairyai-farmer-offline-session')")
        p.wait_for_function("""async()=>{const s=JSON.parse(localStorage.getItem('dairyai-farmer-offline-session')),id=localStorage.getItem('dairyai-farmer-device');return !!await DairyAIFarmerOffline.get('d'+s.dairy_id+':u'+s.user_id+':f'+s.farmer_id+':'+id,'last-dashboard')}""")
        # OS kills the renderer: new page has no previous sessionStorage.
        p.close();flags['refresh']=503
        p=open_app();home(p)
        p.locator('#farmerRetryData').wait_for()
        assert p.locator('.farmer-recovery').count()==0
        if os.environ.get('V477_SCREENSHOTS'):
            p.screenshot(path=os.environ['V477_SCREENSHOTS']+'/cached-outage.png')
        assert p.evaluate(f"sessionStorage.getItem('{TOKEN}')") is None
        assert p.evaluate(f"!localStorage.getItem('{BLOCK}')")
        flags['refresh']=200
        # No button tap; one of the bounded retries restores dashboard.
        p.locator('#farmerRetryData').wait_for(state='detached',timeout=15000)
        home(p)
        assert p.evaluate(f"!!sessionStorage.getItem('{TOKEN}')")
        # A resource-specific 403 after a 401/renewal does not log out.
        flags.update(resource=401,token='renewed-test',retry_status=403)
        p.evaluate("window.dispatchEvent(new Event('online'))")
        p.wait_for_function(f"sessionStorage.getItem('{TOKEN}')==='renewed-test'")
        p.get_by_text('resource fixture',exact=False).wait_for()
        assert p.locator('.farmer-app').count()==1
        assert p.locator('.farmer-recovery').count()==0
        assert p.evaluate(f"!localStorage.getItem('{BLOCK}')")
        flags.update(resource=200)
        p.evaluate("window.dispatchEvent(new Event('online'))");home(p)
        # True revoked credential: hide data, persist gate across offline restart.
        p.close();flags.update(refresh=401,reason='revoked')
        before=calls.count('/api/auth/device-session/farmer/passwordless')
        p=open_app();p.locator('.farmer-recovery').wait_for()
        assert p.locator('.farmer-app').count()==0
        assert p.get_by_text('संदर्भ: 1234567890abcdef',exact=True).is_visible()
        assert calls.count('/api/auth/device-session/farmer/passwordless')==before
        if os.environ.get('V477_SCREENSHOTS'):
            p.screenshot(path=os.environ['V477_SCREENSHOTS']+'/verified-denial.png')
        assert p.evaluate(f"JSON.parse(localStorage.getItem('{BLOCK}')).reason")=='revoked'
        p.close()
        # Emulate Android offline start using the cached HTML/JS via test route.
        # Real service-worker shell preservation is covered by upgrade test.
        p=c.new_page();p.add_init_script("Object.defineProperty(navigator,'onLine',{get:()=>false})")
        p.goto(ORIGIN+'/farmer/',wait_until='domcontentloaded')
        p.locator('.farmer-recovery').wait_for()
        assert p.locator('.farmer-app').count()==0
        p.close();browser.close()
    print('v477 mobile browser: cold launch, automatic outage recovery, expired JWT + resource denial, revoked credential and offline relaunch passed.')
if __name__=='__main__':main()
