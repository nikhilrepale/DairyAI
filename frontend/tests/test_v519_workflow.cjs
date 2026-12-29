'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const {JSDOM}=require('jsdom');
const read=p=>fs.readFileSync(require.resolve('../'+p),'utf8');
function storage(script,exportName){
 const w={indexedDB:new IDBFactory(),IDBKeyRange,navigator:{},setTimeout,clearTimeout,crypto:require('node:crypto').webcrypto};
 const c=vm.createContext({...w,window:w,globalThis:w,IDBKeyRange});vm.runInContext(read(script),c);return w[exportName];
}
const day='2026-12-27',scope='dairy:owner:1';
const payload=(id,product=1,date=day,farmer=11)=>({idempotency_key:id,customer_id:farmer,sale_date:date,items:[{product_id:product,quantity:'2'}],payment_mode:'BILL',auto_notify:true});
test('owner IndexedDB atomic duplicate guard retains original, retry, distinct products, dates and scopes',async()=>{
 const s=storage('owner-offline.js','DairyAIOwnerOffline');
 const op=(id,product,date,farmer)=>({id,path:'/api/feed/sales',body:payload(id,product,date,farmer),at:1});
 const a=op('a'),b=op('b');
 const results=await Promise.all([s.enqueueFeed(scope,a),s.enqueueFeed(scope,b)]);
 assert.equal(results.filter(Boolean).length,1);assert.equal((await s.queueList(scope)).length,1);
 const kept=(await s.queueList(scope))[0];assert.equal(await s.enqueueFeed(scope,kept),null);
 assert.equal(await s.enqueueFeed(scope,op('c',2)),null);
 assert.equal(await s.enqueueFeed(scope,op('d',1,'2026-12-26')),null);
 assert.equal(await s.enqueueFeed('another-scope',b),null);
 assert.equal((await s.queueList(scope)).length,3);
});
test('collector IndexedDB duplicate compares all pending sales and isolates dairy scope',async()=>{
 const s=storage('ecosystem/collector-offline.js','DairyAICollectorOffline');
 const row=(id,product=1,scopeId=scope)=>({key:id,scope:scopeId,payload:payload(id,product),status:'QUEUED'});
 const results=await Promise.all([s.enqueueNewFeed(row('a')),s.enqueueNewFeed(row('b'))]);
 assert.equal(results.filter(Boolean).length,1);
 assert.equal(await s.enqueueNewFeed(row('c',2)),null);
 assert.equal(await s.enqueueNewFeed(row('d',1,'other')),null);
 assert.equal((await s.feedPending(scope)).length,2);
});
test('mobile device history back invokes same app handler, never leaves document; laptop untouched',async()=>{
 for(const mobile of [true,false]){
  const d=new JSDOM('<main></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=d.window;
  try{w.matchMedia=()=>({matches:mobile});w.eval(read('ecosystem/entry-keypad.js'));let count=0;
   w.DairyAIEntryKeys.installBack(()=>count++,()=>true,()=>true);
   assert.equal(w.history.length,mobile?2:1);
   if(mobile){w.history.back();await new Promise(r=>setTimeout(r,30));assert.equal(count,1);assert.equal(w.history.state.v519Back,true);assert.equal(w.location.href,'https://fixture.invalid/');}
  }finally{d.window.close();}
 }
});
test('collector duplicate warning remains inline and does not save or notify',async()=>{
 const d=new JSDOM('<main id="host"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=d.window,doc=w.document,$=s=>doc.querySelector(s);
 try{w.matchMedia=()=>({matches:false});w.eval(read('ecosystem/register-v486.js'));let saves=0;
  w.DairyAIRegister486.feedRegister($('#host'),{scope,single:true,mode:'date',start:day,end:day,people:[{id:11,code:'1',name:'Farmer'}],products:[{id:1,name:'Feed',unit:'BAG',price:20,available:50}],duplicate:r=>Number(r.person)===11?{quantity:'2',amount:40}:null,save:async()=>saves++,notify(){}});
  for(const [field,v] of [['roll','1'],['quantity','3']]){const el=$('[data-field='+field+']');el.value=v;el.dispatchEvent(new w.Event('input',{bubbles:true}));}
  assert.match($('.v487-feed-price').textContent,/खाद्य आधीच/);$('[data-save]').click();await new Promise(r=>setTimeout(r,10));
  assert.equal(saves,0);assert.equal($('[data-field=quantity]').value,'3');assert.match($('.v487-feed-price').textContent,/खाद्य आधीच/);
 }finally{d.window.close();}
});
test('owner purchase history renders receipt cards for term and all-time selected dealer',async()=>{
 const d=new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=d.window,$=s=>w.document.querySelector(s),app=read('app.js');
 try{
  const paths=[],card={receipt:'receipt-1',dealer_id:1,dealer_name:'Dealer A',purchase_date:day,count:2,total:'8000',due:'3000',credit:'0'};
  Object.assign(w,{$,$$:s=>[...w.document.querySelectorAll(s)],feedQuickUI:{purchaseHistoryMode:'term'},termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),dairyDay:()=>day,t:(m,e)=>e,clean:String,num:String,money:n=>'₹'+n,loading:()=>'',compactTermLabel:()=> '21–31 Dec',ownerOfflineScope:()=>scope,qs:o=>new URLSearchParams(o),v516DayLabel:d=>d,feedQuantity:String,value:id=>$('#'+id)?.value||'',empty:s=>s,run:f=>f(),go(){},select:(id,l,opts,v)=>'<select id="'+id+'">'+opts.map(([key,name])=>'<option value="'+key+'" '+(String(key)===String(v)?'selected':'')+'>'+name+'</option>').join('')+'</select>',api:async path=>{paths.push(path);if(path==='/api/feed/dealers')return [{id:1,name:'Dealer A'}];return {receipts:[card],total:'8000'};},v536ViewReceipt:r=>w.opened=r});
  w.eval(app.slice(app.indexOf('function v509PurchaseHistory()'),app.indexOf('function v509StockDetail(')));
  $('#view').innerHTML=w.v509PurchaseHistory();await w.v509BindPurchaseHistory();assert.match($('.v519-receipt-card').textContent,/Dealer A.*2 items.*8000.*3000/);$('.v519-receipt-card').click();assert.equal(w.opened,'receipt-1');
  w.feedQuickUI.purchaseHistoryMode='dealer';w.feedQuickUI.historyDealer='1';$('#view').innerHTML=w.v509PurchaseHistory();await w.v509BindPurchaseHistory();assert.equal($('[data-v509-purchase-term]'),null);assert.ok(paths.some(p=>p.includes('dealer-history?dealer_id=1')));assert.ok($('.v519-receipt-card'));
 }finally{d.window.close();}
});
