"""Real Chromium owner UI: receipt history, grouped trader ledger and advance tabs.

All APIs use isolated data. No real financial transaction or notification is sent.
"""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from playwright.sync_api import sync_playwright
from test_v533_register_browser import route as base_route, DAY
from test_v514_home_browser import FARMERS

REF='v516batch-demo'
SETTINGS=dict(allowed=['installment_total','annual_interest_rate'],expected='a'*64,values=dict(installment_total='1000',annual_interest_rate='5'),interest_rate='5',interest_basis='ANNUAL')
IDENT=dict(customer_id=12,code='12',name='दिलीप रेपाळे',center_name='निंभेरे',center_id=1,active=True,settings=SETTINGS)
ADV=dict(**IDENT,start='2026-12-21',end='2026-12-31',opening='11000',issued='0',cash_repaid='1000',bill_repaid='0',actual_due=None,actual_interest=None,balance='10000',projected_due='1000',projected_repaid='1000',projected_interest='45.5',projected_balance='9000',status='ESTIMATE',reconciled=True)
DEALER=dict(id=1,name='Demo Traders',purchases='32000',paid='20000',balance='12000',opening_balance='0',opening_date=None)
RECEIPT=dict(receipt=REF,dealer_id=1,dealer_name='Demo Traders',purchase_date=DAY,count=2,total='32000',paid='20000',due='12000',credit='0',items=[dict(name='Kandi',quantity='10'),dict(name='Hira',quantity='10')],lines=[dict(product_name='Kandi',quantity='10',purchase_rate='1200',amount='12000'),dict(product_name='Hira',quantity='10',purchase_rate='2000',amount='20000')],payments=[dict(id=1,paid_on=DAY,method='CASH',amount='20000')])

def route(r):
    path=urlsplit(r.request.url).path
    if path.endswith('/version'):return r.fulfill(json={'release':'536','pwa_release':'536','schema_ready':True})
    if path=='/api/customers':return r.fulfill(json=FARMERS)
    if path.endswith('/advances/worksheet'):
        return r.fulfill(json={'rows':[ADV], 'projection_partial':False})
    if path.endswith('/advances/register'):
        return r.fulfill(json={'outstanding':'10000','rows':[dict(id=1,customer_id=12,date=DAY,kind='repay',amount='1000',editable=False)]})
    if path.endswith('/purchase-register/history'):
        return r.fulfill(json={'receipts':[RECEIPT],'total':'32000'})
    if path.endswith('/receipts/'+REF):
        return r.fulfill(json=RECEIPT)
    if path=='/api/feed/accounts':
        return r.fulfill(json=dict(dealers=[DEALER],dealer_due='12000',purchase_total='32000'))
    if path=='/api/feed/dealers/1/ledger':
        return r.fulfill(json=dict(dealer=DEALER,opening_at_start='0',opening_adjustment='0',term_purchases='32000',term_paid='20000',purchases=[dict(id=1,receipt=REF,date=DAY,product='Kandi',quantity='10',amount='12000'),dict(id=2,receipt=REF,date=DAY,product='Hira',quantity='10',amount='20000')],payments=[dict(id=1,date=DAY,amount='12000',method='CASH',purchase_id=1,transaction_key='same'),dict(id=2,date=DAY,amount='8000',method='CASH',purchase_id=2,transaction_key='same')]))
    return base_route(r)

def capture(page,name):
    assert page.evaluate('document.documentElement.scrollWidth<=innerWidth+2')
    out=os.getenv('DAIRYAI_SCREENSHOTS')
    if out:
        Path(out).mkdir(exist_ok=True,parents=True)
        page.screenshot(path=str(Path(out)/('v536-'+name+'.png')))

if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ['CHROMIUM_PATH'],args=['--no-sandbox','--disable-dev-shm-usage'])
        for mobile in (False,True):
            tag='mobile' if mobile else 'laptop'
            ctx=browser.new_context(viewport={'width':390 if mobile else 1440,'height':844 if mobile else 900},has_touch=mobile,is_mobile=mobile,service_workers='block')
            page=ctx.new_page();errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','mr');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-card[data-page="advances"]').click()
            page.locator('#v536AdvanceHubSummary').get_by_text('₹10,000').wait_for()
            capture(page,'advance-hub-'+tag)
            page.locator('[data-advance-tab=history]').click()
            page.locator('.v532-sheet tbody tr').wait_for()
            assert page.locator('#v532Transactions').count()==0
            capture(page,'advances-farmers-'+tag)
            if mobile: assert not page.locator('.v532-sheet tbody td').nth(3).is_visible()
            page.locator('[data-v532-farmer]').click()
            page.locator('[data-v536-term]').wait_for()
            capture(page,'advance-term-history-'+tag)
            page.locator('[data-v536-term]').click()
            page.locator('.v532-sheet tbody').get_by_text('₹1,000').wait_for()
            page.evaluate("go('feed',{feedTab:'purchaseHistory'})")
            page.locator('[data-v519-receipt]').wait_for()
            # An unfinished draft must not block read-only history.
            page.evaluate("v516PatchPurchase({input:{quantity:'2'}})")
            page.locator('[data-v519-receipt]').click()
            page.locator('.v536-receipt-detail').get_by_text('Demo Traders').wait_for()
            assert page.locator('#v536ReceiptEdit').count()==0
            assert page.evaluate("v516Purchase().input.quantity")=='2'
            capture(page,'receipt-detail-'+tag)
            page.locator('#dialog [data-action=close]').click()
            page.evaluate("v516PatchPurchase({input:{}});go('feed',{feedTab:'accounts'})")
            page.locator('[data-v520-dealer]').click()
            page.locator('[data-v536-ledger-kind="1"]').wait_for()
            assert page.locator('[data-v536-ledger-kind="1"]').count()==1
            assert page.locator('[data-v536-ledger-kind="2"]').count()==1
            assert '₹12,000' in page.locator('[data-v536-ledger-kind="2"]').inner_text()
            capture(page,'trader-ledger-'+tag)
            page.locator('#v520DealerPayment').click()
            # Native field is keyboard-managed on mobile.
            field=page.locator('#v513DealerAmount')
            if mobile:
                field.focus()
                for key in '500':page.locator('[data-v513-key="'+key+'"]').click()
                page.locator('[data-v513-key=close]').click()
            else: field.fill('500')
            assert '₹11,500' in page.locator('#v513DealerPayForm .v518-summary').inner_text()
            capture(page,'trader-payment-'+tag)
            assert not errors,errors
            print('PASS v536 owner',tag,flush=True)
            ctx.close()
        browser.close()
