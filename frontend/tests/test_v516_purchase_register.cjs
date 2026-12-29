'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const asset=n=>fs.readFileSync(path.join(__dirname,'../ecosystem',n),'utf8');
const DAY='2026-12-26';
const fixture=mobile=>{
 const dom=new JSDOM('<div id="shell"><div id="view"></div></div>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window,d=w.document,$=s=>d.querySelector(s),calls=[],errors=[],receipts={};let counter=0,failBatch=false,failPayment=false;
 const products=[{id:1,product_name:'Kandi',unit:'BAG',purchase_price:1200,selling_price:1220,available_quantity:60},{id:2,product_name:'Hira',unit:'BAG',purchase_price:1600,selling_price:1680,available_quantity:20},{id:3,product_name:'Bhusa',unit:'BAG',purchase_price:700,selling_price:750,available_quantity:10}];
 const dealers=[{id:1,name:'Mundada Traders'},{id:2,name:'Patil Traders'}];
 const totals=r=>{r.total=String(r.lines.reduce((s,x)=>s+Number(x.quantity)*Number(x.purchase_rate),0));r.paid=String(r.payments.reduce((s,x)=>s+Number(x.amount),0));r.due=String(Math.max(0,r.total-r.paid));r.credit=String(Math.max(0,r.paid-r.total));return r;};
 const receipt=(ref,lines)=>totals({receipt:ref,dealer_id:lines[0].dealer_id,dealer_name:dealers.find(x=>x.id===lines[0].dealer_id).name,purchase_date:lines[0].purchase_date,lines:lines.map((x,i)=>({...x,id:i+1,editable:true,product_name:products.find(p=>p.id===x.product_id).product_name,unit:'BAG'})),payments:[]});
 Object.assign(w,{dairyNavIcon:()=>"<svg></svg>",$,$$:s=>[...d.querySelectorAll(s)],state:{products,session:{role:'OWNER'},page:'feed',feedTab:'purchase',lang:'en'},feedQuickUI:{scope:'one',dealers,stockDay:DAY},t:(_m,en)=>en,value:id=>$('#'+id)?.value||'',feedQuantity:n=>Number(n||0).toFixed(1),feedUnit:u=>u||'',num:String,
  matchMedia:()=>({matches:mobile}),scrollBy(){},scrollTo(){},ownerOfflineScope:()=>'one',milkRequestId:()=>String(++counter),dairyDay:()=>DAY,validCalendarDate:v=>/^\d{4}-\d{2}-\d{2}$/.test(v||''),v500ShiftDay:(date,delta)=>{const dt=new Date(date+'T00:00:00Z');dt.setUTCDate(dt.getUTCDate()+delta);return dt.toISOString().slice(0,10);},
  loading:()=>'<p>Loading</p>',toast(){},alertError:e=>errors.push(e),run:async f=>{try{return await f();}catch(e){errors.push(e);}},ownerKeepFocusedVisible(){},refreshProducts:async()=>{},v513DealerDialog(){},newProductDialog(){},go(){},
  api:async p=>JSON.parse(JSON.stringify(receipts[p.split('/').at(-1)])),post:async(p,b)=>{
   calls.push([p,JSON.parse(JSON.stringify(b))]);
   if(p.endsWith('/batches')){
    const gs=w.v516Groups(b.lines),rs=gs.map((g,i)=>{const ref='receipt-'+i;if(!receipts[ref]){receipts[ref]=receipt(ref,g);if(b.payment){receipts[ref].payments.push({...b.payment,id:1,request_key:'initial'});totals(receipts[ref]);}}return receipts[ref];});
    if(failBatch){failBatch=false;throw Error('connection lost');}return {receipts:JSON.parse(JSON.stringify(rs))};
   }
   if(p.endsWith('/dealer-receipts')){receipts.legacy=receipt('legacy',b.lines.map(x=>({...x,dealer_id:b.dealer_id,purchase_date:b.purchase_date})));receipts.legacy.payments=[{amount:b.paid_amount,paid_on:b.purchase_date,method:b.payment_method}];totals(receipts.legacy);return {receipt:'legacy'};}
   const ref=p.split('/').at(-2),r=receipts[ref];
   if(p.endsWith('/corrections')){for(const c of b.changes){const row=r.lines.find(x=>x.id===c.id);if(c.delete)r.lines=r.lines.filter(x=>x.id!==c.id);else Object.assign(row,c.line);}return JSON.parse(JSON.stringify(totals(r)));}
   if(p.endsWith('/payments')){if(!r.payments.some(x=>x.request_key===b.request_key))r.payments.push({...b,id:r.payments.length+1});totals(r);if(failPayment){failPayment=false;throw Error('connection lost');}return JSON.parse(JSON.stringify(r));}
   throw Error('unexpected post '+p);
  }});
 w.v523FeedRead=(path)=>w.api(path);
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(asset('milk-decimal.js'));w.eval(asset('register-v486.js'));w.eval(asset('entry-keypad.js'));
 const declaration=name=>app.split(/\r?\n/).find(line=>line.startsWith('const '+name+'='));
 w.eval(['clean','money','input','select'].map(declaration).join('\n')+'\n'+extract('function v513LineTotal','function v513PayLabel')+extract('function v514ReceiptKey','function feedQuickScope')+extract('function v516PurchaseKey','function v500FeedHistory')+extract('function v517DraftDay','function v517CalendarMarkup')+extract('function v521PurchaseSetupMarkup','function v509PurchaseHistory'));
 const press=key=>mobile?w.DairyAIEntryKeys.press(key):d.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:({down:'ArrowDown',up:'ArrowUp',right:'ArrowRight',left:'ArrowLeft',next:'Enter'})[key],bubbles:true,cancelable:true}));
 const fill=(selector,value)=>{const el=$(selector);el.focus();el.value=value;el.dispatchEvent(new w.Event('input',{bubbles:true}));};
 const change=(selector,value)=>{const el=$(selector);el.value=value;el.dispatchEvent(new w.Event('change',{bubbles:true}));};
 const wait=async()=>{await new Promise(r=>setTimeout(r,15));};
 const render=()=>{$('#view').innerHTML=w.stockQuickMarkup();w.bindStockQuick();};
 return {dom,w,d,$,calls,errors,receipts,press,fill,change,wait,render,failBatch:()=>failBatch=true,failPayment:()=>failPayment=true};
};
for(const mobile of [true,false])test('v522 '+(mobile?'mobile':'laptop')+' purchase register: arrow entry, durable draft, left delete, one-step payment and exact retries',async()=>{
 const f=fixture(mobile),{w,d,$,calls,errors,press,fill,change,wait,render}=f;
 try{
  render();assert.equal($('#stockQuickPaid'),null);assert.equal($('#stockQuickMethod'),null);
  $('#stockQuickDealer')._v513Focus();press('down');assert.equal($('#stockQuickDealer').value,'1');press('next');
  assert.equal(d.activeElement._v513Select,$('#stockQuickProduct'));
  change('#stockQuickProduct','1');press('next');assert.equal(d.activeElement.id,'stockQuickQty');
  if(mobile){assert.equal($('#stockQuickQty').inputMode,'none');press('5');}else fill('#stockQuickQty','5');
  press('next');assert.equal(d.activeElement.id,'stockQuickBuy');assert.equal($('#stockQuickBuy').value,'1200');
  assert.equal($('#stockQuickSell'),null);assert.equal(d.querySelectorAll('.v513-entry-keypad:not([hidden])').length,mobile?1:0);
  fill('#stockQuickBuy','');assert.throws(()=>w.v516AddStockLine(),/Check dealer, date, feed, quantity and rates/);assert.equal(w.v516Purchase().rows.length,0);assert.equal(calls.length,0);fill('#stockQuickBuy','1200');
  if(!mobile)$('#stockQuickBuy').setSelectionRange(4,4);press('right');assert.equal(w.v516Purchase().rows.length,1);assert.equal(d.activeElement._v513Select,$('#stockQuickProduct'));assert.equal(calls.length,0);
  change('#stockQuickProduct','2');press('next');fill('#stockQuickQty','2');press('next');press('next');assert.equal(w.v516Purchase().rows.length,2);
  assert.ok($('#stockQuickDealer').disabled);assert.ok($('#stockQuickDay').disabled);change('#stockQuickProduct','3');fill('#stockQuickQty','4');press('next');press('next');assert.equal(w.v516Purchase().rows.length,3);
  w.feedQuickUI.purchase516=w.v516LoadPurchase('one');render();assert.equal(w.v516Purchase().rows.length,3);assert.equal(d.querySelectorAll('.v516-fade').length,2);
  $('#v516Review').click();assert.equal(d.querySelectorAll('.v516-group').length,1);assert.equal($('#stockQuickPaid'),null);const first=$('.v516-edit-sheet tbody tr');assert.ok(first.cells[0].querySelector('[data-v516-remove]'));assert.ok(first.cells[2].querySelector('input'));assert.equal(first.querySelectorAll('button:not(.v514-choice)').length,1);
  fill('.v516-edit-sheet tbody tr:first-child input[data-v516-cell="quantity"]','6');assert.equal(w.v516Purchase().rows[0].quantity,'6');assert.match(first.textContent,/7,?200/);
  $('.v516-edit-sheet tbody tr:nth-child(2) [data-v516-remove]').click();assert.equal(w.v516Purchase().rows.length,2);
  fill('#v522InitialAmount','1000');f.failBatch();await assert.rejects(w.v516ConfirmPurchase(),/connection lost/);assert.ok(w.v516Purchase().pending);assert.equal(d.querySelectorAll('[data-v516-cell]').length,0);
  w.feedQuickUI.purchase516=w.v516LoadPurchase('one');render();await w.v516ConfirmPurchase();await wait();assert.deepEqual(calls[0],calls[1]);assert.equal(w.v516Purchase().rows.length,0);assert.equal(w.state.feedTab,'purchaseHub');assert.equal(f.receipts['receipt-0'].paid,'1000');assert.equal(calls[0][1].payment.amount,'1000');assert.ok(calls[0][1].lines.every(row=>!('selling_price' in row)));await w.v516OpenReceipt('receipt-0');render();await wait();assert.ok($('#stockQuickPaid'));assert.equal($('#v516PaymentStage').querySelectorAll('.v516-edit-sheet tbody tr').length,2);
  fill('#stockQuickPaid','1000');f.failPayment();await assert.rejects(w.v516SavePayment(f.receipts['receipt-0']),/connection lost/);assert.ok(w.v516Purchase().operation);await w.v516RunOperation();await wait();assert.deepEqual(calls[2],calls[3]);assert.equal(f.receipts['receipt-0'].paid,'2000');
  fill('#v516ConfirmedRows input[data-v516-cell="quantity"]','5');assert.ok($('#v516SaveCorrections'));assert.ok($('#v516PaymentForm').hidden);await w.v516SaveCorrections(f.receipts['receipt-0']);await wait();assert.equal(f.receipts['receipt-0'].total,'8800');assert.equal(f.receipts['receipt-0'].paid,'2000');
  $('#v516ConfirmedRows td:first-child [data-v516-remove]').click();assert.ok($('#v516SaveCorrections'));await w.v516SaveCorrections(f.receipts['receipt-0']);await wait();assert.equal(f.receipts['receipt-0'].due,'800');
  $('#v516Finish').click();await wait();assert.equal(w.v516Purchase().stage,'entry');assert.equal(w.state.feedTab,'purchaseHistory');assert.equal(errors.length,0);
 }finally{f.dom.window.close();}
});
test('v516 retains the exact v514 in-flight purchase including the original payment',async()=>{
 const f=fixture(false),{w,$,calls,render,wait}=f;
 try{
  const body={dealer_id:1,purchase_date:DAY,paid_amount:'1000',payment_method:'CASH',lines:[{product_id:1,quantity:'5',purchase_rate:'1200',selling_price:'1220'}]};
  const r={id:'old-req',body,sig:JSON.stringify(body)};w.v514ReceiptStore('one',r);w.feedQuickUI.stockRequest=w.v514ReceiptRecovery('one');
  render();assert.equal($('#v516ReviewStage').querySelectorAll('[data-v516-cell]').length,0);await w.v516ConfirmPurchase();await wait();assert.deepEqual(calls[0],['/api/feed/dealer-receipts',{...body,idempotency_key:'old-req'}]);assert.equal(w.v514ReceiptRecovery('one'),null);assert.equal(f.receipts.legacy.paid,'1000');
 }finally{f.dom.window.close();}
});
test('a stale tab cannot silently overwrite another saved purchase draft',()=>{
 const f=fixture(false),{w,render}=f;
 try{render();w.v516PatchPurchase({input:{quantity:'5'}});const key=w.v516PurchaseKey('one');const raw=w.localStorage.getItem(key);w.localStorage.setItem(key,JSON.stringify({...JSON.parse(raw),input:{quantity:'6'}}));
  assert.throws(()=>w.v516PatchPurchase({input:{quantity:'10'}}),/Purchase changed in another tab/);
  assert.equal(JSON.parse(w.localStorage.getItem(key)).input.quantity,'6');
 }finally{f.dom.window.close();}
});

test('v517 retained v516 mixed dealer draft stays grouped; exact request survives reload',async()=>{
 const f=fixture(false),{w,$,calls,render,wait}=f;
 try{
  const rows=[{id:'a',dealer_id:1,purchase_date:DAY,product_id:1,quantity:'5',purchase_rate:'1200',selling_price:'1220'},{id:'b',dealer_id:2,purchase_date:DAY,product_id:2,quantity:'2',purchase_rate:'1600',selling_price:'1680'}];
  w.v516PatchPurchase({rows,stage:'review'});render();
  assert.equal(f.d.querySelectorAll('.v516-group').length,2);assert.equal($('#v517ReviewDay'),null);
  await w.v516ConfirmPurchase();await wait();assert.equal(calls[0][1].lines.length,2);assert.equal(w.v516Purchase().refs.length,2);
 }finally{f.dom.window.close();}
});

for(const mobile of [true,false])test('v521 '+(mobile?'mobile':'laptop')+' selects date and dealer before the register, then retains the original draft context',async()=>{
 const f=fixture(mobile),{w,d,$,calls,errors,press,fill,change,wait,render}=f;
 try{
  const originalApi=w.api;
  Object.assign(w,{dairyNavIcon:()=>'<svg></svg>',qs:o=>new URLSearchParams(o),
   api:async path=>path.includes('/purchase-register/day?')?{receipts:[]}:originalApi(path),
   go(){if(w.state.feedTab==='purchase'){render();const prod=$('#stockQuickProduct');prod?._v513Focus?.();}}
  });
  const setup=()=>{w.state.feedTab='purchaseSetup';$('#view').innerHTML=w.v521PurchaseSetupMarkup();w.v521BindPurchaseSetup();};
  setup();
  assert.equal($('#stockQuickForm'),null);
  assert.equal(d.querySelectorAll('#v521PurchaseSetup .v514-choice').length,0);
  const date=$('#v521PurchaseDate'),dealer=$('#v521PurchaseDealer');
  if(mobile){date.value='2026-12-25';dealer.value='2';$('#v521OpenRegister').click();}
  else{
   date.focus();press('up');assert.equal(date.value,'2026-12-25');press('next');assert.equal(d.activeElement,dealer);
   press('down');press('down');assert.equal(dealer.value,'2');press('next');
  }
  await wait();
  assert.equal(w.state.feedTab,'purchase');assert.equal($('#stockQuickDay').value,'2026-12-25');assert.equal($('#stockQuickDealer').value,'2');
  assert.ok($('.v521-register-identity').textContent.includes('Patil Traders'));
  assert.equal($('#stockQuickDealer').closest('.v517-purchase-header').hidden,true);
  assert.equal(w.v516Purchase().input.dealer_id,2);
  assert.ok($('#v521ChangeContext'));assert.equal(calls.length,0);
  change('#stockQuickProduct','1');press('next');fill('#stockQuickQty','5');press('next');press('next');press('down');
  assert.equal(w.v516Purchase().rows.length,1);assert.equal(w.v516Purchase().rows[0].dealer_id,2);assert.equal(w.v516Purchase().rows[0].purchase_date,'2026-12-25');
  assert.equal($('#v521ChangeContext'),null);
  assert.equal(d.querySelectorAll('.v513-entry-keypad:not([hidden])').length,mobile?1:0);
  setup();assert.ok($('#v521ResumePurchase'));assert.equal($('#v521PurchaseDealer'),null);assert.match($('.v521-draft-info').textContent,/Patil Traders/);
  $('#v521ResumePurchase').click();await wait();assert.equal(w.v516Purchase().rows[0].dealer_id,2);
  assert.equal($('#stockQuickDay').value,'2026-12-25');assert.equal(calls.length,0);assert.equal(errors.length,0);
 }finally{f.dom.window.close();}
});

test('v521 existing dealer/date is detected before register opening; choosing another dealer is permitted',async()=>{
 const f=fixture(false),{w,$,calls,wait,render}=f;
 try{
  Object.assign(w,{dairyNavIcon:()=>'<svg></svg>',qs:o=>new URLSearchParams(o),api:async()=>({receipts:[{dealer_id:1,receipt:'existing',voided:false}]}),go(){if(w.state.feedTab==='purchase')render();}});
  w.state.feedTab='purchaseSetup';$('#view').innerHTML=w.v521PurchaseSetupMarkup();w.v521BindPurchaseSetup();
  $('#v521PurchaseDealer').value='1';$('#v521OpenRegister').click();await wait();
  assert.equal(w.state.feedTab,'purchaseSetup');assert.match($('#v521SetupStatus').textContent,/already recorded/);assert.equal(w.v516Purchase().rows.length,0);assert.equal(calls.length,0);
  $('#v521PurchaseDealer').value='2';$('#v521PurchaseDealer').dispatchEvent(new w.Event('change',{bubbles:true}));assert.equal($('#v521SetupStatus').hidden,true);
  $('#v521OpenRegister').click();await wait();assert.equal(w.state.feedTab,'purchase');assert.equal(w.v516Purchase().input.dealer_id,2);
 }finally{f.dom.window.close();}
});
