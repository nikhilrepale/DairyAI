"""Actual browser smoke test; no real payments or farmer messages.

Run: CHROMIUM_PATH=/path/to/chromium python frontend/tests/test_v514_home_browser.py
Optional DAIRYAI_SCREENSHOTS directory for rendered views.
"""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
DAY='2026-12-26'
FARMERS=[dict(id=12,code='12',name='दिलीप रेपाळे',center_id=1,center_name='निंभेरे',milk_category='COW1',active=True)]
OPER=dict(incoming_litres='10',outgoing_litres='10',incoming_amount='400',outgoing_amount='450',
          incoming_fat='3.5',incoming_snf='8.5',outgoing_fat='3.6',outgoing_snf='8.6',
          milk_margin='50',shifts={'morning':{'margin':'50'},'evening':{'margin':None}})
SUMMARY=dict(incoming_litres='0',incoming_amount='0',outgoing_litres='0',outgoing_amount='0',
             advance_outstanding='0',month_billed_interest='0',feed_sales_amount='0',feed_sales_quantities=[],
             pending_review_count=1,pending_sales_global_count=1,low_stock_count=0,operational=OPER)


def fixture(route):
    path=urlsplit(route.request.url).path
    if not path.startswith('/api/'):
        f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
        return route.fulfill(path=str(f)) if f.is_file() else route.fulfill(status=404,body='missing')
    data={}
    if path=='/api/auth/me':
        data={'role':'OWNER','user':{'id':1,'name':'Demo'},'dairy':{'id':1,'name':'Demo dairy'}}
    elif path=='/api/customers': data=FARMERS
    elif path.endswith('/centers'): data={'centers':[{'id':1,'name':'निंभेरे'}]}
    elif path=='/api/feed/products': data=[]
    elif path.endswith('/owner-summary'): data=SUMMARY
    elif path.endswith('/version'): data={'release':'514','pwa_release':'514','schema_ready':True}
    elif path.endswith('/pending-days'): data={'days':[],'total_pending':0}
    elif path.endswith('/pending-entries'): data={'rows':[],'total_pending':0,'next_cursor':None}
    elif path.endswith('/milk-sales/pending'): data={'rows':[],'total_pending':0,'next_cursor':None}
    elif path.endswith('/register-recent'): data={'rows':[],'count':0,'litres':'0','priced_count':0,'priced_amount':'0'}
    elif path.endswith('/progress'): data={'expected':1,'completed':0,'no_milk':0,'missing':[],'entry_count':0,'today_count':0,'remaining':1}
    elif path.endswith('/quantity-history'): data={'rows':[dict(farmer_id=12,date='2026-12-25',shift='morning',milk_type='cow',litres='3')]}
    elif path.endswith('/entry-lookup') or path.endswith('/existing'): data={'entry':None}
    elif path.endswith('/recent'): data={'last_three_days':[],'last_ten_days':[]}
    elif path.endswith('/preview'): data={'rate_per_litre':'40','amount':'800','chart_id':1}
    elif path.endswith('/centers-summary'): data={'centers':[]}
    elif path.endswith('/milk-sales/buyers'): data={'buyers':['Demo buyer']}
    elif path.endswith('/milk-sales'): data={'rows':[]}
    elif path.endswith('/today-counts'): data={'sales':0,'sales_pending':0}
    route.fulfill(json=data)


def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('CHROMIUM_PATH','/usr/bin/chromium'),args=['--no-sandbox'])
        for mobile,size in [(True,{'width':390,'height':844}),(False,{'width':1280,'height':900})]:
            context=browser.new_context(viewport=size,has_touch=mobile,is_mobile=mobile,locale='en-GB',service_workers='block')
            page=context.new_page()
            page.route('http://localhost:8765/**',fixture)
            page.add_init_script("""sessionStorage.setItem('dairyai_token','fixture');
                localStorage.setItem('dairyai_language','en');
                localStorage.setItem('dairyai-install-choice-v463-owner','later');""")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v514-home-profit').wait_for()
            page.wait_for_function("document.querySelector('.v514-home-profit').textContent.includes('50.00')")
            assert page.locator('.v514-task-pending').is_visible()
            for name in ['milk','milkSales']:
                card=page.locator('.v451-home-card[data-page="'+name+'"]')
                assert 'FAT' in card.inner_text() and 'SNF' in card.inner_text()
                assert 'Messages pending' not in card.inner_text()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            out=os.getenv('DAIRYAI_SCREENSHOTS')
            if out:
                Path(out).mkdir(parents=True,exist_ok=True)
                page.screenshot(path=str(Path(out)/('v514-home-'+('mobile' if mobile else 'laptop')+'.png')))
            page.locator('.v451-home-card[data-page="milk"]').click()
            page.locator('.v514-milk-menu button').first.wait_for()
            assert page.locator('.v514-milk-menu button').count()==3
            page.locator('[data-action=milkEntryOpen]').click()
            page.locator('#quickRoll').wait_for()
            assert page.locator('.v514-milk-menu').count()==0
            page.locator('#quickRoll').focus()
            if mobile:
                page.locator('[data-v513-key="1"]').click()
                page.locator('[data-v513-key="2"]').click()
                page.locator('[data-v513-key=next]').click()
                assert page.locator('.v513-entry-keypad:not([hidden])').count()==1
                assert page.locator('#quickLitres').get_attribute('inputmode')=='none'
            else:
                page.locator('#quickRoll').fill('12')
                page.locator('#quickRoll').press('Enter')
                assert page.locator('.v513-entry-keypad:not([hidden])').count()==0
            assert 'दिलीप' in page.locator('#quickName').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+1')
            if out:
                page.screenshot(path=str(Path(out)/('v514-register-'+('mobile' if mobile else 'laptop')+'.png')))
            context.close()
        browser.close()
    print('Actual mobile and laptop browser smoke passed')


if __name__=='__main__':
    main()
