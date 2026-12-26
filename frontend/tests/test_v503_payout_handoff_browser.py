"""Exercise all four fixed-bank handoffs and result UI with synthetic, offline data."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT=Path(__file__).resolve().parents[1]
BANKS={
    'ICICI':'https://nextcbi.icici.bank.in/',
    'AXIS':'https://nfc.axis.bank.in/',
    'SBI':'https://yonobusiness.sbi.bank.in/',
    'HDFC':'https://corpssl.hdfc.bank.in/EnetSSL/',
}


def main():
    with sync_playwright() as pw:
        for index,(bank,url) in enumerate(BANKS.items()):
            browser=pw.chromium.launch(executable_path=os.environ.get('DAIRYAI_CHROMIUM','/tmp/chromium'),args=['--no-sandbox','--single-process'])
            page=browser.new_page(viewport={'width':360 if index%2==0 else 1280,'height':844},accept_downloads=True)
            errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
            # Never navigate to real banking sites. Only assert the generated direct link.
            page.route('https://**/*',lambda route:route.abort())
            page.set_content('<meta name="viewport" content="width=device-width"><div id="host"></div>')
            page.add_style_tag(path=str(ROOT/'payout-workspace.css'))
            page.add_script_tag(path=str(ROOT/'payout-workspace.js'))
            page.evaluate("""async({bank,url})=>{
              window.calls=[];window.redirects=[];window.shared=[];window.generated=false;window.downloaded=false;window.submitted=false;
              const columns=[['Mode','payment_mode'],['Amount','amount'],['Account','account'],['Ref','reference']];
              const rows=[{id:11,code:'1',name:'Farmer One',farmer_id:1,amount:'10000.00',reference:'DAEXAMPLE11',status:'GENERATED',file_cells:['NEFT','10000.00','••••1234','DAEXAMPLE11']},
                          {id:12,code:'2',name:'Farmer Two',farmer_id:2,amount:'120000.00',reference:'DAEXAMPLE12',status:'GENERATED',file_cells:['NEFT','120000.00','••••4321','DAEXAMPLE12']}];
              window.confirm=()=>true;window.open=()=>({opener:null,location:{set href(x){redirects.push(x)}},close(){}});
              Object.defineProperty(navigator,'canShare',{configurable:true,value:({files})=>files.length===1});
              Object.defineProperty(navigator,'share',{configurable:true,value:async({files})=>{shared.push({name:files[0].name,size:files[0].size});}});
              window.fetch=async(path,opt)=>{calls.push([path,opt.method]);downloaded=true;return new Response(new Blob(['synthetic bank file']),{status:200});};
              const batch=(filter='ALL')=>{
                const counts={};for(const r of rows)counts[r.status]=(counts[r.status]||0)+1;
                return {id:7,source_kind:'FARMER',source_id:1,bank,portal:url,alternate_portal:bank==='HDFC'?'https://corporatebanking.hdfc.bank.in/cbx/':null,filename:'fixture.xlsx',status:!submitted?'AWAITING_BANK_UPLOAD':counts.FAILED||counts.OWNER_FAILED?'NEEDS_ATTENTION':'AWAITING_RESULT',count:2,total:'130000.00',paid_amount:counts.PAID?'120000.00':'0',payment_date:'2026-12-25',downloaded,submitted,retry_count:counts.FAILED||0,counts,columns,row_count:rows.filter(r=>filter==='ALL'||r.status===filter).length,rows:rows.filter(r=>filter==='ALL'||r.status===filter)};
              };
              const api=async(path,method,body)=>{
                calls.push([path,method,body instanceof FormData?'FILE':body]);
                if(path.includes('/review'))return {managed:true,enabled:true,bank,count:2,total:'130000.00',cash_total:'0',subscription_due:'0',warning_count:0,missing_count:0,can_create:true,digest:'x'.repeat(64),columns,matched_count:2,rows,batches:generated?[batch()]:[]};
                if(path.endsWith('/create')){generated=true;return batch();}
                if(path.endsWith('/submitted')){submitted=true;rows.forEach(r=>r.status='SUBMITTED');return batch();}
                if(path.endsWith('/owner-outcome')){for(const r of rows)if(body.row_ids.includes(r.id))r.status=body.outcome==='FAILED'?'OWNER_FAILED':body.outcome==='SUCCESS'?'OWNER_CONFIRMED':'SUBMITTED';return batch();}
                if(path.endsWith('/reconcile')){submitted=true;rows[0].status='FAILED';rows[0].reason='Account rejected';rows[1].status='PAID';rows[1].utr='UTR12345';return {...batch(),matched:2,updated:2,pending:0};}
                if(path.includes('/batches/7?'))return batch(new URL(path,location.href==='about:blank'?'https://fixture.invalid':location.href).searchParams.get('status')||'ALL');
                throw Error(path);
              };
              await DairyAIPayouts.mountOwner(document.querySelector('#host'),{api,t:(m,e)=>e,money:n=>'₹'+Number(n).toLocaleString('en-IN'),id:1,kind:'FARMER',date:()=> '2026-12-25',valid:()=>true,token:()=> 'fixture'});
            }""",{'bank':bank,'url':url})
            page.locator('[data-p=create]').click()
            page.locator('[data-p=submitted]').wait_for()
            assert page.evaluate('redirects')==[url]
            assert page.evaluate("calls.filter(x=>x[0].endsWith('/file')).length")==1
            assert page.locator('.vp-tag').inner_text()=='Awaiting bank upload'
            assert page.locator('a.vp-portal').first.get_attribute('href')==url
            if bank=='HDFC':assert page.locator('a.vp-portal').nth(1).get_attribute('href')=='https://corporatebanking.hdfc.bank.in/cbx/'
            page.locator('summary').filter(has_text='Share on this phone').click()
            page.locator('[data-p=share]').click()
            page.wait_for_function('shared.length===1')
            assert page.evaluate('shared[0].name')=='fixture.xlsx'
            assert page.locator('.vp-tag').inner_text()=='Awaiting bank upload'
            if index%2==0:
                page.locator('[data-p=submitted]').click()
                page.locator('[data-p=manual-toggle]').click()
                page.locator('[data-owner-row="11"]').check()
                page.locator('[data-p=manual-failed]').click()
                page.wait_for_function("document.querySelector('[data-status-filter=OWNER_FAILED]')?.textContent.includes('1')")
                assert not page.locator('[data-p=retry]').count()
                assert 'Failed · owner reported' in page.locator('.v502-payment-grid').inner_text()
            # A report can be selected even before the manual submission click.
            page.locator('[data-p-report]').set_input_files({'name':'result.csv','mimeType':'text/csv','buffer':b'Reference,Amount,Status,UTR\nDAEXAMPLE11,10000,FAILED,\nDAEXAMPLE12,120000,SUCCESS,UTR12345\n'})
            page.locator('[data-p=retry]').wait_for()
            assert page.locator('[data-status-filter=PAID] strong').inner_text()=='1'
            assert page.locator('[data-status-filter=FAILED] strong').inner_text()=='1'
            assert 'Bank report matched: 2' in page.locator('[data-p-notice]').inner_text()
            assert page.evaluate("calls.filter(x=>x[0].endsWith('/reconcile')).length")==1
            page.locator('[data-status-filter=PAID]').click()
            page.wait_for_function("document.querySelector('.v502-payment-grid').textContent.includes('UTR12345')")
            assert not page.locator('[data-owner-row]').count()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth+2')
            assert not errors, errors
            browser.close()
    print('v503: all four portal handoffs, optional sharing, owner-only exceptions, one-step report matching and mobile/laptop widths passed')


if __name__=='__main__':
    main()
