"""Actual farmer worksheet: laptop keyboard, mobile keypad, and one decimal."""
import os
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_v514_home_browser import fixture, FARMERS

def route(r, writes):
    path=urlsplit(r.request.url).path
    if path.endswith('/version'):
        return r.fulfill(json={'release':'538','pwa_release':'538','schema_ready':True})
    if path.endswith('/farmer-register/agreements'):
        writes.append(r.request.post_data_json)
        return r.fulfill(json={'saved':1})
    if path.endswith('/farmer-register'):
        rows=[dict(FARMERS[0],settings={'allowed':['anamat','difference','annual_interest_rate','installment_total'],'values':{'anamat':'0','difference':'0','annual_interest_rate':'0.33','installment_total':'0'},'expected':'a'*64,'interest_basis':'ANNUAL'})]
        return r.fulfill(json={'rows':rows,'total':1,'next_offset':None,'rule_columns':[{'key':k,'label':k} for k in ['anamat','difference','interest','advance']]})
    return fixture(r)

if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_PATH'],args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False, True):
            ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page();writes=[]; errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://localhost:8765/**',lambda r:route(r,writes))
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v543-owner','later');")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-card').first.wait_for()
            page.evaluate("go('customers')")
            page.locator('#v532FarmerEdit').click()
            anamat=page.locator('[data-v532-field=anamat]');difference=page.locator('[data-v532-field=difference]')
            anamat.wait_for();anamat.click()
            if mobile:
                for key in ['1','2','.','3','4']:
                    page.locator('[data-v513-key="'+key+'"]').click()
                assert anamat.input_value()=='12.3'
                page.locator('[data-v513-key=next]').click()
                assert difference.evaluate('(e)=>e===document.activeElement')
                page.locator('[data-v513-key="5"]').click()
                assert difference.input_value()=='5',difference.input_value()
                page.locator('[data-v513-key=close]').click()
            else:
                page.keyboard.type('12.34a');assert anamat.input_value()=='12.3',anamat.input_value()
                page.keyboard.press('ArrowRight');assert difference.evaluate('(e)=>e===document.activeElement')
                page.keyboard.type('5');assert difference.input_value()=='5',difference.input_value()
                page.keyboard.press('ArrowLeft'); assert anamat.evaluate('(e)=>e===document.activeElement')
                page.keyboard.type('1');assert anamat.input_value()=='1'
            page.locator('[data-v532-save]').click()
            page.wait_for_timeout(300)
            assert len(writes)==1,writes
            change=writes[0]['changes'][0];assert change['anamat']==('12.3' if mobile else '1') and change['difference']=='5'
            assert 'annual_interest_rate' not in change
            assert not errors,errors
            print('PASS farmer worksheet', 'mobile' if mobile else 'laptop',flush=True)
            ctx.close()
        browser.close()
