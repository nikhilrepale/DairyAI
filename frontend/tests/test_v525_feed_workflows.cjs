'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const register=fs.readFileSync(require.resolve('../ecosystem/register-v486.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const DAY='2026-12-28',people=[{id:7,code:'7',name:'Farmer Seven',center_id:1,active:true},{id:8,code:'8',name:'Farmer Eight',center_id:1,active:true}];
const tick=()=>new Promise(r=>setTimeout(r,10));
for(const width of [390,1440]){
 test('v525 owner '+width+'px: term sheet, farmer history and contextual register return',async()=>{
  const dom=new JSDOM('<main id="view"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=q=>d.querySelector(q),$$=q=>[...d.querySelectorAll(q)];let lastArgs,loaded=0,nav;
  try{
   Object.defineProperty(w,'innerWidth',{value:width});w.eval(register);
   Object.assign(w,{$,$$,t:(_m,e)=>e,clean:String,money:v=>'₹'+v,state:{page:'feed',feedTab:'history',feedMode:'term',feedDay:DAY,customers:people,feedRows:[],feedSort:'desc',session:{role:'OWNER'}},feedQuickUI:{historyDay:DAY,saleDay:DAY},dairyDay:()=>DAY,termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),centerLabel:()=> 'Centre',v524FilterIcon:()=>'',dairyNavIcon:()=>'<svg data-notebook></svg>',btn:(label,action)=>'<button data-action="'+action+'">'+label+'</button>',v520CardKeys(){},ledgerConfirmDiscard:()=>true,v531GuardNavigation:()=>false,v509FeedDiscard:()=>true,v517SaleDiscard:()=>true,v516PurchaseBack:()=>false,v528FeedDeleting:false,v528FeedReview:{busy:false,fromHome:false},validCalendarDate:()=>true,toast(){},run:fn=>fn(),go:(_page,opt)=>{nav=opt; if(opt?.feedTab)w.state.feedTab=opt.feedTab;},feedLedgerLoad:async()=>{loaded++;lastArgs=w.feedLedgerArgs();},ownerOfflineScope:()=> 'scope'});
   w.eval(take('function v525FeedSheet','function feedLedgerCount')+take('function v500FeedHistory','function v509FeedDiscard')+take('function v517SaleDayMarkup','function v517SaleRows')+take('async function v517BindSaleDay','function v517SaleDiscard')+take('function ownerPageBack','async function go('));
   $('#view').innerHTML=w.v500FeedHistory();w.v500BindFeedHistory();await tick();
   assert.equal(lastArgs.start,'2026-12-21');assert.equal(lastArgs.end,DAY);assert.ok($('#feedLedgerRows'));assert.equal($$('[data-feed-history-day]').length,0);
   assert.ok($('#v517OpenSale svg'));$('#v517OpenSale').click();assert.equal(w.state.feedTab,'sales');assert.equal(w.feedQuickUI.v525RegisterContext.mode,'term');
   w.ownerPageBack();assert.equal(nav.feedTab,'history');assert.equal(w.state.feedMode,'term');
   $('#view').innerHTML=w.v500FeedHistory();w.v500BindFeedHistory();$('[data-v500-feed-mode=farmer]').click();
   $('#view').innerHTML=w.v500FeedHistory();w.v500BindFeedHistory();assert.equal($$('[data-feed-farmer]').length,2);$('[data-feed-farmer="7"]').click();
   $('#view').innerHTML=w.v500FeedHistory();w.v500BindFeedHistory();await tick();assert.equal(lastArgs.farmer_id,7);assert.equal(lastArgs.all_history,true);
   $('#v517OpenSale').click();assert.equal(w.feedQuickUI.v525RegisterContext.farmer,7);w.ownerPageBack();assert.equal(w.state.feedMode,'farmer');assert.equal(w.state.feedFarmerId,7);assert.equal(w.feedQuickUI.historyOpen,true);
   w.ownerPageBack();assert.equal(w.feedQuickUI.historyOpen,false);assert.equal(w.state.feedMode,'farmer');assert.ok(loaded>=3);
  }finally{dom.window.close();}
 });
 test('v525 collector '+width+'px: static farmer, loop saves once, duplicate rejected',async()=>{
  const dom=new JSDOM('<main id="host"></main>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=q=>d.querySelector(q);let saved=[],keys;
  try{
   Object.defineProperty(w,'innerWidth',{value:width});w.eval(register);w.DairyAIEntryKeys={bind(_line,opt){keys=opt;}};
   const opt={scope:'collector:'+width,single:true,mode:'date',start:DAY,end:DAY,fixedFarmer:7,people,products:[{id:1,name:'Feed A',price:100,available:10,unit:'BAG'},{id:2,name:'Feed B',price:200,available:10,unit:'BAG'}],duplicate:r=>saved.find(x=>x.person===r.person&&x.product===r.product),save:async r=>saved.push({...r}),notify(){},refresh:async()=>{}};
   w.DairyAIRegister486.feedRegister($('#host'),opt);
   assert.equal($('[data-field=roll]').value,'7');assert.ok($('[data-field=roll]').readOnly);assert.match($('.v487-roll-name').textContent,/Farmer Seven/);
   assert.deepEqual(Array.from(keys.fields(),e=>e.dataset.field),['product','quantity','payment_mode','payment_amount']);
   $('[data-field=quantity]').value='2';$('[data-field=quantity]').dispatchEvent(new w.Event('input',{bubbles:true}));keys.save();await tick();
   assert.equal(saved.length,1);assert.equal(saved[0].person,7);assert.equal(saved[0].day,DAY);assert.equal($('[data-field=roll]').value,'7');assert.equal($('[data-field=quantity]').value,'');
   $('[data-field=quantity]').value='3';$('[data-field=quantity]').dispatchEvent(new w.Event('input',{bubbles:true}));keys.save();await tick();assert.equal(saved.length,1);assert.match($('.v487-feed-price').textContent,/Feed already recorded|खाद्य आधीच नोंदले आहे/);
   $('[data-field=product]').value='2';$('[data-field=product]').dispatchEvent(new w.Event('change',{bubbles:true}));keys.save();await tick();assert.equal(saved.length,2);assert.equal(saved[1].person,7);
  }finally{dom.window.close();}
 });
}
