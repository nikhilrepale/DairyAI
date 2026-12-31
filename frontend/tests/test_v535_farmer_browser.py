"""Chromium responsive farmer smoke test; synthetic data, no live messages."""
import os
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
ORIGIN = 'http://localhost:8777'
IDENTITY = dict(role='FARMER', dairy_id=1, user_id=2, farmer_id=3,
                name='चाचणी शेतकरी', dairy='चाचणी डेअरी')
DAY = date.today()
START = DAY.replace(day=1 if DAY.day<=10 else 11 if DAY.day<=20 else 21)
END = (START + timedelta(days=9)) if START.day!=21 else (
    (START.replace(day=28)+timedelta(days=4)).replace(day=1)-timedelta(days=1))
BILL = {'start':str(START-timedelta(days=10)), 'end':str(START-timedelta(days=1)),
        'snapshot':dict(name=IDENTITY['name'],code='3',litres='10.5',milk_amount='420',
                         feed_amount='100',total_earnings='420',total_deductions='100',
                         final_payable='320',payable_in_words='तीनशे वीस रुपये',
                         milk_lines=[],has_activity=True)}
ADVANCE=dict(outstanding='9000',principal='10000',repaid='1000',transactions=[])
ANNUAL=dict(year=DAY.year,anamat_eligible_litres='126',anamat_deposited='113')
BENCHMARK=dict(rate='42',milk_type='cow',as_of=str(DAY),chart_version=1)
FATS=list(range(25000,50000,1000))
SNFS=list(range(75000,100000,1000))
CHART=dict(milk_type='cow',version=1,effective_from=str(START),chart_type='FAT_SNF',
           fats=FATS,snfs=SNFS,rates=[420000]*(len(FATS)*len(SNFS)))
ROW=dict(collection_date=str(DAY),shift='morning',milk_type='cow',litres='10.5',
         fat='3.5',snf='8.5',rate='42',amount='441',stage='SENT')

def main():
    release=(ROOT/'pwa-update.js').read_text().split("const RELEASE='")[1].split("'")[0]
    def route(r):
        u=urlsplit(r.request.url); p=u.path
        if u.netloc!='localhost:8777':
            return r.abort()
        if not p.startswith('/api/'):
            f=ROOT/('ecosystem/farmer.html' if p=='/farmer/' else p.lstrip('/'))
            return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
        status=200; data={}
        if p=='/api/v3/onboarding/session/refresh':
            data={'role':'FARMER','access_token':'fixture-access','identity':IDENTITY}
        elif p=='/api/v3/me':data=IDENTITY
        elif p=='/api/version':data=dict(release=release,pwa_release=release,schema_ready=True)
        elif p=='/api/v3/farmer/dashboard':
            q=parse_qs(u.query); summary=dict(start=q['start'][0],end=q['end'][0],litres='10.5',milk_earnings='441')
            data=dict(collections={'rows':[ROW]},summary=summary,
                      current_term_summary={**summary,'start':str(START),'end':str(END)},
                      profile=dict(name=IDENTITY['name'],code='3',bachat_per_litre='2'),
                      finance={'available':False},today_rows=[ROW],annual=ANNUAL,
                      advance_summary=ADVANCE,benchmark=BENCHMARK,finalized_bills=[BILL])
        elif p=='/api/v3/farmer/rate-chart':
            data=dict(schema=1,as_of=str(DAY),valid_from=str(START),valid_until=str(END),charts=[CHART],benchmark=BENCHMARK)
        elif p=='/api/v3/farmer/bill-history':data={'bills':[BILL]}
        elif p=='/api/v3/farmer/advance-history':data=ADVANCE
        elif p=='/api/v3/farmer/annual-summary':data=ANNUAL
        elif p=='/api/v3/notifications':
            data={'notifications':[dict(id=1,kind='EARNINGS_SENT_V2',title='दूध नोंद पुष्टी',message='चाचणी संदेश',created_at=str(DAY)+'T06:00:00Z',read_at=None)]}
        elif p=='/api/v3/messages/mine':data={'messages':[]}
        elif p.endswith('/logout'):data={'ok':True}
        else:status=404
        r.fulfill(status=status,json=data)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('CHROMIUM_PATH') or None,args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False,True):
            context=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,service_workers='block')
            context.route('**/*',route)
            page=context.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.add_init_script("localStorage.setItem('dairyai-install-choice-v543-farmer','later')")
            page.goto(ORIGIN+'/farmer/',wait_until='domcontentloaded')
            page.locator('.farmer-app').wait_for()
            page.locator('[data-dai-install-entry]').click()
            page.locator('#dairyai-install-dialog .dai-pwa-action').wait_for()
            page.locator('#dairyai-install-dialog .dai-pwa-later').click()
            assert page.locator('.farmer-bottom-nav button').count()==3
            assert page.locator('.farmer-shift').count()==2
            assert '10.5' in page.locator('.farmer-shift').first.inner_text()
            assert '126' in page.locator('[data-go-tab=anamat]').first.inner_text()
            assert '9,000' in page.locator('[data-v527-advance=outstanding]').inner_text()
            page.locator('[data-go-tab=rates]').first.click()
            table=page.locator('.v506-rate-table')
            table.wait_for()
            assert table.evaluate('(el) => el.scrollWidth>el.clientWidth && el.scrollHeight>el.clientHeight')
            table.evaluate('(el) => {el.scrollTop=100;el.scrollLeft=100}')
            assert table.evaluate('(el) => el.scrollTop>0 && el.scrollLeft>0')
            page.locator('#farmerBack').click()
            assert page.locator('[data-farmer-panel=home]').is_visible()
            page.locator('[data-farmer-tab=bills]').click()
            final=page.locator('.v527-final-payable')
            final.wait_for()
            assert '₹320' in final.inner_text() and BILL['snapshot']['payable_in_words'] in final.inner_text()
            page.locator('#farmerBack').click()
            page.locator('[data-go-tab=advance]').first.click()
            assert '9,000' in page.locator('#v498AdvanceSummary').inner_text()
            page.locator('#farmerBack').click()
            page.locator('[data-farmer-tab=messages]').click()
            page.locator('[data-farmer-panel=messages]').wait_for()
            page.locator('#farmerBack').click()
            page.locator('.farmer-profile-button').click()
            assert page.locator('[data-farmer-panel=profile]').is_visible()
            page.locator('#farmerBack').click()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            assert not errors,errors
            print('PASS farmer', 'mobile' if mobile else 'laptop',flush=True)
            context.close()
        browser.close()

if __name__=='__main__':main()
