'use strict';
const {test}=require('node:test'), assert=require('node:assert/strict'), fs=require('node:fs');
const {JSDOM}=require('jsdom'), vm=require('node:vm');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const DAY='2026-12-27';
const shift=(day,delta)=>{const d=new Date(day+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10);};
const asset=n=>fs.readFileSync(require.resolve('../ecosystem/'+n),'utf8');
function dom(){
 const d=new JSDOM('<div id="shell"><div id="view"></div></div>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=d.window;
 w.HTMLElement.prototype.scrollIntoView=function(){};
 Object.assign(w,{$:s=>w.document.querySelector(s),$$:s=>[...w.document.querySelectorAll(s)],t:(mr,en)=>en,clean:String,num:String,dairyDay:()=>DAY,v500ShiftDay:shift,ownerOfflineScope:()=>'dairy1',qs:o=>new URLSearchParams(o),money:n=>'₹'+Number(n).toFixed(2),btn:(name,action,kind,attrs='')=>'<button data-action="'+action+'" '+attrs+'>'+name+'</button>',termFor:day=>day<'2026-12-21'?{start:'2026-12-11',end:'2026-12-20'}:{start:'2026-12-21',end:'2026-12-31'},v516DayLabel:d=>d.split('-').reverse().join('/'),v516Purchase:()=>({rows:[],input:{},stage:'entry'}),feedQuickUI:{saleDateTerm:DAY,purchaseDateTerm:DAY,stockDay:DAY},state:{feedTab:'landing',feedRows:[],session:{role:'OWNER'}},go(){},toast(){},run:f=>f(),feedQuantity:n=>Number(n).toFixed(1),v510ShortName:n=>n,v513PayLabel:m=>m||'BILL',v486DeleteButton:()=>'<button data-delete>delete</button>',ownerKeepFocusedVisible(){},DairyAIRegister486:{icon:n=>'<svg aria-label="'+n+'"></svg>',quality:()=>false},confirm:()=>true});
 return {d,w,$:w.$,doc:w.document};
}
test('date boxes: both modules show only elapsed days; date opens day, receipt expands separately',async()=>{
 const {d,w,$,doc}=dom();
 try{
  const paths=[];w.api=async url=>{paths.push(url);return {rows:[{date:DAY,count:2,amount:'700'}],count:2,total:'700',receipts:[{receipt:'receipt-a',dealer_name:'A',total:'600',paid:'200',due:'400',credit:'0',count:2},{receipt:'receipt-b',dealer_name:'A',total:'100',paid:'0',due:'100',credit:'0',count:1}]};};
  w.eval(extract('function v517FeedSymbol(','function v509PurchaseHistory()'));
  assert.deepEqual([...w.v509FeedHome().matchAll(/data-value="([^"]+)"/g)].map(x=>x[1]),['saleHub','purchaseHub']);
  for(const kind of ['sale','purchase']){
   $('#view').innerHTML=w.v517CalendarMarkup(kind);await w.v517BindCalendar(kind);
   assert.equal(doc.querySelectorAll('[data-v517-day]').length,7);assert.equal($('[data-v517-day="2026-12-28"]'),null);assert.ok($('[data-v517-term="1"]').disabled);
   assert.match($('#v517TermTotal').textContent,/700.00/);assert.match($('[data-v517-count="'+DAY+'"]').textContent,/2/);
   $('[data-v517-day="'+DAY+'"]').click();assert.equal(w.state.feedTab,kind==='sale'?'saleDay':'purchaseDay');
  }
  $('#view').innerHTML=w.v517PurchaseDayMarkup();await w.v517BindPurchaseDay();
  assert.equal(doc.querySelectorAll('.v517-receipt').length,2);
  assert.match($('[data-v517-receipt="receipt-a"]').textContent,/400.00/);assert.match($('[data-v517-receipt="receipt-b"]').textContent,/100.00/);
  let opened;w.v516OpenReceipt=(ref,day)=>{opened=[ref,day];};$('[data-v517-receipt="receipt-b"]').click();assert.deepEqual(opened,['receipt-b',DAY]);assert.ok(paths.some(p=>p.includes('purchase-register/calendar')));
 }finally{d.window.close();}
});
test('milk review: only acknowledged send advances to next missing editable FAT/SNF, skipping completed, hidden and readonly rows',async()=>{
 const {d,w,$,doc}=dom();
 try{
  const row=(id,fat,snf,attr='',readOnly='')=>'<tr data-workflow-row="'+id+'" '+attr+'><td><input data-cell="litres" value="5.0" '+readOnly+'></td><td><input data-cell="fat" value="'+fat+'" '+readOnly+'></td><td><input data-cell="snf" value="'+snf+'" '+readOnly+'></td><td><button data-row="'+id+'">Send</button></td></tr>';
  $('#view').innerHTML='<table><tbody id="checkRows">'+row(1,'3.5','8.5')+row(2,'3.5','8.5')+row(3,'','', 'hidden')+row(4,'','','','readonly')+row(5,'3.4','')+row(6,'','')+'</tbody></table>';
  Object.assign(w,{state:{page:'check',workflowSeq:1,pendingReviewCount:6,workflowRows:[{id:1,version:1},{id:2,version:1},{id:3,version:1},{id:4,version:1},{id:5,version:1},{id:6,version:1}]},workflowVague:()=>false,v515Guard(){},reviewRegisterSaved:[],updatePendingBadge(){},post:async()=>({amount:'200',rate:'40'})});
  w.eval(extract('function v517ReviewTarget(','async function workflowMore('));
  const send=$('[data-row="1"]');send.focus();await w.prepareRow(send);
  assert.equal($('[data-workflow-row="1"]'),null);assert.equal(doc.activeElement,$('[data-workflow-row="5"] [data-cell="snf"]'));assert.equal(w.state.pendingReviewCount,5);
  const next=$('[data-row="2"]');next.focus();w.post=async()=>{throw Error('lost connection');};await assert.rejects(w.prepareRow(next),/lost connection/);assert.ok($('[data-workflow-row="2"]'));assert.equal(doc.activeElement,next);assert.equal(w.state.pendingReviewCount,5);
 }finally{d.window.close();}
});
test('collector capture accepts between-cell FAT/SNF while owner pricing and collector SALE remain strict',()=>{
 const pricing=require('../ecosystem/offline-pricing.js'),source=asset('collector-fast.js');
 const chart={id:1,purpose:'PURCHASE',milk_type:'cow',chart_type:'FAT_SNF_MATRIX',match_policy:'EXACT_MATCH',effective_from:'2026-12-21',fats:[30000,40000],snfs:[80000,90000],rates:[400000,440000,420000,460000]};
 const bundle={schema:1,valid_from:'2026-12-21',valid_until:'2026-12-31',charts:[chart,{...chart,purpose:'SALE'}],rules:{}};
 const ctx={window:{DairyAIOfflinePricing:pricing},collectorPricing:{current:()=>bundle}};
 vm.runInNewContext(source.slice(source.indexOf(' function collectorQualityIssues('),source.indexOf(' function collectorQualityGuard(')),ctx);
 const body={milk_type:'cow',collection_date:DAY,fat:'3.5',snf:'8.5'};
 assert.deepEqual(ctx.collectorQualityIssues(body),{});assert.ok(Object.keys(pricing.qualityIssues(bundle,body)).length);assert.ok(Object.keys(ctx.collectorQualityIssues({...body,purpose:'SALE'})).length);assert.deepEqual(ctx.collectorQualityIssues({...body,fat:'5.2',snf:'7.3'}),{});assert.ok(ctx.collectorQualityIssues({...body,snf:'5'}).snf);
});

for(const mobile of [true,false])test('actual feed sale register '+(mobile?'mobile keypad':'laptop keyboard')+' saves each day entry and starts the next farmer, default bill and cash option',async()=>{
 const {d,w,$,doc}=dom();
 try{
  const products=[{id:1,product_name:'Kandi',unit:'BAG',purchase_price:1200,selling_price:1220,available_quantity:60,sales_count:10},{id:2,product_name:'Hira',unit:'BAG',purchase_price:1600,selling_price:1680,available_quantity:20}];
  const customers=[{id:11,code:'1',name:'Farmer A',center_id:1,active:true}];const calls=[],errors=[];
  Object.assign(w,{state:{products,customers,centers:[{id:1,name:'Centre'}],session:{role:'OWNER'},lang:'en'},feedQuickUI:{saleDay:DAY,centre:'1',seq:0},matchMedia:()=>({matches:mobile}),centerLabel:()=> 'Centre',feedUnit:u=>u,scrollBy(){},scrollTo(){},v486Advise(){},v528ClearFeedWarning(){},value:id=>$('#'+id)?.value||'',productOptions:()=>products.map(p=>[p.id,p.product_name]),milkRequestId:()=>String(calls.length+1),validCalendarDate:d=>/^\d{4}-\d{2}-\d{2}$/.test(d),
   ownerDurablePost:async(path,body)=>{calls.push({path,body});return {queued:false};},api:async path=>({rows:path.includes('/day-entries')?calls.flatMap(({body})=>body.items.map(i=>({farmer_id:body.customer_id,product_id:i.product_id,quantity:i.quantity,amount:products.find(x=>x.id===i.product_id).selling_price*Number(i.quantity),request_id:body.idempotency_key}))):[],count:calls.length}),DairyAIOwnerOffline:{queueList:async()=>[]},flowingRegisterMarkup:()=>'',run:async f=>{try{return await f();}catch(e){errors.push(e);}},});
  w.eval(asset('milk-decimal.js'));w.eval(asset('register-v486.js'));w.eval(asset('entry-keypad.js'));
  w.eval(['input','select'].map(n=>app.split(/\r?\n/).find(l=>l.startsWith('const '+n+'='))).join('\n')+'\n'+extract('function v513LineTotal(','function v516PurchaseKey('));
  $('#view').innerHTML=w.feedQuickMarkup();w.bindFeedQuick();
  const press=key=>mobile?w.DairyAIEntryKeys.press(key):doc.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:({next:'Enter',down:'ArrowDown',right:'ArrowRight'})[key],bubbles:true,cancelable:true}));
  const fill=(id,value)=>{const el=$('#'+id);el.focus();el.value=value;el.dispatchEvent(new w.Event('input',{bubbles:true}));};
  const wait=()=>new Promise(r=>setTimeout(r,25));
  fill('feedQuickRoll','1');assert.match($('#feedQuickName').textContent,/Farmer A/);press('next');assert.equal(doc.activeElement._v513Select,$('#feedQuickProduct'));press('down');assert.equal($('#feedQuickProduct').value,'2');press('next');
  assert.equal(doc.activeElement.id,'feedQuickQty');fill('feedQuickQty','2');assert.match($('#feedQuickPrice').textContent,/3360/);
  if(mobile){assert.equal($('#feedQuickQty').inputMode,'none');assert.equal(doc.querySelectorAll('.v513-entry-keypad:not([hidden])').length,1);}
  press('down');assert.equal(doc.activeElement._v513Select,$('#feedQuickPayment'));press('next');assert.equal(doc.activeElement.id,'feedQuickPaymentAmount');press('next');await wait();assert.equal(calls.length,1);assert.equal(calls[0].body.sale_date,DAY);assert.equal(calls[0].body.payment_mode,'BILL');assert.equal(calls[0].body.auto_notify,true);assert.equal(doc.activeElement.id,'feedQuickRoll');
  fill('feedQuickRoll','1');press('next');press('next');fill('feedQuickQty','3');assert.match($('#v519FeedDuplicate').textContent,/Feed already recorded/);press('next');press('next');press('next');await wait();assert.equal(calls.length,1);assert.equal($('#feedQuickQty').value,'3');
  fill('feedQuickRoll','1');press('next');$('#feedQuickProduct').value='1';$('#feedQuickProduct').dispatchEvent(new w.Event('change',{bubbles:true}));press('next');fill('feedQuickQty','1');press('next');press('down');assert.equal($('#feedQuickPayment').value,'CASH');press('next');fill('feedQuickPaymentAmount','500');press('next');await wait();
  assert.equal(calls.length,2);assert.equal(calls[1].body.payment_mode,'CASH');assert.equal(calls[1].body.payment_amount,'500.00');assert.equal($('#feedQuickPayment').value,'BILL');assert.equal(errors.length,0);
 }finally{d.window.close();}
});
