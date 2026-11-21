"""Browser assertions against the REAL V3.8 frontend with fictional API fixtures."""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

PROJECT = Path(__file__).resolve().parents[2]
SCREEN = PROJECT/'dev'/'screenshots_v38'
SCREEN.mkdir(parents=True,exist_ok=True)
fixture = {
 'farmer':dict(id=101,code='D005',name='बाबुराव पाटील',phone='9000012345',whatsapp_phone='9000099999',village='पिंपळगाव',center_id=1,center_name='लोणी केंद्र',government_farmer_id='FARM-0501',milk_category='COW1',bachat_per_litre='1.000',annual_interest_rate='8.000',verified=True,pan_configured=True,aadhaar_last4='2345',cow_ids=['COW-001'],advance_outstanding='2000',advance_installment='500',anamat_balance='1000',ledger_balance='5000',bank_name='ग्रामीण बँक',branch_name='लोणी शाखा',masked_account='••••4781',ifsc='ABCD0123456',account_type='SAVINGS',payment_mode='NEFT',beneficiary_name='बाबुराव पाटील'),
 'chart':dict(id=1,version=1,name='सध्याचे दरपत्रक',status='ACTIVE',milk_type='cow',chart_type='FAT_SNF_MATRIX',effective_from='2026-11-01',effective_to=None,match_policy='NEAREST',fixed_rate=None,entries=[dict(fat_value=f'{f:.4f}',snf_value=f'{s:.4f}',rate=f'{40+(i*3)+j:.4f}') for i,f in enumerate([3.5,3.6,3.7]) for j,s in enumerate([8.4,8.5,8.6])]),
 'centers':[dict(id=1,code='LONI',name='लोणी केंद्र')],
 'posts':[]
}
bootstrap=r'''(()=>{
const fixture=JSON.parse(document.querySelector('#fixture').textContent);
const store=(obj)=>{const map=new Map(Object.entries(obj));return {getItem:k=>map.get(k)||null,setItem:(k,v)=>map.set(k,String(v)),removeItem:k=>map.delete(k)}};
Object.defineProperty(window,'sessionStorage',{configurable:true,value:store({'dairyai_token':'fictional-token'})});
Object.defineProperty(window,'localStorage',{configurable:true,value:store({'dairyai_language':'mr'})});
const reply=(status,data)=>({ok:status>=200&&status<300,status,json:async()=>data});
window.__test=fixture;
window.fetch=async(path,options={})=>{
 const url=new URL(path,'https://fictional.example'),x=url.pathname;
 const body=options.body?JSON.parse(options.body):null;
 if (options.method && options.method!=='GET'){
   fixture.posts.push({url:x,body});
   if(x==='/api/rate-charts')return reply(201,{id:2,milk_type:'cow'});
   if(x.endsWith('/complete')){
    fixture.farmer={...fixture.farmer,name:body.name,phone:body.phone,whatsapp_phone:body.whatsapp_phone,village:body.village,government_farmer_id:body.government_farmer_id,milk_category:body.milk_category,bachat_per_litre:body.bachat_per_litre,center_id:body.center_id,version:2};
    return reply(200,{id:101,code:'D005',name:body.name,version:2});
   }
   if(x==='/api/v2/bank/customers/101')return reply(200,{masked_account:'••••2345',configured:true});
   return reply(201,{});
 }
 if(x==='/api/auth/me')return reply(200,{dairy:{name:'माऊली डेअरी'},user:{name:'मालक'},role:'OWNER'});
 if(x==='/api/v3/owner/workflow/term')return reply(200,{farmers:[],total_litres:'0',total_amount:'0',total_entries:0});
 if(x==='/api/customers')return reply(200,[{id:101,code:fixture.farmer.code,name:fixture.farmer.name,phone:fixture.farmer.phone,village:fixture.farmer.village,balance:5000}]);
 if(x==='/api/v3/centers')return reply(200,{centers:fixture.centers});
 if(x==='/api/v3/owner/farmer-register')return reply(200,{rows:[fixture.farmer],total:1,next_offset:null});
 if(x==='/api/customers/101')return reply(200,{customer:{id:101,code:fixture.farmer.code,name:fixture.farmer.name,phone:fixture.farmer.phone,village:fixture.farmer.village},balance:5000,entries:[]});
 if(x==='/api/v2/anamat/101')return reply(200,{balance:1000});
 if(x==='/api/v2/advances')return reply(200,[]);
 if(x==='/api/v2/bank/customers/101')return reply(200,{configured:true,masked_account:fixture.farmer.masked_account,bank_name:fixture.farmer.bank_name,branch_name:fixture.farmer.branch_name,ifsc:fixture.farmer.ifsc,account_type:'SAVINGS',payment_mode:'NEFT',beneficiary_name:fixture.farmer.name});
 if(x==='/api/v3/farmer-profiles/101')return reply(200,{id:101,code:fixture.farmer.code,name:fixture.farmer.name,phone:fixture.farmer.phone,village:fixture.farmer.village,center_id:fixture.farmer.center_id,government_farmer_id:fixture.farmer.government_farmer_id,milk_category:fixture.farmer.milk_category,bachat_per_litre:fixture.farmer.bachat_per_litre,annual_interest_rate:fixture.farmer.annual_interest_rate,financial_effective_from:'2026-11-11',version:fixture.farmer.version||1,pan_status:'Saved',aadhaar_last4:fixture.farmer.aadhaar_last4,verified:true,cow_ids:fixture.farmer.cow_ids});
 if(x==='/api/rate-charts')return reply(200,[fixture.chart]);
 return reply(404,{detail:'Missing mock '+x});
};
})();'''
with sync_playwright() as playwright:
    browser=playwright.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
    page=browser.new_page(viewport={'width':1500,'height':960})
    errors=[];page.on('pageerror',lambda err:errors.append(str(err)))
    html=(PROJECT/'frontend/index.html').read_text(encoding='utf-8')
    for element in ['<link rel="icon" href="/icons/icon-192.png">','<link rel="apple-touch-icon" href="/icons/icon-192.png">','<link rel="manifest" href="/manifest.json">','<link rel="stylesheet" href="/styles.css">','<script src="/app.js" defer></script>']:
        html=html.replace(element,'')
    html=html.replace('</head>',f'<script id="fixture" type="application/json">{json.dumps(fixture,ensure_ascii=False)}</script></head>')
    page.set_content(html,wait_until='domcontentloaded')
    page.add_style_tag(content=(PROJECT/'frontend/styles.css').read_text(encoding='utf-8'))
    page.add_script_tag(content=bootstrap)
    page.add_script_tag(content=(PROJECT/'frontend/app.js').read_text(encoding='utf-8'))
    page.locator('[data-page="customers"]').first.click()
    page.locator('tr.farmer-register-row').first.wait_for(timeout=10000)
    page.locator('tr.farmer-register-row').first.click()
    page.locator('#feName').wait_for(timeout=10000)
    assert page.locator('#fePhone').input_value()=='9000012345'
    assert page.locator('#feGovId').input_value()=='FARM-0501'
    assert page.locator('#feAadhaar').input_value()=='2345'
    assert page.locator('#fePan').input_value()==''
    page.screenshot(path=str(SCREEN/'01_full_farmer_editor.png'),full_page=True)
    page.locator('#feName').fill('नवीन बाबुराव पाटील')
    page.locator('#feBachat').fill('1.75')
    page.locator('button[data-action="saveCompleteFarmer"]').click()
    page.wait_for_function("window.__test.posts.some(p=>p.url.includes('/complete'))")
    payload=page.evaluate("window.__test.posts.find(p=>p.url.includes('/complete')).body")
    assert payload['name']=='नवीन बाबुराव पाटील' and payload['bachat_per_litre']=='1.75'
    assert payload['pan'] is None
    page.locator('[data-page="rates"]').first.click()
    page.locator('[data-action="editChart"]').first.wait_for(timeout=10000)
    page.locator('[data-action="editChart"]').first.click()
    assert page.locator('.matrix-rate').count()==9
    page.locator('#chartAddFatValue').fill('3.8')
    page.locator('[data-action="chartAddFat"]').click()
    assert page.locator('.matrix-rate').count()==12
    page.locator('#chartAddSnfValue').fill('8.7')
    page.locator('[data-action="chartAddSnf"]').click()
    assert page.locator('.matrix-rate').count()==16
    assert page.locator('.matrix-rate[data-fat="3.5"][data-snf="8.4"]').input_value()=='40.0000'
    assert page.locator('.matrix-rate[data-fat="3.8"][data-snf="8.7"]').input_value()==''
    page.screenshot(path=str(SCREEN/'02_editable_fat_snf_grid.png'),full_page=True)
    # Existing 3x3 rates are preserved; new four-row/four-column coordinates need input.
    for field in page.locator('.matrix-rate').all():
        if not field.input_value():field.fill('44.5')
    page.locator('[data-action="saveChartDraft"]').click()
    page.wait_for_function("window.__test.posts.some(p=>p.url==='/api/rate-charts')")
    chart=page.evaluate("window.__test.posts.find(p=>p.url==='/api/rate-charts').body")
    assert len(chart['entries'])==16 and chart['chart_type']=='FAT_SNF_MATRIX'
    assert any(x['fat_value']=='3.8' and x['snf_value']=='8.7' for x in chart['entries'])
    assert not errors,errors
    print('PASS: prefilled farmer editor, atomic save, dynamic 4×4 rate chart, previous rate preservation, no page errors')
    for f in SCREEN.iterdir(): print(f.name,f.stat().st_size)
    browser.close()
