from pathlib import Path
import json
from playwright.sync_api import sync_playwright
from datetime import datetime
from zoneinfo import ZoneInfo
p=Path(__file__).resolve().parents[2]/'frontend'
out=Path(__file__).resolve().parents[1]/'screenshots_v36';out.mkdir(exist_ok=True)
current=datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()
shift='morning' if datetime.now(ZoneInfo('Asia/Kolkata')).hour<14 else 'evening'
people=[{'id':i,'code':str(i),'name':n,'phone':'','village':'पुणे'} for i,n in [(101,'गणेश पाटील'),(102,'सुनिता शिंदे'),(103,'विठ्ठल जाधव'),(104,'मंगला कदम'),(105,'राहुल मोरे')]]
centers=[{'id':1,'name':'लोणी केंद्र','code':'LONI','check':2,'ready':2,'sent':7},{'id':2,'name':'वडगाव केंद्र','code':'WAD','check':1,'ready':0,'sent':2}]
def row(id, code, name, cid, stage, liters, fat=None, snf=None, rate=None, amount=None):
 return dict(id=id,farmer_id=int(code),code=code,name=name,center_id=cid,date=current,shift=shift,milk_type='cow',litres=liters,fat=fat,snf=snf,rate=rate,amount=amount,version=1 if stage=='CHECK' else 2,stage=stage,state='RECEIVED' if stage=='CHECK' else 'PRICED')
rows=[row(11,'101','गणेश पाटील',1,'CHECK','8.500'),row(12,'102','सुनिता शिंदे',1,'CHECK','7.000'),row(13,'103','विठ्ठल जाधव',2,'CHECK','9.200'),row(14,'104','मंगला कदम',1,'READY','6.750','4.20','8.50','38.5000','259.88'),row(15,'105','राहुल मोरे',1,'READY','8.000','4.00','8.40','36.5000','292.00')]
history={str(i):[dict(date='2026-11-11',shift='evening',litres='7.200',fat='4.20',snf='8.50'),dict(date='2026-11-11',shift='morning',litres='8.100',fat='4.10',snf='8.40'),dict(date='2026-11-10',shift='evening',litres='7.800',fat='4.15',snf='8.45')] for i in [101,102,103,104,105]}
termfarmer=[dict(farmer_id=i,code=str(i),name=name,litres='84.200',amount='3217.50',entries=10,days={'2026-11-11':dict(litres='15.500',amount='596.75',entries=2),current:dict(litres='8.500',amount='327.25',entries=1)}) for i,name in [(101,'गणेश पाटील'),(102,'सुनिता शिंदे'),(103,'विठ्ठल जाधव')]]
data=dict(people=people,centers=centers,rows=rows,history=history,termfarmer=termfarmer,current=current)
script=r'''(()=>{
const data=JSON.parse(document.getElementById('fixture').textContent);
const makeStore=(initial={})=>{const m=new Map(Object.entries(initial));return {getItem:k=>m.get(k)||null,setItem:(k,v)=>m.set(k,String(v)),removeItem:k=>m.delete(k)}};
Object.defineProperty(window,'sessionStorage',{configurable:true,value:makeStore({'dairyai_token':'fictional-token','dairyai-v3-token':'fictional-token'})});
Object.defineProperty(window,'localStorage',{configurable:true,value:makeStore({'dairyai_language':'mr'})});
const json=(status,data)=>({ok:status>=200&&status<300,status,json:async()=>data,blob:async()=>new Blob([])});
window.fetch=async(path,options={})=>{
 const address=new URL(path,'https://fictional.example');let x=address.pathname,q=address.searchParams;
 if(options.method&&options.method!=='GET'){
  if(x.endsWith('/manual'))return json(201,{id:123,created:true,stage:'CHECK'});
  if(x.endsWith('/prepare'))return json(200,{version:2,stage:'READY'});
  if(x.endsWith('/send'))return json(200,{sent:2,queued_outbox:2,push_delivered:false});
  return json(201,{});
 }
 if(x==='/api/auth/me')return json(200,{dairy:{name:'माऊली दूध डेअरी'},user:{name:'मालक'}});
 if(x==='/api/customers')return json(200,data.people);
 if(x==='/api/v2/term-board')return json(200,{dates:['2026-11-11',data.current],farmers:[],total_litres:'0',total_milk_amount:'0',total_payable:'0',start:'2026-11-11',end:'2026-11-20',finalized:false});
 if(x==='/api/v2/milk')return json(200,{rows:[],litres:'0',amount:'0'});
 if(x.endsWith('/term'))return json(200,{farmers:data.termfarmer,total_litres:'252.600',total_amount:'9652.50',total_entries:30});
 if(x.includes('/term/farmer/'))return json(200,{farmer:{id:101,name:'गणेश पाटील',code:'101'},rows:[{id:51,version:2,code:'101',name:'गणेश पाटील',date:data.current,shift:'morning',litres:'8.500',fat:'4.20',snf:'8.50',rate:'38.50',amount:'327.25'}]});
 if(x.endsWith('/centers-summary'))return json(200,{centers:data.centers,unassigned:{check:0,ready:0,sent:0}});
 if(x.endsWith('/register')){
  const stage=q.get('stage')||'CHECK',center=q.get('center_id')||'',query=(q.get('q')||'').toLowerCase();
  return json(200,{rows:data.rows.filter(r=>r.stage===stage&&(!center||String(r.center_id)===center)&&(!query||r.code.includes(query)||r.name.includes(query))),history:data.history,next_cursor:null});
 }
 if(x==='/api/v2/scans')return json(200,[]);
 return json(404,{detail:'Mock missing '+x});
};
})();'''

with sync_playwright() as pw:
 b=pw.chromium.launch(headless=True,executable_path='/usr/bin/chromium',args=['--no-sandbox','--disable-web-security'])
 context=b.new_context(viewport={'width':1480,'height':950},device_scale_factor=1)
 page=context.new_page();errors=[]
 page.on('pageerror',lambda exc:errors.append(str(exc)))
 html=(p/'index.html').read_text()
 html=html.replace('<link rel="stylesheet" href="/styles.css">','').replace('<script src="/app.js" defer></script>','')
 # Strip other external resources that cannot load in sandbox.
 html=html.replace('<link rel="icon" href="/icons/icon-192.png">','').replace('<link rel="apple-touch-icon" href="/icons/icon-192.png">','').replace('<link rel="manifest" href="/manifest.json">','')
 html=html.replace('</head>',f'<script id="fixture" type="application/json">{json.dumps(data,ensure_ascii=False)}</script></head>')
 page.set_content(html,wait_until='domcontentloaded')
 page.add_style_tag(content=(p/'styles.css').read_text())
 page.add_script_tag(content=script)
 page.add_script_tag(content=(p/'app.js').read_text())
 try:
  page.locator('#sentTermSearch').wait_for(timeout=15000)
  page.screenshot(path=str(out/'01_home_current_term.png'),full_page=True)
  page.locator('body').click(position={'x':990,'y':95});page.keyboard.press('f')
  assert page.evaluate('document.activeElement.id')=='sentTermSearch','Home F shortcut failed'
  page.locator('[data-page="milk"]').first.click();page.locator('#quickRoll').wait_for(timeout=15000)
  page.screenshot(path=str(out/'02_milk_manual_and_scan.png'),full_page=True)
  page.locator('body').click(position={'x':990,'y':95});page.keyboard.press('f')
  assert page.evaluate('document.activeElement.id')=='quickRoll','Milk F shortcut failed'
  page.locator('body').click(position={'x':990,'y':95});page.keyboard.press('n')
  assert page.locator('#dialog').evaluate('(node)=>node.open'),'Milk N modal failed'
  page.locator('#dialog [data-action=close]').first.click()
  page.locator('#quickRoll').fill('101');assert 'गणेश' in page.locator('#quickName').inner_text()
  page.locator('#quickLitres').fill('8.5');page.locator('#quickMilkForm button[type=submit]').click()
  page.locator('#quickRoll').wait_for(timeout=15000)
  page.keyboard.press('Tab');page.keyboard.press('Escape')
  page.locator('[data-page="check"]').first.click();page.locator('#checkRows [data-cell=fat]').first.wait_for(timeout=15000)
  page.screenshot(path=str(out/'03_check_last_three.png'),full_page=True)
  fat=page.locator('#checkRows input[data-cell=fat]').first;fat.focus()
  page.keyboard.press('f')
  assert page.evaluate('document.activeElement.id')=='checkSearch','Check F shortcut failed'
  fat.focus();page.keyboard.press('ArrowRight')
  assert page.evaluate('document.activeElement.dataset.cell')=='snf','right arrow missing'
  page.keyboard.press('ArrowDown');assert page.evaluate('document.activeElement.dataset.cell')=='snf','down arrow missing'
  page.keyboard.press('ArrowRight');assert page.evaluate('document.activeElement.dataset.cell')=='confirm','confirm nav missing'
  assert page.locator('#lastThree .history-entry').count()==3
  page.locator('[data-action="workflowTab"][data-value=READY]').click();page.locator('#checkRows [data-cell=fat]').first.wait_for(timeout=15000)
  page.screenshot(path=str(out/'04_ready_batch_send.png'),full_page=True)
  print('Tested Home/Milk/Check F; Milk N; tab transitions and arrow directions')
  print('JS errors:',errors)
  assert not errors,errors
 finally:
  context.close();b.close()
print('Screenshots:',[(f.name,f.stat().st_size) for f in out.glob('*.png')])
