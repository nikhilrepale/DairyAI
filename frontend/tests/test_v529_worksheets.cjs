'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const keys=fs.readFileSync(require.resolve('../ecosystem/entry-keypad.js'),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,20));
for(const mobile of [true,false])test('v529 '+(mobile?'390px':'1440px')+' history: multi-row edits, one save, explicit send, unpadded quantities and navigation',async()=>{
 const dom=new JSDOM('<main id="view"></main><dialog id="dialog"><div id="dialogBody"></div></dialog>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=s=>d.querySelector(s);
 const rows=[1,2].map(id=>({item_id:id,sale_id:id,farmer_id:1,code:'1',name:'Farmer',product:'Feed',product_id:1,date:'2026-12-25',quantity:'2.000',price:'200.00',line_total:'400.00',sale_total:'400.00',payment_mode:'BILL',notice_state:'SENT',editable:true}));
 rows.push({...rows[0],item_id:3,sale_id:3,payment_mode:'CASH'});
 const state={page:'feed',feedTab:'history',feedRows:rows,feedNext:null,session:{role:'OWNER'},customers:[{id:1,code:'1',name:'Farmer',center_id:1,active:true},{id:2,code:'2',name:'Second farmer',center_id:1,active:true},{id:9,code:'2',name:'Other centre farmer',center_id:2,active:true}],products:[{id:1,active:true,selling_price:'220.00'},{id:2,active:true,selling_price:'250.00'}]},calls=[];
 Object.assign(w,{$,state,feedQuickUI:{},t:(_m,en)=>en,dairyNavIcon:()=>'<svg></svg>',DairyAIRegister486:{icon:()=>'<svg></svg>'},btn:(label)=>'<button>'+label+'</button>',clean:String,v513PayLabel:s=>s,dairyDay:()=> '2026-12-28',ownerOfflineScope:()=> 'test',centerLabel:id=> 'Centre '+id,customerOptions:()=>[[1,'Farmer'],[2,'Second farmer']],productOptions:()=>[[1,'Feed'],[2,'Second feed']],milkRequestId:()=> 'v529-test-request-0001',toast(){},scrollBy(){},matchMedia:()=>({matches:mobile}),confirm:()=>true,
  feedLedgerLoad:async()=>{ $('#feedLedgerRows').innerHTML=w.v517SaleRows(rows);},
  showModal:(_t,c,f)=>{$('#dialogBody').innerHTML=c+f;$('#dialog').setAttribute('open','');},closeModal:()=>$('#dialog').removeAttribute('open'),
  api:async(path,method,body)=>{calls.push({path,method,body});return path.endsWith('revise-batch')?{changed:2,event_ids:[21,22],farmer_count:1}:{event_ids:[],farmer_count:0};}});
 try{
  w.eval(keys);w.eval(take('function v529Number','function v529DeductionProjection')+take('function v517SaleDayMarkup','async function v517BindSaleDay')+'let feedScrollObserver=null;'+take('let v529FeedEditor=null','function v517RestoreSaleRows'));
  $('#view').innerHTML=w.v517SaleDayMarkup();$('#feedLedgerRows').innerHTML=w.v517SaleRows(rows);w.v529BindFeedSheet();
  assert.equal(d.querySelectorAll('tbody input').length,0);assert.equal($('tbody tr').cells[4].textContent,'2');
  $('#v529FeedEdit').click();await tick();
  assert.equal(d.querySelectorAll('tbody input').length,4);assert.equal(d.querySelectorAll('tbody select').length,4);
  const farmer=$('[data-v529-field=roll]'),product=$('[data-v529-field=product]');
  assert.ok(!farmer.classList.contains('v514-choice-native'));farmer.value='2';farmer.dispatchEvent(new w.Event('input',{bubbles:true}));
  assert.equal($('#v529FeedSave').disabled,true);assert.equal($('[data-v531-choice]').hidden,false);
  let left=0;assert.equal(w.v531GuardNavigation(()=>left++),true);assert.equal($('#v531SaveLeave').disabled,true);$('#v531Continue').click();assert.equal(left,0);
  const choice=$('[data-v531-choice]');choice.value='2';choice.dispatchEvent(new w.Event('change',{bubbles:true}));assert.equal($('[data-v531-farmer]').textContent,'Second farmer');product.value='2';product.dispatchEvent(new w.Event('change',{bubbles:true}));
  const qty=[...d.querySelectorAll('[data-v529-field=qty]')];
  qty[0].focus();
  qty[0].value='21';qty[0].dispatchEvent(new w.Event('input',{bubbles:true}));qty[0].setSelectionRange(2,2);
  if(mobile){w.DairyAIEntryKeys.press('back');assert.equal(qty[0].value,'2');assert.equal(qty[0].selectionStart,1);}
  else{const left=new w.KeyboardEvent('keydown',{key:'ArrowLeft',bubbles:true,cancelable:true});qty[0].dispatchEvent(left);assert.equal(left.defaultPrevented,false);qty[0].value='2';qty[0].dispatchEvent(new w.Event('input',{bubbles:true}));}
  if(mobile){w.DairyAIEntryKeys.press('clear');w.DairyAIEntryKeys.press('3');w.DairyAIEntryKeys.press('down');assert.equal(d.activeElement,qty[1]);w.DairyAIEntryKeys.press('clear');w.DairyAIEntryKeys.press('4');}
  else{qty[0].value='3';qty[0].dispatchEvent(new w.Event('input',{bubbles:true}));qty[0].dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}));assert.equal(d.activeElement,qty[1]);qty[1].value='4';qty[1].dispatchEvent(new w.Event('input',{bubbles:true}));}
  assert.equal(calls.filter(x=>x.method==='POST').length,0);assert.equal($('#v529FeedSave').disabled,false);
  if(mobile){assert.equal(w.v531GuardNavigation(()=>left++),true);$('#v531SaveLeave').click();}
  else qty[1].dispatchEvent(new w.KeyboardEvent('keydown',{key:'s',ctrlKey:true,bubbles:true,cancelable:true}));await tick();
  const batch=calls.filter(x=>x.path.endsWith('revise-batch'));assert.equal(batch.length,1);assert.equal(batch[0].body.changes.length,2);assert.equal(batch[0].body.changes[0].quantity,'3');assert.equal(batch[0].body.changes[0].farmer_id,2);assert.equal(batch[0].body.changes[0].product_id,2);assert.equal(batch[0].body.changes[1].quantity,'4');
  assert.equal(calls.filter(x=>x.path.endsWith('/send')).length,0);assert.equal(d.activeElement,$('#v529SendAll'));assert.equal(d.querySelectorAll('tbody input').length,0);
  $('#v529SendAll').click();await tick();assert.equal(calls.filter(x=>x.path.endsWith('/send')).length,1);assert.deepEqual([...calls.find(x=>x.path.endsWith('/send')).body.event_ids],[21,22]);assert.equal(left,mobile?1:0);
 }finally{dom.window.close();}
});
test('v529 landing arrow focus, f search, secure backspace typing and escape',()=>{
 const dom=new JSDOM('<main id="view"><button id="a">A</button><button id="b">B</button><input type="search" id="search"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=s=>d.querySelector(s);
 try{
  w.matchMedia=()=>({matches:false});w.eval(keys);
  for(const [i,n] of [...d.querySelectorAll('button,input')].entries()){
   n.getClientRects=()=>[{}];n.getBoundingClientRect=()=>({left:i*100,right:i*100+90,top:10,bottom:50});
  }
  let back=0;w.DairyAIEntryKeys.installBack(()=>back++,()=>true,()=>true);
  const k=key=>d.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key,bubbles:true,cancelable:true}));
  k('ArrowRight');assert.equal(d.activeElement,$('#a'));k('ArrowRight');assert.equal(d.activeElement,$('#b'));k('ArrowLeft');assert.equal(d.activeElement,$('#a'));k('f');assert.equal(d.activeElement,$('#search'));k('Backspace');assert.equal(back,0);k('Escape');assert.equal(back,1);$('#b').focus();k('Backspace');assert.equal(back,2);
 }finally{dom.window.close();}
});
test('v529 projection honors priority and true default and preserves exact source cents',()=>{
 const dom=new JSDOM('',{runScripts:'outside-only'}),w=dom.window;
 try{
  w.eval(take('function v529Number','async function v522DeductionPage'));
  const row={advance_open:'1000.00',advance_max:'1000.00',feed_due:'400.00',projection:{available:'501.15',priority:['anamat','advance_principal','feed','platform_fee'],dues:{anamat:'1.15',advance_principal:'500',feed:'400',platform_fee:'10'},advance_default:'100.03',advance_boost:true}};
  const reset=w.v529DeductionProjection(row,{advance:null,feed:null});assert.equal(reset.advance_recovered,100.03);assert.equal(reset.feed_recovered,399.97);assert.equal(reset.payable,0);
  const carry=w.v529DeductionProjection(row,{advance:'0',feed:'0'});assert.equal(carry.payable,490);assert.equal(carry.advance_remaining,1000);assert.equal(carry.feed_remaining,400);
  const boost=w.v529DeductionProjection(row,{advance:'250.5',feed:'400'});assert.equal(boost.advance_recovered,250.5);assert.equal(boost.feed_recovered,249.5);
 }finally{dom.window.close();}
});
