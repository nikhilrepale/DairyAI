'use strict';
// Production functions and markup with isolated, tenant-scoped API fixtures.
// The Playwright companion covers actual layout and device input when Chromium is installed.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const DAY='2026-12-27',scope='test:owner:1';
const pause=()=>new Promise(r=>setTimeout(r,10));
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
function setup(mobile=false){
 const d=new JSDOM('<div id="shell"><main id="view"></main></div>',{url:'https://v520.test.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=d.window,doc=w.document,$=s=>doc.querySelector(s);
 const dealers=[{id:1,name:'Mundada Traders',purchases:'148000',paid:'4000',opening_balance:'0',balance:'144000'},{id:2,name:'Patil Traders',purchases:'40000',paid:'30000',opening_balance:'0',balance:'10000'},{id:3,name:'Credit Dealer',purchases:'0',paid:'800',opening_balance:'0',balance:'-800'}];
 const paths=[],writes=[],errors=[];
 let purchase={rows:[],input:{},stage:'entry'},draft=false,tenant=scope,failPayment=false,holdDealer=null;
 const options=(id,label,opts,selected)=>'<div class="field"><label for="'+id+'">'+label+'</label><select id="'+id+'">'+opts.map(([key,n])=>'<option value="'+key+'" '+(String(key)===String(selected)?'selected':'')+'>'+n+'</option>').join('')+'</select></div>';
 const card=(id,total,paid)=>({receipt:'receipt-'+id,dealer_id:id,dealer_name:dealers[id-1].name,purchase_date:DAY,count:2,total,due:String(Number(total)-Number(paid)),credit:'0'});
 const pathToLedger=id=>({dealer:{...dealers[id-1]},purchases:[{id:20+id,date:DAY,product:'Feed',quantity:'2',amount:'8000',receipt:'receipt-'+id}],payments:[{id:100+id,date:DAY,amount:'2000',method:'CASH',purchase_id:20+id}]});
 w.HTMLElement.prototype.scrollIntoView=function(){};
 w.DairyAIRegister486={icon:()=>''};
 w.matchMedia=()=>({matches:mobile});
 Object.assign(w,{$,$$:s=>[...doc.querySelectorAll(s)],t:(m,e)=>e,clean:s=>String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/"/g,'&quot;'),num:String,money:n=>'₹'+Number(n).toLocaleString('en-IN'),loading:()=>'<span>Loading</span>',empty:s=>s,dairyDay:()=>DAY,termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),compactTermLabel:()=> '21–31 Dec',ownerOfflineScope:()=>tenant,qs:o=>new URLSearchParams(o),v516DayLabel:d=>d,v532Summary:rows=>rows.map(([k,v])=>k+v).join(" "),value:id=>$('#'+id)?.value||'',select:options,input:(id,label,val,type,extra='')=>'<div class="field"><label for="'+id+'">'+label+'</label><input id="'+id+'" value="'+val+'" type="'+type+'" '+extra+'></div>',table:(heads,rows)=>'<table><thead><tr>'+heads.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows+'</tbody></table>',feedQuantity:String,dairyNavIcon:n=>'<svg aria-hidden="true"></svg>',btn:(label,action,cls,attrs)=>'<button data-action="'+action+'" '+attrs+'>'+label+'</button>',v516Purchase:()=>purchase,v516PatchPurchase:changes=>(purchase={...purchase,...changes}),v517DraftDay:()=>DAY,v517HasPurchaseDraft:()=>draft,feedUnit:x=>x,v513DealerDialog(){},v536ViewReceipt:r=>w.opened=r,v500ShiftDay:()=>DAY,go(){},state:{page:'feed',feedTab:'accounts',session:{role:'OWNER'}},feedQuickUI:{purchaseHistoryMode:'term',accountDealer:'',v520AccountOpen:false},validCalendarDate:v=>/^\d{4}-\d{2}-\d{2}$/.test(v),milkRequestId:()=> 'stable-request',v516Definite:e=>e.status===422,toast(){},run:async f=>{try{return await f();}catch(e){errors.push(e.message);}},api:async path=>{
  paths.push(path);if(path==='/api/feed/dashboard')return {total_inventory_value:'114800',products:[{id:1,product_name:'Hira',available_quantity:'23',unit:'BAG'},{id:2,product_name:'Kandi',available_quantity:'65',unit:'BAG'}]};
  if(path.includes('/calendar?'))return {count:3,total:'188000'};
  if(path.includes('/accounts?'))return {dealers:dealers.map(x=>({...x})),purchase_total:'188000',dealer_due:String(dealers.reduce((n,x)=>n+Math.max(0,Number(x.balance)),0))};
  if(path.includes('/purchase-register/day?'))return {receipts:[]};
  if(path==='/api/feed/dealers')return dealers.map(x=>({id:x.id,name:x.name}));
  if(path.includes('/ledger?')){const id=Number(path.split('/')[4]);if(holdDealer&&holdDealer.id===id){await holdDealer.wait;}return pathToLedger(id);}
  if(path.includes('dealer-history?')){const id=Number(new URLSearchParams(path.split('?')[1]).get('dealer_id'));return {receipts:[card(id,'8000','2000')],total:'8000'};}
  if(path.includes('/history?'))return {receipts:[card(1,'8000','2000'),card(2,'40000','30000')],total:'48000'};
  throw Error('Unexpected API '+path);
 },post:async(path,body)=>{writes.push({path,body});if(failPayment)throw Object.assign(Error('Offline'),{status:503});const id=Number(path.split('/')[4]);const x=dealers[id-1];x.paid=String(Number(x.paid)+Number(body.amount));x.balance=String(Number(x.balance)-Number(body.amount));return {id:1};}});
 w.v523FeedRead=(path)=>w.api(path);
 // Include only actual view constructors and bindings; production storage/write logic is unchanged.
 w.eval(extract('function v517FeedSymbol(','function v517FeedRange('));
 w.eval(extract('function v520PurchaseHub(','function v509StockDetail('));
 w.eval(extract('function v513AccountsMarkup(','async function v513CancelPurchase('));
 const paint=html=>$('#view').innerHTML='<section class="panel v509-feed-workspace">'+html+'</section>';
 const key=(el,k)=>el.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}));
 return {d,w,doc,$,paths,writes,errors,dealers,paint,key,setDraft:v=>draft=v,setTenant:v=>tenant=v,setFail:v=>failPayment=v,hold:id=>{let release;holdDealer={id,wait:new Promise(r=>release=r)};return release;}};
}
test('premium hub has four destinations, independent actual read summaries and recoverable entry',async()=>{
 const f=setup();try{
  const {w,$,doc,paint,key,paths}=f;paint(w.v520PurchaseHub());await w.v520BindPurchaseHub(()=>true);
  assert.deepEqual([...doc.querySelectorAll('.v520-hub-card')].map(b=>b.dataset.value),['purchaseSetup','purchaseHistory','accounts','stock']);
  assert.equal($('.v520-hero-action').dataset.value,'purchaseSetup');
  assert.equal($('#v520HubTotal').textContent,'₹1,88,000');assert.equal($('#v520HubDue').textContent,'₹1,54,000');assert.equal($('#v520HubStock').textContent,'₹1,14,800');assert.match($('#v520HubHistory').textContent,/3 purchases/);assert.match($('#v521HubDealers').textContent,/Mundada Traders₹1,44,000Patil Traders₹10,000/);assert.match($('#v521HubStockItems').textContent,/Hira23 BAGKandi65 BAG/);
  assert.equal(paths.length,3);assert.ok(paths.every(path=>path.startsWith('/api/feed/')));
  const cards=doc.querySelectorAll('.v520-hub-card');cards[0].focus();key(cards[0],'ArrowRight');assert.equal(doc.activeElement,cards[1]);key(cards[1],'End');assert.equal(doc.activeElement,cards[3]);
  f.setDraft(true);paint(w.v520PurchaseHub());assert.match($('.v520-hero-action').textContent,/Resume purchase/);
 }finally{f.d.window.close();}
});
for(const mobile of [false,true])test((mobile?'mobile':'laptop')+' history focus, supplier selection, cards and safe payment',async()=>{
 const f=setup(mobile);try{
  const {w,$,doc,paint,key,writes,paths}=f;
  paint(w.v509PurchaseHistory());await w.v509BindPurchaseHistory();
  const modes=doc.querySelectorAll('[data-v519-purchase-mode]');modes[0].focus();key(modes[0],'ArrowRight');assert.equal(doc.activeElement,modes[1]);modes[1].click();await pause();
  assert.equal($('#v519HistoryDealerSelect'),doc.activeElement);assert.equal($('[data-v519-purchase-mode=dealer]').getAttribute('aria-pressed'),'true');
  const select=$('#v519HistoryDealerSelect');select.value='2';select.dispatchEvent(new w.Event('change',{bubbles:true}));await pause();assert.ok(paths.some(p=>p.includes('dealer-history?dealer_id=2')));
  assert.match($('.v519-receipt-card').textContent,/Patil Traders/);key(select,'Enter');assert.equal(doc.activeElement,$('.v519-receipt-card'));
  paint(w.v513AccountsMarkup());await w.v513BindAccounts();assert.equal($('#v519AccountDealer'),null);
  const cards=doc.querySelectorAll('[data-v520-dealer]');assert.equal(cards.length,3);assert.match(cards[0].textContent,/₹4,000.*₹1,44,000/);assert.match(cards[2].textContent,/Credit₹800/);
  cards[0].focus();key(cards[0],'ArrowDown');assert.equal(doc.activeElement,cards[1]);cards[1].click();await pause();
  assert.equal($('[data-v520-dealer="2"]').getAttribute('aria-expanded'),'true');assert.equal($('#v520DealerDetail').hidden,false);
  assert.equal($('#v520DealerPayment'),doc.activeElement);assert.match($('#v520DealerDetail h3').textContent,/Patil/);
  assert.equal($('#v520DealerPayPanel').hidden,true);$('#v520DealerPayment').click();assert.equal($('#v520DealerPayPanel').hidden,false);assert.equal($('#v520DealerRecords').hidden,false);
  if(!mobile)assert.equal(doc.activeElement,$('#v513DealerAmount'));
  $('#v513DealerAmount').value='500';assert.equal($('#v513DealerMethod'),null);
  const form=$('#v513DealerPayForm');form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await pause();
  assert.equal(writes.length,1);assert.equal(writes[0].path,'/api/feed/dealers/2/allocated-payments');assert.equal(writes[0].body.request_key,'stable-request');assert.equal(writes[0].body.amount,'500');assert.equal(writes[0].body.method,'UNKNOWN');
  assert.match($('[data-v520-dealer="2"]').textContent,/₹30,500.*₹9,500/);assert.equal(w.localStorage.length,0);assert.equal(w.feedQuickUI.accountDealer,'2');assert.equal(f.errors.length,0);
 }finally{f.d.window.close();}
});
test('failed payment keeps v519 recovery payload and retries exactly the same request after navigating',async()=>{
 const f=setup();try{
  const {w,$,paint,writes}=f;paint(w.v513AccountsMarkup());await w.v513BindAccounts();$('[data-v520-dealer="1"]').click();await pause();$('#v520DealerPayment').click();$('#v513DealerAmount').value='2000';f.setFail(true);
  $('#v513DealerPayForm').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await pause();
  const key='dairyai-v519-dealer-payment:'+scope+':1';const saved=JSON.parse(w.localStorage.getItem(key));assert.equal(saved.id,'stable-request');assert.equal(saved.body.amount,'2000');
  $('[data-v520-dealer="2"]').click();await pause();$('[data-v520-dealer="1"]').click();await pause();
  assert.equal($('#v520DealerPayPanel').hidden,false);assert.equal($('#v513DealerAmount').disabled,true);assert.equal($('#v513DealerAmount').value,'2000');
  f.setFail(false);$('#v513DealerPayForm').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await pause();
  assert.equal(writes.length,2);assert.deepEqual(writes[0],writes[1]);assert.equal(w.localStorage.getItem(key),null);
 }finally{f.d.window.close();}
});
test('late responses cannot replace a different selected dealer and manager cannot record payment',async()=>{
 const f=setup();try{
  const {w,$,paint}=f;paint(w.v513AccountsMarkup());await w.v513BindAccounts();const release=f.hold(1);
  $('[data-v520-dealer="1"]').click();$('[data-v520-dealer="2"]').click();await pause();release();await pause();assert.match($('#v520DealerDetail h3').textContent,/Patil/);
  w.state.session.role='MANAGER';$('[data-v520-dealer="3"]').click();await pause();assert.equal($('#v513DealerPayForm'),null);assert.equal($('#v520DealerPayment'),null);assert.match($('#v520DealerDetail').textContent,/Credit.*₹800/);
 }finally{f.d.window.close();}
});
test('real feed route handlers open the hub, register, history and supplier detail with one-step back',async()=>{
 const f=setup(true);try{
  const {w,$,doc}=f;
  Object.assign(w,{feedQuickScope(){},ledgerConfirmDiscard:()=>true,v516PurchaseBack:()=>false,v528FeedDeleting:false,v528FeedReview:{busy:false,fromHome:false},v516Groups:()=>[],v531GuardNavigation:()=>false,v509FeedDiscard:()=>true,stockQuickMarkup:()=>'<form id="stockQuickForm"></form>',bindStockQuick(){},v517SaleDiscard:()=>true,feedStockMarkup:()=>'<div>stock</div>'});
  const savedApi=w.api;w.api=async(path,...args)=>path==='/api/feed/products'?[]:savedApi(path,...args);
  w.eval(extract('function v509FeedHome()','function v520PurchaseHub()'));
  w.eval('let feedPageSeq=0;'+extract('async function feedPage()','// Product catalog stores only'));
  w.eval(extract('function ownerPageBack()','async function rulesPage()'));
  const action=app.slice(app.indexOf(' feedTab:el=>'),app.indexOf('\n v509AddFeedDay:',app.indexOf(' feedTab:el=>'))).trim().replace(/,$/,'');
  w.eval('window.navigateFeed=({'+action+'}).feedTab;');
  w.go=(_page,opt={})=>{if(opt.feedTab)w.state.feedTab=opt.feedTab;return w.feedPage(opt.motion);};w.state.feedTab='landing';w.state.feedMode='date';await w.feedPage();
  w.navigateFeed($('[data-value=purchaseHub]'));await pause();
  assert.equal(w.state.feedTab,'purchaseHub');assert.equal(doc.querySelectorAll('.v520-hub-card').length,4);
  w.navigateFeed($('.v520-hero-action'));await pause();assert.equal(w.state.feedTab,'purchaseSetup');assert.ok($('#v521PurchaseSetup'));
  $('#v521PurchaseDealer').value='2';$('#v521PurchaseSetup').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));await pause();assert.equal(w.state.feedTab,'purchase');assert.ok($('#stockQuickForm'));assert.equal(w.v516Purchase().input.dealer_id,2);
  w.ownerPageBack();await pause();assert.equal(w.state.feedTab,'purchaseSetup');w.ownerPageBack();await pause();assert.equal(w.state.feedTab,'purchaseHub');assert.ok($('.v520-hero-action'));
  w.navigateFeed($('[data-value=purchaseHistory]'));await pause();assert.equal(w.state.feedTab,'purchaseHistory');
  w.ownerPageBack();await pause();assert.equal(w.state.feedTab,'purchaseHub');
  w.navigateFeed($('[data-value=accounts]'));await pause();assert.equal(w.state.feedTab,'accounts');
  $('[data-v520-dealer="1"]').click();await pause();assert.equal($('#v520DealerDetail').hidden,false);
  w.ownerPageBack();assert.equal(w.state.feedTab,'accounts');assert.equal($('#v520DealerDetail').hidden,true);assert.equal($('[data-v520-dealer="1"]'),doc.activeElement);
  w.ownerPageBack();await pause();assert.equal(w.state.feedTab,'purchaseHub');w.ownerPageBack();await pause();assert.equal(w.state.feedTab,'landing');
 }finally{f.d.window.close();}
});
