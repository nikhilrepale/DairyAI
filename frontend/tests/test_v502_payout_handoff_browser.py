"""Isolated bank handoff: test the UI and state changes without contacting a bank."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]

def main():
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/tmp/chromium'),args=['--no-sandbox','--single-process'])
        page=browser.new_page(viewport={'width':360,'height':844},accept_downloads=True)
        errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
        page.set_content('<meta name="viewport" content="width=device-width"><div id="host"></div>')
        page.add_style_tag(path=str(ROOT/'payout-workspace.css'))
        page.add_script_tag(path=str(ROOT/'payout-workspace.js'))
        page.evaluate("""async()=>{
          window.calls=[];window.redirects=[];window.details=[];window.generated=false;window.downloaded=false;window.submitted=false;
          const columns=[['Mode','payment_mode'],['AMOUNT','amount'],['Account','account'],['Date','payment_date'],['Ref','reference']];
          const row={code:'1',name:'Farmer With A Long Name',customer_id:1,farmer_id:1,amount:'120000.00',file_cells:['NEFT','120000.00','••••1234','','']};
          window.confirm=()=>true;window.open=()=>({opener:null,location:{set href(x){redirects.push(x)}},close(){}});
          window.fetch=async(path,opt)=>{calls.push([path,opt.method]);downloaded=true;return new Response(new Blob(['synthetic bank file']),{status:200});};
          const batch=()=>({id:7,source_kind:'FARMER',source_id:1,bank:'ICICI',portal:'https://example.invalid/bank',filename:'fixture.xlsx',status:submitted?'AWAITING_RESULT':'AWAITING_BANK_UPLOAD',count:1,total:'120000.00',paid_amount:'0',payment_date:'2026-12-25',downloaded,submitted,retry_count:0,counts:submitted?{SUBMITTED:1}:{GENERATED:1},columns,row_count:1,rows:[{...row,reference:'DAFIXTURE',file_cells:['NEFT','120000.00','••••1234','25-12-2026','DAFIXTURE'],status:submitted?'SUBMITTED':'GENERATED'}]});
          const api=async(path,method,body)=>{calls.push([path,method,body]);if(path.includes('/review'))return {managed:true,enabled:true,bank:'ICICI',count:1,total:'120000.00',cash_total:'0',subscription_due:'0',warning_count:0,missing_count:0,can_create:true,digest:'x'.repeat(64),columns,matched_count:1,rows:[row],batches:generated?[batch()]:[]};if(path.endsWith('/create')){generated=true;return batch();}if(path.endsWith('/submitted')){submitted=true;return batch();}if(path.includes('/batches/7?'))return batch();throw Error(path)};
          await DairyAIPayouts.mountOwner(document.querySelector('#host'),{api,t:(m,e)=>e,money:n=>'₹'+Number(n).toLocaleString('en-IN',{minimumFractionDigits:2}),id:1,kind:'FARMER',date:()=> '2026-12-25',valid:()=>true,token:()=> 'fixture',detail:r=>details.push(r.customer_id),warning:()=>({warning:true,delta:5000})});
        }""")
        page.locator('.v502-payment-grid').wait_for()
        assert page.locator('.v502-payment-grid thead th').count()==7
        assert page.locator('.v502-payment-warning').count()==1
        assert page.locator('.v502-payment-grid tbody [data-detail]').first.is_visible()
        page.locator('[data-detail]').first.click()
        assert page.evaluate('details')==[1]
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
        assert page.locator('.v502-payment-scroll').evaluate("(s)=>s.querySelector('thead th:nth-child(3)').getBoundingClientRect().right<=s.getBoundingClientRect().right+2")
        page.locator('[data-p=create]').click()
        page.locator('[data-p=submitted]').wait_for()
        assert page.evaluate("calls.filter(x=>x[0].endsWith('/create')).length")==1
        assert page.evaluate("calls.filter(x=>x[0].endsWith('/file')).length")==1
        assert page.evaluate('redirects')==['https://example.invalid/bank']
        assert 'Awaiting bank upload' in page.locator('.vp-tag').inner_text()
        assert page.locator('[data-p=submitted]').is_enabled()
        page.locator('[data-p=submitted]').click()
        page.wait_for_function("document.querySelector('.vp-tag').textContent.includes('Awaiting bank result')")
        assert 'Submitted' in page.locator('.v502-payment-grid').inner_text()
        assert not errors, errors
        browser.close()
    print('v502 tracked payout: masked file preview, one-click create/download/redirect, and correct pending status verified')
if __name__=='__main__':main()
