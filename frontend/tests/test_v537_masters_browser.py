"""Actual owner UI on laptop and touch mobile, with isolated stateful master APIs."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright
from test_v536_accounts_advance_browser import route as old_route, DEALER
from test_v533_register_browser import PRODUCTS, FARMERS, DAY

class MasterAPI:
    def __init__(self):
        self.products = [dict(p) for p in PRODUCTS]
        self.dealers = [dict(DEALER)]
        self.writes = []

    def route(self, r):
        path = urlsplit(r.request.url).path
        if path in ('/api/feed/products', '/api/feed/dealers') and r.request.method == 'POST':
            body = r.request.post_data_json
            self.writes.append((path, body))
            if path.endswith('/products'):
                row = dict(id=99, name=body['product_name'], product_name=body['product_name'],
                           unit=body['unit'], available_quantity='0', purchase_price='0', selling_price='0')
                self.products.append(row)
            else:
                row = dict(id=99, name=body['name'], opening_balance=body['opening_balance'],
                           opening_date=body['opening_date'], balance=body['opening_balance'])
                self.dealers.append(row)
            return r.fulfill(json=row)
        if path == '/api/feed/products':
            return r.fulfill(json=self.products)
        if path == '/api/feed/dealers':
            return r.fulfill(json=self.dealers)
        if path == '/api/feed/accounts':
            return r.fulfill(json=dict(dealers=self.dealers, dealer_due='12000'))
        if path == '/api/customers':
            return r.fulfill(json=FARMERS)
        if path.endswith('/advances/register/quote'):
            return r.fulfill(json=dict(outstanding='10000', interest=dict(rate='5', basis='ANNUAL')))
        return old_route(r)

def capture(page, name):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth + 2')
    out = os.getenv('DAIRYAI_SCREENSHOTS')
    if out:
        Path(out).mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(Path(out)/('v537-'+name+'.png')))

if __name__ == '__main__':
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path=os.environ['CHROMIUM_PATH'], args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False,True):
            tag='mobile' if mobile else 'laptop'
            api=MasterAPI()
            ctx=b.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},
                              has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page()
            errors=[]
            page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://localhost:8765/**',api.route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v543-owner','later');")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-card[data-page="feed"]').click()
            page.locator('.v537-feed-home').wait_for()
            assert page.locator('.v537-feed-home button').count()==4
            capture(page,'feed-home-'+tag)
            page.locator('[data-value=feedTypes]').click()
            page.locator('#v537MasterGrid tbody tr').first.wait_for()
            capture(page,'feed-types-'+tag)
            page.locator('#v537MasterSearch').fill('Kandi')
            assert page.locator('#v537MasterGrid tbody tr').count()==1
            page.locator('[data-value=newFeedType]').click()
            page.locator('#fpName').fill('नवीन खाद्य')
            capture(page,'add-feed-type-'+tag)
            page.locator('#v537MasterForm button[type=submit]').click()
            page.locator('#v537MasterGrid tbody').get_by_text('नवीन खाद्य').wait_for()
            page.evaluate("go('feed',{feedTab:'landing'})")
            page.locator('[data-value=dealers]').click()
            page.locator('#v537MasterGrid tbody').get_by_text('Demo Traders').wait_for()
            capture(page,'dealers-'+tag)
            page.locator('[data-value=newDealer]').click()
            page.locator('#v513DealerName').fill('नवीन व्यापारी')
            capture(page,'add-dealer-'+tag)
            page.locator('#v537MasterForm button[type=submit]').click()
            page.locator('#v537MasterGrid tbody').get_by_text('नवीन व्यापारी').wait_for()
            assert len(api.writes)==2 and api.writes[0][1]=={'product_name':'नवीन खाद्य','unit':'BAG'}
            assert api.writes[1][1]['name']=='नवीन व्यापारी'
            page.evaluate("go('feed',{feedTab:'purchaseSetup'})")
            page.locator('#v521PurchaseSetup').wait_for()
            assert page.locator('#v521AddDealer,#v513AddDealer').count()==0
            capture(page,'purchase-setup-'+tag)
            page.evaluate("go('advances')")
            page.locator('[data-advance-tab=issue]').click()
            page.locator('#v500AdvanceRoll').evaluate("(e)=>{e.value='1';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            # Use the actual centre from the fixture; name output must not repeat it.
            page.locator('#v500AdvanceName').get_by_text(FARMERS[0]['name'],exact=True).wait_for()
            page.locator('#v500AdvanceAmount').evaluate("(e)=>{e.value='5000';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            page.locator('#v500AdvanceQuote').get_by_text('₹15,000',exact=True).wait_for()
            capture(page,'advance-issue-'+tag)
            page.evaluate("v500AdvanceReset();v500Advance.tab='hub';go('advances')")
            page.locator('[data-advance-tab=repay]').click()
            page.locator('#v500AdvanceRoll').evaluate("(e)=>{e.value='1';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            page.locator('#v500AdvanceName').get_by_text(FARMERS[0]['name'],exact=True).wait_for()
            page.locator('#v500AdvanceAmount').evaluate("(e)=>{e.value='1000';e.dispatchEvent(new Event('input',{bubbles:true}));}")
            page.locator('#v500AdvanceQuote').get_by_text('₹9,000',exact=True).wait_for()
            capture(page,'advance-repay-'+tag)
            assert not errors, errors
            print('PASS v537 owner masters and advance',tag,flush=True)
            ctx.close()
        b.close()
