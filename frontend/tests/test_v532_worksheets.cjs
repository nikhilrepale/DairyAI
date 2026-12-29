'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const tick=()=>new Promise(r=>setTimeout(r,20));
for(const mobile of [true,false])test('v532 '+(mobile?'390px':'1440px')+' outstanding grid, keyboard, escape guard and atomic save',async()=>{
 const dom=new JSDOM('<main id="view"></main><dialog id="dialog"><div id="dialogBody"></div></dialog>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=s=>d.querySelector(s),calls=[];
 const rows=[1,2].map(id=>({customer_id:id,code:String(id),name:'Farmer '+id,center_name:'Centre',active:true,balance:'10000.00',projected_repaid:'1000',projected_interest:'10',settings:{allowed:['installment_total','annual_interest_rate'],expected:'a'.repeat(64),values:{installment_total:'1000.00',annual_interest_rate:'5'},interest_rate:'5',interest_basis:'ANNUAL'}}));
 Object.defineProperty(w,'innerWidth',{value:mobile?390:1440});
 Object.assign(w,{$,$$:s=>[...d.querySelectorAll(s)],state:{page:'advances',session:{role:'OWNER'}},t:(_m,e)=>e,clean:String,dairyNavIcon:()=>'<svg></svg>',v524FilterIcon:()=>'<svg></svg>',dairyDay:()=> '2026-12-29',termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),compactTermLabel:()=> '21–31 Dec',ownerOfflineScope:()=> 'tenant',toast(){},loading:()=>'',scrollBy(){},matchMedia:()=>({matches:mobile}),qs:o=>new URLSearchParams(o),showModal:(_t,c,f='')=>{$('#dialogBody').innerHTML=c+f;$('#dialog').setAttribute('open','');},closeModal:()=>$('#dialog').removeAttribute('open'),run:fn=>fn(),api:async(path,method,body)=>{calls.push({path,method,body});return method==='PUT'?{saved:body.changes.length}:{rows,projection_partial:false};}});
 try{
  w.eval(fs.readFileSync(require.resolve('../ecosystem/entry-keypad.js'),'utf8'));
  w.eval(take('let v529FeedEditor=null;','function v531BindToolbarKeys')+take('let v532Editor=null;','async function customersPage()')+take('const v532AdvanceState=','function v500CorrectAdvance('));
  await w.v532AdvancePage();
  assert.equal(d.querySelectorAll('.v532-sheet tbody tr').length,2);
  assert.match($('.v532-summary').textContent,/20,000/);
  assert.equal(d.querySelectorAll('tbody input').length,0);
  $('[data-v532-edit]').click();const cells=[...d.querySelectorAll('[data-v532-field]')];
  assert.equal(cells.length,4);assert.equal(cells[0].value,'1000');cells[0].focus();
  if(mobile){w.DairyAIEntryKeys.press('clear');w.DairyAIEntryKeys.press('2');w.DairyAIEntryKeys.press('00');w.DairyAIEntryKeys.press('0');w.DairyAIEntryKeys.press('right');assert.equal(d.activeElement,cells[1]);w.DairyAIEntryKeys.press('down');}
  else{cells[0].value='2000';cells[0].dispatchEvent(new w.Event('input',{bubbles:true}));cells[0].dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowRight',bubbles:true,cancelable:true}));assert.equal(d.activeElement,cells[1]);cells[1].dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}));}
  assert.equal(d.activeElement,cells[3]);assert.equal(calls.length,1);
  let exits=0;assert.equal(w.v531GuardNavigation(()=>exits++),true);$('#v531Continue').click();assert.equal(exits,0);
  assert.equal(cells[0].value,'2000');
  cells[3].dispatchEvent(new w.KeyboardEvent('keydown',{key:'s',ctrlKey:true,bubbles:true,cancelable:true}));await tick();
  assert.equal(calls.filter(c=>c.method==='PUT').length,1);
  assert.deepEqual(JSON.parse(JSON.stringify(calls.find(c=>c.method==='PUT').body)),{changes:[{customer_id:1,expected:'a'.repeat(64),installment_total:'2000'}]});
  assert.equal(d.querySelectorAll('tbody input').length,0);
 }finally{dom.window.close();}
});

for(const mobile of [true,false])test('v532 farmer bulk grid '+(mobile?'390px':'1440px')+' loads pages, retains hidden edits and sends one request',async()=>{
 const dom=new JSDOM('<main id="view"><p id="farmerRegisterStatus"></p></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=s=>d.querySelector(s),calls=[];
 const rows=[1,2].map(id=>({id,code:String(id),name:'Farmer '+id,center_id:1,center_name:'Centre',settings:{allowed:['anamat','difference','annual_interest_rate','installment_total'],expected:String(id).repeat(64),values:{anamat:'2',difference:'1.5',annual_interest_rate:'5',installment_total:'1000'},interest_rate:'5',interest_basis:'ANNUAL'}}));
 const columns=['anamat','difference','interest','advance'].map(key=>({key,label:key}));
 Object.defineProperty(w,'innerWidth',{value:mobile?390:1440});
 Object.assign(w,{$,state:{page:'customers',session:{role:'OWNER'},centers:[{id:1,name:'Centre'}]},farmerRegister:{q:'',center:''},t:(_m,e)=>e,clean:String,dairyNavIcon:()=>'<svg></svg>',ownerOfflineScope:()=> 'tenant',toast(){},scrollBy(){},matchMedia:()=>({matches:mobile}),qs:o=>new URLSearchParams(o),go:()=>{$('#view').innerHTML='<p>Read-only directory</p>';},api:async(path,method,body)=>{calls.push({path,method,body});if(method==='PUT')return{saved:body.changes.length};const offset=Number(new URLSearchParams(path.split('?')[1]).get('offset'));return{rows:[rows[offset]],next_offset:offset===0?1:null,rule_columns:columns};}});
 try{
  w.eval(fs.readFileSync(require.resolve('../ecosystem/entry-keypad.js'),'utf8'));
  w.eval(take('let v532Editor=null;','async function customersPage()'));
  await w.v532FarmerEdit();
  assert.equal(calls.length,2);const inputs=[...d.querySelectorAll('[data-v532-field]')];assert.equal(inputs.length,8);
  const diff=inputs[1];diff.focus();
  if(mobile){w.DairyAIEntryKeys.press('00');assert.equal(diff.value,'-1.5');}else{diff.value='-1.5';diff.dispatchEvent(new w.Event('input',{bubbles:true}));}
  const search=$('#v532FarmerSearch');search.value='2';search.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal(d.querySelectorAll('tbody tr').length,1);const amt=$('[data-v532-field="installment_total"]');amt.value='1500';amt.dispatchEvent(new w.Event('input',{bubbles:true}));
  $('[data-v532-save]').click();await tick();
  assert.equal(calls.filter(c=>c.method==='PUT').length,1);assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1).body.changes)),[{customer_id:1,expected:'1'.repeat(64),difference:'-1.5'},{customer_id:2,expected:'2'.repeat(64),installment_total:'1500'}]);
 }finally{dom.window.close();}
});
