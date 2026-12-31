"""Isolated owner/collector smoke tests in Chromium, no live financial data."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
FARMERS = [
    dict(id=1, code='1', name='Farmer One', center_id=1, center_name='Main', active=True, milk_category='COW1', payout_method='CASH'),
    dict(id=2, code='10', name='Farmer Ten', center_id=1, center_name='Main', active=True, milk_category='COW1', payout_method='CASH'),
]
PRODUCTS = [dict(id=i, product_name=name, unit='BAG', selling_price='150', purchase_price='100',
                 stock_quantity='100', sales_count=count, active=True)
            for i, name, count in [(1,'Low',1),(2,'High',15),(3,'Medium',9),(4,'Common',7),(5,'Rare',0)]]
DAY = '2026-12-25'


def main():
    with sync_playwright() as pw:
        for width in (360,1280):
            browser = pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/tmp/chromium'), args=['--no-sandbox','--single-process'])
            ctx=browser.new_context(viewport={'width':width,'height':844}, service_workers='block')
            page=ctx.new_page()
            errors=[];page.on('pageerror',lambda e:errors.append(e.stack))
            rows=[];writes=[];sale_writes=[]
            def route(r):
                u=urlsplit(r.request.url);path=u.path;q=parse_qs(u.query)
                if not path.startswith('/api/'):
                    f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
                    return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
                data={}
                if path=='/api/auth/me':data={'role':'OWNER','user':{'id':2,'name':'Fixture'},'dairy':{'id':1,'name':'Test dairy'}}
                elif path=='/api/customers':data=FARMERS
                elif path.endswith('/centers'):data={'centers':[{'id':1,'name':'Main'}]}
                elif path=='/api/feed/products':data=PRODUCTS
                elif path.endswith('/owner-summary'):data={'incoming_litres':60,'incoming_amount':2520,'outgoing_litres':0,'outgoing_amount':0,'milk_margin':0,'advance_outstanding':0,'month_billed_interest':0,'feed_sales_amount':0,'feed_sales_quantities':[],'pending_review_count':0,'low_stock_count':0}
                elif path.endswith('/advances/register/quote'):data={'interest':{'rate':'12','basis':'ANNUAL'},'outstanding':'10000'}
                elif path.endswith('/advances/register'):
                    data={'rows':[x for x in rows if q['start'][0]<=x['date']<=q['end'][0] and (not q.get('customer_id') or str(x['customer_id'])==q['customer_id'][0])],'outstanding':'10000'}
                elif path.endswith('/advances/register/issue') or path.endswith('/advances/register/repay'):
                    body=r.request.post_data_json;writes.append(body);kind=path.split('/')[-1]
                    rows.append({'id':len(rows)+1,'kind':kind,'customer_id':body['customer_id'],'amount':body.get('principal',body.get('amount')),'date':body.get('advance_date',body.get('paid_on')),'installment':body.get('installment','0'),'editable':True})
                    data={'id':len(rows),'outstanding':'10000'}
                elif path=='/api/feed/sales' and r.request.method=='POST':
                    sale_writes.append(r.request.post_data_json);data={'sale':{'id':1},'created':True}
                elif path.endswith('/owner/term-ledger/feed'):data={'rows':[],'pending_count':0,'next_offset':None}
                elif path.endswith('/feed/dashboard'):data={'products':[],'low_stock_alerts':[],'today_sales':'0','today_purchases':'0'}
                elif path.endswith('/milk-sales'):
                    data={'rows':[{'id':1,'version':1,'buyer':'Test buyer','dispatch_date':DAY,'shift':'morning','milk_type':'cow','litres':'23','fat':'3.5','snf':'8.5','rate_per_litre':'40','amount':'920','approval_status':'PENDING','term_locked':False}]}
                elif path.endswith('/quantity-warning'):data={'warning':False}
                elif path.endswith('/today-counts'):data={'feed':0,'milk':0}
                elif path.endswith('/billing/history'):data=[]
                return r.fulfill(json=data)
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v543-owner','later');")
            import datetime
            page.clock.set_fixed_time(datetime.datetime(2026,12,25,12))
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-grid').wait_for(timeout=15000)
            page.evaluate("go('advances')")
            page.locator('#v500AdvanceRoll').wait_for()
            page.locator('#v500AdvanceRoll').fill('10')
            page.locator('#v500AdvanceRoll').press('Enter')
            page.wait_for_function("document.querySelector('#v500AdvanceName').textContent.includes('Farmer Ten')")
            page.wait_for_function("document.querySelector('#v500AdvanceQuote').textContent.includes('12%')")
            page.locator('#v500AdvanceAmount').fill('5000')
            page.locator('#v500Installment').fill('1000')
            page.locator('#v500AdvanceForm button[type=submit]').click()
            page.wait_for_function("document.querySelector('#v500AdvanceRoll').value === ''")
            assert writes[0]['customer_id']==2
            page.locator('[data-advance-tab=repay]').click()
            page.locator('#v500AdvanceRoll').fill('1')
            page.locator('#v500AdvanceRoll').press('Enter')
            page.wait_for_function("document.querySelector('#v500AdvanceQuote').textContent.includes('Outstanding')")
            page.locator('#v500AdvanceAmount').fill('1000')
            page.locator('#v500AdvanceForm button[type=submit]').click()
            page.wait_for_function("document.querySelector('#v500AdvanceRoll').value === ''")
            assert writes[1]['customer_id']==1
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            page.evaluate("go('feed')")
            page.locator('.v509-feed-card[data-value=sales]').click()
            page.locator('#feedQuickForm .v500-product-chips').wait_for()
            assert page.locator('#feedQuickForm .v500-product-chips [data-product]').all_text_contents()==['High','Medium','Common']
            page.locator('#feedQuickForm [data-more-products]').click()
            page.locator('#feedQuickForm .v509-product-search').fill('Rare')
            page.locator('#feedQuickForm .v509-catalog-results button').click()
            assert page.locator('#feedQuickProduct').input_value()=='5'
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            page.locator('[data-action=feedTab][data-value=history]').click()
            page.locator('[data-feed-history-day]').first.wait_for()
            page.locator('[data-feed-history-day]').first.click()
            page.locator('#v487FeedBatch [data-field=roll]').wait_for()
            page.locator('#v500FeedHistoryBack').click()
            page.locator('.v509-feed-header [data-value=sales]').click()
            page.locator('.v509-feed-header [data-value=landing]').click()
            page.locator('.v509-feed-card[data-value=purchaseHub]').click()
            page.locator('.v520-hero-action[data-value=purchaseSetup]').click()
            page.locator('#v521PurchaseDealer').select_option(index=1)
            page.locator('#v521OpenRegister').click()
            page.locator('#stockQuickForm .v500-product-chips').wait_for()
            assert page.locator('#stockQuickForm .v500-product-chips [data-product]').all_text_contents()==['High','Medium','Common']
            page.evaluate("async()=>{await go('milkSales');saleUI.day='2026-12-25';await milkSaleCheck()}")
            page.locator('.v500-sale-card').wait_for()
            assert page.locator('.v500-sale-card [data-sale-review]').count()==2
            assert page.locator('.v500-sale-card .v486-delete').count()==1
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            assert not errors, errors
            ctx.close()
            browser.close()
    print('v500 owner advances, repayments, feed ranking/history and compact sale review verified at 360px and 1280px')


if __name__=='__main__':main()
