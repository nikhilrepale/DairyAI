"""Sandbox Chromium verifies the new owner navigation against isolated API fixtures."""
import datetime
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
PERIOD={'id':101,'start':'2026-12-21','end':'2026-12-31','status':'FINALIZED'}
BILL=dict(customer_id=1, has_activity=True, code='1',name='Farmer A',center_name='Main',litres='10',
          total_earnings='435',total_deductions='20',payable='415',payout='415',payout_method='BANK',start=PERIOD['start'],end=PERIOD['end'],milk_lines=[],bill_breakdown={'payable':'415','feed_register':[]})
SALARY=dict(id=3,year=2026,month=11,status='FINALIZED',total='12000',payment_date='2026-12-01',
            lines=[dict(id=4,employee_code='1',name='Staff A',base='12000',allowance='0',deduction='0',net='12000',
                        bank={'configured':True,'masked_account':'••••4321','ifsc':'ABCD0123456'})])

def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path='/usr/bin/chromium',args=['--no-sandbox'])
        for width in (390,1280):
            ctx=browser.new_context(viewport={'width':width,'height':844},service_workers='block')
            page=ctx.new_page()
            errors=[];page.on('pageerror',lambda error: errors.append(str(error)))
            final=False
            def route(r):
                path=urlsplit(r.request.url).path
                if not path.startswith('/api/'):
                    f=ROOT/('index.html' if path in ('/','/owner/') else path.lstrip('/'))
                    return r.fulfill(path=str(f)) if f.is_file() else r.fulfill(status=404,body='missing')
                data={}
                if path=='/api/auth/me':data={'role':'OWNER','user':{'id':2,'name':'Fixture'},'dairy':{'id':1,'name':'Test dairy'}}
                elif path=='/api/customers':data=[]
                elif path.endswith('/centers'):data={'centers':[]}
                elif path=='/api/feed/products':data=[]
                elif path.endswith('/billing/history'):data=[PERIOD] if final else []
                elif path.endswith('/owner-summary'):data={'incoming_litres':60,'incoming_amount':2520,'outgoing_litres':0,'outgoing_amount':0,'milk_margin':0,'advance_outstanding':0,'month_billed_interest':0,'feed_sales_amount':0,'feed_sales_quantities':[],'pending_review_count':0,'low_stock_count':0}
                elif path.endswith('/billing/preview'):data={'status':'FINALIZED' if final else 'DRAFT','period_id':101 if final else None,'totals':{'total_earnings':'435','total_deductions':'20','payable':'415'},'start':PERIOD['start'],'end':PERIOD['end'],'bill_count':1,'bills':[BILL],'settlement_issues':[],'unreconciled_v3_count':0,'pending_scan_count':0}
                elif path.endswith('/billing/milk-margin'):data={'margin':'25.00','pending_sales':0,'pending_purchase':0,'complete':True}
                elif path.endswith('/platform-fees/pending'):data={'dairy_pricing':[],'farmer_overrides':[]}
                elif path.endswith('/bank/billing/101/preview'):data={'period_id':101,'start':PERIOD['start'],'end':PERIOD['end'],'total':'415','cash_total':'0','preview_rows':[dict(customer_id=1,code='1',name='Farmer A',mode='NEFT',debit_account_masked='••••1000',beneficiary_account_masked='••••4321',ifsc='ABCD0123456',amount='415',mobile_masked='')],'farmer_transfers':[{'customer_id':1,'amount':'415'}],'platform_transfers':[],'cash':[],'missing':[],'can_export':True}
                elif path.endswith('/payroll/runs'):data={'runs':[SALARY]}
                elif path.endswith('/payroll/runs/3'):data=SALARY
                return r.fulfill(json=data)
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
            page.clock.set_fixed_time(datetime.datetime(2026,12,24,12))
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-grid').wait_for(timeout=15000)
            page.evaluate("async()=>{Object.assign(state,{start:'2026-12-21',end:'2026-12-31'});await go('billing')}")
            page.locator('.v495-payment-card').first.wait_for()
            assert page.locator('.v495-payment-card').count()==2
            assert page.locator('.v495-payment-card [data-action="v495BankDownload"]').count()==0
            page.locator('[data-action="v495BillView"][data-kind="excel"]').click()
            page.locator('.v496-margin').wait_for()
            assert '25' in page.locator('.v496-margin').inner_text()
            page.locator('#settlementColumns').wait_for()
            page.evaluate("ownerPageBack()")
            page.locator('.v495-payment-card').first.wait_for()
            page.locator('[data-action="v495BillView"][data-kind="pdf"]').click()
            page.locator('#v496PdfSearch').wait_for()
            assert page.locator('#v496PdfAll').is_disabled()
            page.locator('#v496PdfSearch').fill('1')
            assert 'Farmer A' in page.locator('#v496PdfPosition').inner_text()
            final=True
            page.evaluate("go('billing')")
            page.locator('[data-action="v495BillView"][data-kind="excel"]').click()
            page.locator('[data-action="v495BillView"][data-kind="bank"]').wait_for()
            page.locator('[data-action="v495BillView"][data-kind="bank"]').click()
            page.locator('#bankExcelTable').wait_for()
            assert '4321' in page.locator('#bankExcelTable').inner_text()
            page.evaluate("ownerPageBack()")
            page.locator('#settlementColumns').wait_for()
            page.evaluate("ownerPageBack()")
            page.locator('[data-action="v495BillView"][data-kind="pdf"]').click()
            page.locator('#v496PdfAll').wait_for()
            assert page.locator('#v496PdfAll').is_enabled()
            page.evaluate("go('payroll')")
            page.locator('[data-action="v495SalaryView"][data-kind="pdf"]').click()
            page.locator('#v496PdfPosition').wait_for()
            assert 'Staff A' in page.locator('#v496PdfPosition').inner_text()
            assert page.locator('#v496PdfAll').is_enabled()
            assert not errors,errors
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            ctx.close()
        browser.close()

if __name__=='__main__':main()
