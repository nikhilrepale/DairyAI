"""Actual owner UI, synthetic catalog and account, in laptop and touch widths."""
import os
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright
from test_v514_home_browser import fixture

def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_PATH'],args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False,True):
            ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},
                                    has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page(); calls=[]; errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            def route(r):
                path=urlsplit(r.request.url).path
                if path.endswith('/version'):
                    return r.fulfill(json={'release':'540','pwa_release':'540','schema_ready':True})
                if path.endswith('/banks/directory'):
                    return r.fulfill(json={'complete':True,'branches':[{'bank_name':'State Bank of India','branch_name':'Rahuri','ifsc':'SBIN0001234'}]})
                if path.endswith('/banks/catalog'):
                    calls.append(parse_qs(urlsplit(r.request.url).query))
                    return r.fulfill(json={'branches':[{'bank_name':'Bank of Maharashtra','branch_name':'Satral','ifsc':'MAHB0004321'}],'more':False})
                return fixture(r)
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v543-owner','later');")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-card').first.wait_for()
            page.evaluate("customerDialog()")
            page.locator('#cName').fill('Example Farmer')
            page.locator('[data-profile-tab="1"]').click()
            q=page.locator('#newBankBankQuery')
            q.fill('Rahuri')
            page.locator('.v466-bank-choice').filter(has_text='State Bank of India').click()
            assert page.locator('#newBankIfsc').input_value()=='SBIN0001234'
            assert not calls
            q.fill('Maharashtra Satral')
            page.locator('[data-bank-national]').click()
            page.locator('.v466-bank-choice').filter(has_text='Bank of Maharashtra').click()
            assert page.locator('#newBankIfsc').input_value()=='MAHB0004321'
            assert page.locator('#newBankBank').input_value()=='Bank of Maharashtra'
            assert page.locator('#newBankBranch').input_value()=='Satral'
            assert calls==[{'q':['Maharashtra Satral'],'offset':['0']}]
            assert page.locator('#newBankPaymentMode').get_attribute('type')=='hidden'
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
            # Payment routing is absent even in a fully expanded payment-grid view.
            html=page.evaluate("""DairyAIPayouts.table([{code:'1',name:'Example',amount:'20',file_cells:['RTGS','20','masked']}],
                [['Mode','payment_mode'],['Amount','amount'],['Account','account']],{t:(m,e)=>e,money:String,expanded:true})""")
            assert 'RTGS' not in html and '>Mode<' not in html and 'masked' in html
            assert not errors,errors
            print('PASS v540 bank selector', 'mobile' if mobile else 'laptop',flush=True)
            ctx.close()
        browser.close()

if __name__=='__main__':
    main()
