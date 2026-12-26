"""Sandbox Chromium verifies the new owner navigation against isolated API fixtures."""
import datetime
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
PERIOD={'id':101,'start':'2026-12-11','end':'2026-12-20','status':'FINALIZED'}
BILL=dict(customer_id=1, has_activity=True, code='1',name='Farmer A',center_name='Main',litres='10',
          total_earnings='435',total_deductions='20',payable='415',payout='415',payout_method='BANK',start=PERIOD['start'],end=PERIOD['end'],milk_lines=[],bill_breakdown={'payable':'415','feed_register':[]})
SALARY=dict(id=3,year=2026,month=11,status='FINALIZED',total='12000',payment_date='2026-12-01',
            lines=[dict(id=4,employee_code='1',name='Staff A',base='12000',allowance='0',deduction='0',net='12000',
                        bank={'configured':True,'masked_account':'••••4321','ifsc':'ABCD0123456'})])

def main():
    with sync_playwright() as pw:
        for width in (390,1280):
            browser=pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/usr/bin/chromium'),args=['--no-sandbox','--single-process'])
            ctx=browser.new_context(viewport={'width':width,'height':844},service_workers='block')
            page=ctx.new_page()
            errors=[];page.on('pageerror',lambda error: errors.append(str(error)))
            final=False
            detail_requests=[]
            previews=[]
            bills=[{**BILL,'customer_id':i,'code':str(i),'name':f'Farmer {i}'} for i in range(1,61)]
            compact=[{k:v for k,v in b.items() if k not in ('milk_lines','bill_breakdown')} for b in bills]
            comparison={'start':'2026-12-01','end':'2026-12-10','rows':{'60':{'net':'9000','gross':'9020','deductions':'20'}}}
            bank_rows=[dict(customer_id=i,code=str(i),name=f'Farmer {i}',mode='NEFT',debit_account_masked='••••1000',beneficiary_account_masked='••••4321',ifsc='ABCD0123456',amount='415',mobile_masked='') for i in range(1,61)]

            def route(r):
                nonlocal final
                u=urlsplit(r.request.url);path=u.path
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
                elif path.endswith('/billing/preview'):
                    previews.append(u.query)
                    data={'status':'FINALIZED' if final else 'DRAFT','period_id':101 if final else None,'totals':{'total_earnings':'26100','total_deductions':'1200','payable':'24900'},'start':PERIOD['start'],'end':PERIOD['end'],'bill_count':60,'bills':compact,'compact':True,'settlement_issues':[],'unreconciled_v3_count':0,'pending_scan_count':0,'comparison':comparison}
                elif path.endswith('/payouts/draft-columns'):
                    ids=parse_qs(u.query).get('ids',[''])[0].split(',')
                    data={'columns':[['Mode','payment_mode'],['AMOUNT','amount'],['Account','account'],['Date','payment_date']],'date_format':'DD-MM-YYYY','rows':{i:['NEFT','','••••4321',''] for i in ids}}
                elif path.endswith('/payouts/FARMER/101/review') or path.endswith('/payouts/SALARY/3/review'):data={'managed':False}
                elif path.endswith('/billing/draft/bill'):
                    fid=int(parse_qs(u.query)['customer_id'][0]);detail_requests.append(fid);data=bills[fid-1]
                elif '/billing/101/bill/' in path:
                    fid=int(path.split('/')[-1]);detail_requests.append(fid);data=bills[fid-1]
                elif path.endswith('/billing/finalize'):
                    final=True;data={'period_id':101,'bill_count':60}
                elif path.endswith('/billing/milk-margin'):data={'margin':'25.00','pending_sales':0,'pending_purchase':0,'complete':True}
                elif path.endswith('/platform-fees/pending'):data={'dairy_pricing':[],'farmer_overrides':[]}
                elif path.endswith('/bank/billing/101/preview'):data={'period_id':101,'start':PERIOD['start'],'end':PERIOD['end'],'total':'24900','cash_total':'0','preview_rows':bank_rows,'farmer_transfers':[{'customer_id':i,'amount':'415'} for i in range(1,61)],'platform_transfers':[],'cash':[],'missing':[],'can_export':True,'ready':60,'subscription_due':'0.00'}
                elif path.endswith('/payroll/runs'):data={'runs':[SALARY]}
                elif path.endswith('/payroll/runs/3'):data=SALARY
                return r.fulfill(json=data)
            page.route('http://localhost:8765/**',route)
            page.add_init_script("sessionStorage.setItem('dairyai_token','fixture');localStorage.setItem('dairyai_language','en');localStorage.setItem('dairyai-install-choice-v463-owner','later');")
            page.clock.set_fixed_time(datetime.datetime(2026,12,24,12))
            page.goto('http://localhost:8765/owner/')
            page.locator('.v451-home-grid').wait_for(timeout=15000)
            page.evaluate("async()=>{Object.assign(state,{start:'2026-12-11',end:'2026-12-20'});await go('billing')}")
            page.locator('#bankExcelTable').wait_for()
            page.wait_for_function("document.querySelector('#bankExcelTable').textContent.includes('4321')")
            assert page.locator('#bankExcelTable tbody tr').count()==25
            assert 'Farmer 60' in page.locator('#bankExcelTable tbody tr').first.inner_text()
            assert page.locator('#bankExcelTable tbody tr').first.evaluate("el=>el.classList.contains('v502-payment-warning')")
            assert page.locator('[data-action="v502LegacyFarmerHandoff"]').count()==0
            assert page.locator('[data-action="finalizeBills"]').is_enabled()
            page.locator('#bankExcelTable [data-detail]').first.click()
            page.locator('#dialog').wait_for()
            assert 'Farmer 60' in page.locator('#dialog').inner_text()
            page.keyboard.press('Escape')
            page.locator('[data-next]').click()
            assert '26–50 / 60' in page.locator('.v499-pagination').inner_text()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            # The first three columns fit the mobile viewport.
            assert page.locator('.v502-payment-scroll').evaluate("(s)=>s.querySelector('thead th:nth-child(3)').getBoundingClientRect().right <= s.getBoundingClientRect().right+2") if width<400 else True
            page.locator('[data-action="v495BillView"][data-kind="pdf"]').click()
            page.locator('#v496PdfSearch').wait_for()
            assert '25' in page.locator('.v496-margin').inner_text()
            assert page.locator('#v496PdfAll').is_disabled()
            page.locator('#v496PdfSearch').fill('Farmer 60')
            page.wait_for_function("document.querySelector('#v496Receipt').textContent.includes('Farmer 60')")
            page.evaluate("ownerPageBack()")
            page.locator('#bankExcelTable').wait_for()
            assert '26–50 / 60' in page.locator('.v499-pagination').inner_text()
            page.on('dialog',lambda d:d.accept())
            page.locator('[data-action="finalizeBills"]').click()
            page.locator('[data-action="v502LegacyFarmerHandoff"]').wait_for()
            assert final
            assert '4321' in page.locator('#bankExcelTable').inner_text()
            assert page.locator('#bankExcelTable tbody tr').count()==25
            assert page.locator('[data-action="v502LegacyFarmerHandoff"]').is_enabled()
            assert page.locator('#bankExcelTable thead th').count()==21
            page.locator('.v499-bank-tools button').click()
            page.wait_for_function("document.querySelector('.v502-payment-scroll').scrollLeft > 0")
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            page.locator('[data-action="v495BillView"][data-kind="pdf"]').click()
            page.locator('#v496PdfAll').wait_for()
            assert page.locator('#v496PdfAll').is_enabled()
            assert all('compact=true' in p for p in previews)
            page.evaluate("go('payroll')")
            page.locator('#bankExcelTable').wait_for()
            assert 'Staff A' in page.locator('#bankExcelTable').inner_text()
            page.locator('[data-action="v495SalaryView"][data-kind="pdf"]').click()
            page.locator('#v496PdfPosition').wait_for()
            assert 'Staff A' in page.locator('#v496PdfPosition').inner_text()
            assert page.locator('#v496PdfAll').is_enabled()
            assert not errors,errors
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            ctx.close()
            browser.close()

if __name__=='__main__':main()
