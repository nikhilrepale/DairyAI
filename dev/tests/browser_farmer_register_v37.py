"""Render updated original Marathi farmer register against fictional responses only."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
SCREENSHOTS = ROOT.parent / 'screenshots'
SCREENSHOTS.mkdir(parents=True, exist_ok=True)
rows = []
names = ['गणेश पाटील','सुनिता शिंदे','विठ्ठल जाधव','मंगला कदम','राहुल मोरे','कविता पवार','सचिन देशमुख','प्रविण गवडे','संगीता भोसले','रविंद्र शेळके','किशोर जाधव','माधव गायकवाड']
for i, name in enumerate(names, 1):
    code = f'D{i:03d}'
    rows.append(dict(id=i,code=code,name=name,center_id=1 if i < 7 else 2,center_name='लोणी केंद्र' if i < 7 else 'वडगाव केंद्र',phone=f'900000{i:04d}',whatsapp_phone=f'900000{i:04d}',village=['लोणी','पिंपळगाव','वडगाव'][i%3],milk_category=['COW1','COW2','BUFFALO'][i%3],bachat_per_litre='1.00',annual_interest_rate='6.0',advance_outstanding='500.00' if i%3==0 else '0.00',advance_installment='50.00' if i%3==0 else '0.00',anamat_balance=str(175*i),ledger_balance=str(215*i),government_farmer_id=f'FARM-{i:06d}',cow_ids=[f'COW-{i:04d}'],pan_configured=i%2==0,aadhaar_last4=f'{i:04d}',bank_name='जनता सहकारी बँक',branch_name='मुख्य शाखा',masked_account=f'••••••{i:04d}',ifsc='ABCD0123456',account_type='SAVINGS',payment_mode='NEFT',beneficiary_name=name,verified=i%4 != 0,bank_unavailable=False))
fixture = {"rows":rows,"centers":[{'id':1,'code':'LONI','name':'लोणी केंद्र'},{'id':2,'code':'WAD','name':'वडगाव केंद्र'}]}

script=r'''(()=>{
const data=JSON.parse(document.getElementById('fixture').textContent);
const makeStore=(initial={})=>{const m=new Map(Object.entries(initial));return {getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k)}};
Object.defineProperty(window,'sessionStorage',{configurable:true,value:makeStore({'dairyai_token':'demo-fake-token','dairyai-v3-token':'demo-fake-token'})});
Object.defineProperty(window,'localStorage',{configurable:true,value:makeStore({'dairyai_language':'mr'})});
const json=(status,data)=>({ok:status>=200&&status<300,status,json:async()=>data,blob:async()=>new Blob([])});
window.fetch=async(path,opts={})=>{
 const u=new URL(path,'https://fictional.example'),x=u.pathname,q=u.searchParams;
 if (opts.method && opts.method!=='GET'){
   if(x.includes('/contact')) {const update=JSON.parse(opts.body);Object.assign(data.rows.find(r=>r.id===Number(x.split('/').at(-2))),update);return json(200,{ok:true});}
   return json(201,{});
 }
 if(x==='/api/auth/me')return json(200,{dairy:{name:'माऊली डेअरी'},user:{name:'मालक'},role:'OWNER'});
 if(x==='/api/customers')return json(200,data.rows.map(r=>({id:r.id,code:r.code,name:r.name,phone:r.phone,village:r.village,balance:parseFloat(r.ledger_balance)})));
 if(x==='/api/v3/centers')return json(200,{centers:data.centers});
 if(x==='/api/v3/owner/farmer-register'){
  const term=(q.get('q')||'').toLowerCase(),center=q.get('center_id')||'';
  let a=data.rows.filter(r=>(!center||String(r.center_id)===center)&&(!term||r.code.toLowerCase().startsWith(term)||r.name.toLowerCase().startsWith(term)||r.village.toLowerCase().startsWith(term)));
  let offset=Number(q.get('offset')||0),limit=Number(q.get('limit')||250);
  return json(200,{rows:a.slice(offset,offset+limit),total:a.length,next_offset:offset+limit<a.length?offset+limit:null});
 }
 if(x==='/api/v3/owner/workflow/term')return json(200,{rows:[],farmers:[],start:'2026-11-11',end:'2026-11-20',total_litres:'0',total_amount:'0'});
 if(x==='/api/v3/owner/term')return json(200,{total_entries:0,farmers:[],total_litres:'0',total_amount:'0'});
 if(x==='/api/v3/owner/term/farmers')return json(200,{farmers:[],total_litres:'0',total_amount:'0'});
 if(x==='/api/v3/owner/term/daily')return json(200,{dates:[],farmers:[],total_litres:'0',total_amount:'0'});
 if(x==='/api/v2/home')return json(200,{today:'2026-11-12',term_start:'2026-11-11',term_end:'2026-11-20',total_litres:'0',total_amount:'0'});
 return json(404,{detail:'Unmocked GET '+x});
};
})();'''

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True, executable_path='/usr/bin/chromium', args=['--no-sandbox', '--disable-web-security'])
    context = browser.new_context(viewport={'width':1600,'height':900},device_scale_factor=1)
    page=context.new_page();errs=[];page.on('pageerror',lambda exc:errs.append(str(exc)))
    html=(ROOT/'frontend/index.html').read_text(encoding='utf-8')
    html=html.replace('<link rel="stylesheet" href="/styles.css">','').replace('<script src="/app.js" defer></script>','')
    for link in ('<link rel="icon" href="/icons/icon-192.png">','<link rel="apple-touch-icon" href="/icons/icon-192.png">','<link rel="manifest" href="/manifest.json">'):
        html=html.replace(link,'')
    html=html.replace('</head>',f'<script id="fixture" type="application/json">{json.dumps(fixture,ensure_ascii=False)}</script></head>')
    page.set_content(html,wait_until='domcontentloaded')
    page.add_style_tag(content=(ROOT/'frontend/styles.css').read_text(encoding='utf-8'))
    page.add_script_tag(content=script)
    page.add_script_tag(content=(ROOT/'frontend/app.js').read_text(encoding='utf-8'))
    page.locator('[data-page="customers"]').first.wait_for(timeout=15000)
    page.locator('[data-page="customers"]').first.click()
    page.locator('#farmerRegisterBody tr.farmer-register-row').first.wait_for(timeout=15000)
    assert page.locator('#farmerRegisterBody tr.farmer-register-row').count()==12
    page.screenshot(path=str(SCREENSHOTS/'01_farmer_full_register.png'),full_page=True)
    # Check scroll exposes the banking and verification columns.
    page.locator('.farmer-register-scroll').evaluate('(node) => {node.scrollLeft = node.scrollWidth - node.clientWidth;}')
    page.screenshot(path=str(SCREENSHOTS/'02_farmer_bank_columns_masked.png'),full_page=True)
    page.locator('body').click(position={'x':1390,'y':90})
    page.keyboard.press('f')
    assert page.evaluate('document.activeElement.id') == 'customerSearch', 'F shortcut'
    page.locator('#customerSearch').fill('D003')
    page.wait_for_timeout(350)
    assert page.locator('#farmerRegisterBody tr.farmer-register-row').count()==1
    page.locator('#customerSearch').fill('')
    page.wait_for_timeout(350)
    page.locator('#customerSearch').press('ArrowDown')
    assert page.evaluate('document.activeElement.classList.contains("farmer-register-row")'), 'ArrowDown search -> grid'
    page.keyboard.press('ArrowDown')
    assert page.evaluate('document.activeElement.dataset.id') == '2', 'ArrowDown grid navigation'
    page.locator('.farmer-register-scroll').evaluate('(node) => {node.scrollLeft = 0;}')
    page.locator('button[data-action="farmerContact"]').first.click()
    assert page.locator('#dialog').evaluate('(el)=>el.open')
    page.screenshot(path=str(SCREENSHOTS/'03_edit_optional_whatsapp.png'),full_page=True)
    print('Rows:',12,'Browser errors:',errs)
    assert not errs,errs
    browser.close()
    for f in sorted(SCREENSHOTS.glob('*.png')):print('Screenshot:',f.name,f.stat().st_size)
