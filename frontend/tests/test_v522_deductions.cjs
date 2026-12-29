'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const fn=app.slice(app.indexOf('function v529Number('),app.indexOf('async function billingPage()'));
const wait=ms=>new Promise(r=>setTimeout(r,ms));
for(const mobile of [true,false])test('v522 '+(mobile?'mobile':'laptop')+' term deductions: two editable columns, keyboard, projected totals, save and explicit zero',async()=>{
 const dom=new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,d=w.document,$=s=>d.querySelector(s);
 const keys=['litres','gross','feed_due','feed_old','feed_new','feed_recovered','feed_remaining','advance_open','advance_recovered','advance_remaining','anamat','interest','payable'];
 const rows=[1,2].map(i=>({customer_id:i,code:String(i),name:'Farmer '+i,center_name:'Center',litres:25,gross:1000,feed_due:400,advance_max:1000,projection:{available:1000,priority:['anamat','advance_interest','feed','advance_principal'],dues:{anamat:30,advance_interest:10,feed:400,advance_principal:100},advance_default:100,advance_boost:true},feed_old:0,feed_new:400,feed_recovered:400,feed_remaining:0,advance_open:1000,advance_recovered:100,advance_remaining:900,anamat:30,interest:10,payable:460,feed_limit:null,advance_limit:null}));
 const result=(body,revision)=>{const data=rows.map(r=>{const c=body?.changes?.find(x=>x.customer_id===r.customer_id);if(!c)return {...r};const feed=c.feed==null?400:Number(c.feed),advance=c.advance==null?100:Number(c.advance);return {...r,feed_limit:c.feed,advance_limit:c.advance,feed_recovered:feed,feed_remaining:400-feed,advance_recovered:advance,advance_remaining:1000-advance,payable:960-feed-advance};});return {revision,rows:data,totals:Object.fromEntries(keys.map(k=>[k,data.reduce((n,r)=>n+Number(r[k]),0)])),partial:false,issues:[]};};
 const requestLog=[],state={page:'billing',billingSubview:'deductions',start:'2026-12-21',end:'2026-12-31'};
 Object.assign(w,{$,state,settlementLoad:1,ownerOfflineScope:()=>'test',t:(_m,en)=>en,qs:o=>new URLSearchParams(o),clean:s=>String(s??'').replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','&quot;'),money:n=>'₹'+Number(n).toFixed(2),compactTermLabel:r=>r.start+' – '+r.end,toast(){},run:f=>f(),confirm:()=>false,matchMedia:()=>({matches:mobile}),api:async(path,method,body)=>{requestLog.push({path,method,body});return result(body,method==='PUT'?2:1);}});
 try{
  w.eval('let v522DeductionGuard=null;'+fn+'\nwindow.v522Guard=()=>v522DeductionGuard();');
  await w.v522DeductionPage(1,'test',state.start,state.end);
  const inputs=[...d.querySelectorAll('tbody input')];assert.equal(inputs.length,4);
  assert.deepEqual(inputs.map(el=>el.dataset.v522Deduct),['advance','feed','advance','feed']);
  inputs[1].focus();inputs[1].value='0';inputs[1].dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(w.v522Guard(),false);await wait(240);
  assert.equal(requestLog.length,1,'no network call for local edits');
  assert.equal($('[data-v522-farmer="1"] [data-v522-value="payable"]').textContent,'₹860');
  assert.equal($('[data-v522-total="feed_recovered"]').textContent,'₹400');
  inputs[1].dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));
  assert.equal(d.activeElement,inputs[3]);inputs[3].dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true}));assert.equal(d.activeElement,inputs[2]);
  inputs[2].value='250';inputs[2].dispatchEvent(new w.Event('input',{bubbles:true}));await wait(240);
  assert.equal($('[data-v522-total="advance_recovered"]').textContent,'₹350');
  assert.equal($('[data-v522-farmer="2"] [data-v522-value="advance_remaining"]').textContent,'₹750');
  assert.equal(requestLog.length,1);
  inputs[2].dispatchEvent(new w.KeyboardEvent('keydown',{key:'s',ctrlKey:true,bubbles:true,cancelable:true}));await wait(30);
  assert.equal(requestLog.at(-1).method,'PUT');assert.equal(requestLog.at(-1).body.revision,1);
  assert.equal(requestLog.at(-1).body.changes.length,2);assert.equal(requestLog.at(-1).body.changes[0].feed,'0');assert.equal(w.v522Guard(),true);
  assert.equal($('#v522DeductSave').disabled,true);
 }finally{dom.window.close();}
});

test('v522 draft Excel: accounting columns distinguished, four arrow navigation, Enter opens farmer',()=>{
 const dom=new JSDOM('<main id="host"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});const w=dom.window,d=w.document;w.matchMedia=()=>({matches:true});w.HTMLElement.prototype.scrollIntoView=function(){};
 try{
  w.eval(fs.readFileSync(require.resolve('../payout-workspace.js'),'utf8'));
  const host=d.querySelector('#host'),rows=[{customer_id:1,name:'A',code:'1',amount:50,file_cells:['50','300']},{customer_id:2,name:'B',code:'2',amount:60,file_cells:['60','400']}];let selected;
  const opt={t:(_m,en)=>en,money:n=>'₹'+n,kind:'FARMER',draft:true,expanded:false,detail:r=>selected=r.customer_id};
  host.innerHTML=w.DairyAIPayouts.table(rows,[['Deposit','review_anamat'],['Account','bank_account']],opt);w.DairyAIPayouts.wireTable(host,rows,opt);
  assert.ok(host.querySelector('.v522-draft-review'));assert.equal(host.querySelectorAll('thead .v522-review-cell').length,1);
  const first=host.querySelector('[data-detail="0"]');first.focus();
  const key=(target,key)=>target.dispatchEvent(new w.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
  key(first,'ArrowRight');assert.equal(d.activeElement.textContent,'₹50');key(d.activeElement,'ArrowDown');assert.equal(d.activeElement.textContent,'₹60');key(d.activeElement,'Enter');assert.equal(selected,2);
 }finally{dom.window.close();}
});

for(const mobile of [true,false])test('v523 deduction grid with actual shared keypad: up/down same column, left/right same row, live totals',async()=>{
 const dom=new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,d=w.document,$=s=>d.querySelector(s);
 w.scrollBy=()=>{};w.matchMedia=()=>({matches:mobile});
 const keys=['litres','gross','feed_due','feed_old','feed_new','feed_recovered','feed_remaining','advance_open','advance_recovered','advance_remaining','anamat','interest','payable'];
 const rows=[1,2,3].map(i=>({customer_id:i,code:i,name:'Farmer '+i,center_name:'Centre',litres:25,gross:1010,feed_due:100,advance_max:1000,projection:{available:1010,priority:['anamat','advance_interest','feed','advance_principal'],dues:{anamat:10,advance_interest:0,feed:100,advance_principal:200},advance_default:200,advance_boost:true},feed_old:0,feed_new:100,feed_recovered:100,feed_remaining:0,advance_open:1000,advance_recovered:200,advance_remaining:800,anamat:10,interest:0,payable:700,feed_limit:null,advance_limit:null}));
 const result=body=>{const rr=rows.map(r=>{const c=body?.changes?.find(x=>x.customer_id===r.customer_id);if(!c)return r;const feed=c.feed==null?100:Number(c.feed);return {...r,feed_recovered:feed,feed_remaining:100-feed};});return{revision:1,rows:rr,totals:Object.fromEntries(keys.map(k=>[k,rr.reduce((n,r)=>n+r[k],0)]))};};
 Object.assign(w,{$,state:{page:'billing',billingSubview:'deductions',start:'2026-12-21',end:'2026-12-31'},settlementLoad:1,ownerOfflineScope:()=>'test',t:(_m,en)=>en,qs:o=>new URLSearchParams(o),clean:String,money:n=>'₹'+Number(n),compactTermLabel:r=>r.start,toast(){},run:f=>f(),confirm:()=>false,api:async(_path,_method,body)=>result(body)});
 try{
  w.eval(fs.readFileSync(require.resolve('../ecosystem/entry-keypad.js'),'utf8'));w.eval('let v522DeductionGuard=null;'+fn);
  await w.v522DeductionPage(1,'test',w.state.start,w.state.end);
  const cells=[...d.querySelectorAll('[data-v522-deduct]')];assert.equal(cells.length,6);assert.equal(d.querySelectorAll('thead th').length,8);assert.match(d.querySelectorAll('thead th')[1].textContent,/Litres/);assert.match(d.querySelectorAll('thead th')[2].textContent,/Total amount/);assert.match(d.querySelectorAll('thead th')[7].textContent,/Total payable/);
  const press=k=>mobile?w.DairyAIEntryKeys.press(k):d.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:{up:'ArrowUp',down:'ArrowDown',left:'ArrowLeft',right:'ArrowRight',next:'Enter'}[k],bubbles:true,cancelable:true}));
  cells[1].focus();assert.equal(d.querySelectorAll('.v513-entry-keypad:not([hidden])').length,mobile?1:0);
  if(mobile){assert.equal(cells[1].inputMode,'none');assert.equal(cells[1].readOnly,true);w.DairyAIEntryKeys.press('clear');w.DairyAIEntryKeys.press('0');}
  else{cells[1].value='0';cells[1].dispatchEvent(new w.Event('input',{bubbles:true}));}
  press('left');assert.equal(d.activeElement,cells[0]);press('right');assert.equal(d.activeElement,cells[1]);press('down');assert.equal(d.activeElement,cells[3]);press('left');assert.equal(d.activeElement,cells[2]);press('up');assert.equal(d.activeElement,cells[0]);press('next');assert.equal(d.activeElement,cells[2]);
  await wait(240);
  assert.equal($('[data-v523-deduct-total="feed_recovered"]').textContent,'₹200');
  assert.equal($('[data-v523-deduct-total="advance_recovered"]').textContent,'₹600');
  assert.equal($('[data-v523-deduct-total="anamat"]').textContent,'₹30');
 }finally{dom.window.close();}
});
