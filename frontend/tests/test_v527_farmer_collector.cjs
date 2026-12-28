'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const read=name=>fs.readFileSync(path.join(__dirname,'../ecosystem',name),'utf8');
const farmer=read('app.js'),collector=read('collector-fast.js');
const tick=()=>new Promise(r=>setTimeout(r,25));
function domFor(role,width){
 const dom=new JSDOM('<body data-view="'+role+'"><main id="app"></main></body>',{url:'https://fixture.invalid/'+role+'/?demo=1',runScripts:'outside-only',pretendToBeVisual:true});
 const w=dom.window;Object.defineProperty(w,'innerWidth',{value:width});w.matchMedia=q=>({matches:q.includes('max-width')&&width<721,addEventListener(){},removeEventListener(){}});w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=function(){};w.structuredClone=global.structuredClone;w.alert=()=>{};w.confirm=()=>true;
 w.fetch=async()=>{throw Error('Demo must not use live API')};
 return dom;
}
for(const width of [390,1440]){
 test('v527 farmer '+width+'px: real shell, independent finance, full rate matrix and back',async()=>{
  const dom=domFor('farmer',width),w=dom.window,$=q=>w.document.querySelector(q);
  try{
   w.eval(read('bill-layout.js'));w.eval(read('entry-keypad.js'));w.eval(farmer);
   await tick();
   assert.ok($('[data-farmer-panel=home]:not([hidden])'));
   assert.ok($('.farmer-shifts').compareDocumentPosition($('.v527-term'))&w.Node.DOCUMENT_POSITION_FOLLOWING);
   assert.match($('.v527-term').textContent,/चालू टर्म/);
   assert.doesNotMatch($('.v527-term').textContent,/179,760|1,79,760/);
   assert.match($('[data-go-tab=anamat]').textContent,/3,900/);
   assert.match($('[data-go-tab=advance]').textContent,/14,000/);
   $('[data-go-tab=anamat]').click();assert.equal($('[data-farmer-panel=anamat]').hidden,false);
   $('#farmerBack').click();assert.equal($('[data-farmer-panel=home]').hidden,false);
   $('[data-go-tab=rates]').click();
   assert.equal($('.v506-rate-table tbody').rows.length,25);
   assert.equal($('.v506-rate-table thead tr').cells.length,22);
   assert.equal($('.v506-rate-table td.current').textContent,'42.00');
   $('#farmerBack').click();assert.equal($('[data-farmer-panel=home]').hidden,false);
   $('[data-go-tab=advance]').click();$('[data-go-tab=advance-form]').click();assert.equal($('[data-farmer-panel=advance-form]').hidden,false);
   $('#farmerBack').click();assert.equal($('[data-farmer-panel=advance]').hidden,false);
   $('#farmerBack').click();assert.equal($('[data-farmer-panel=home]').hidden,false);
   assert.equal(w.document.querySelectorAll('[data-farmer-tab]').length,3);$('.farmer-profile-button').click();assert.equal($('[data-farmer-panel=profile]').hidden,false);
   $('#farmerBack').click();assert.equal($('[data-farmer-panel=home]').hidden,false);
  }finally{dom.window.close();}
 });
 test('v527 collector '+width+'px: real shell hub paths, roll and optional quality fields',async()=>{
  const dom=domFor('collector',width),w=dom.window,$=q=>w.document.querySelector(q);
  try{
   for(const name of ['milk-decimal.js','register-v486.js','entry-keypad.js','offline-pricing.js','collector-fast.js'])w.eval(read(name));
   await tick();
   assert.equal($('#v498CollectorHome').hidden,false);
   assert.match($('#v527Shift-morning').textContent,/22/);
   $('#v498CollectorHome [data-collector-view=milk-hub]').click();
   assert.equal($('#v527MilkHub').hidden,false);
   $('#v527MilkHub [data-collector-view=milk]').click();
   assert.equal($('#milkPanel').hidden,false);
   const roll=$('#farmerSearch');roll.value='103';roll.dispatchEvent(new w.Event('input',{bubbles:true}));
   await tick();roll.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));await tick();
   assert.match($('#v525SelectedName').textContent,/विठ्ठल/);
   assert.ok($('#activeLitres'));assert.equal($('[data-fat]').required,false);assert.equal($('[data-snf]').required,false);
   assert.equal(w.document.querySelectorAll('#recent .v510-collector-head').length,0);
   const litres=$('#activeLitres');litres.value='7.5';litres.dispatchEvent(new w.Event('input',{bubbles:true}));
   litres.focus();const next=()=>{if(width<721)w.DairyAIEntryKeys.press('next');else w.document.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Enter',bubbles:true,cancelable:true}));};
   next();assert.equal(w.document.activeElement,$('[data-fat]'));next();assert.equal(w.document.activeElement,$('[data-snf]'));next();assert.match($('#flash').textContent,/नमुना स्क्रीन/);
   $('#collectorBack').click();$('#collectorBack').click();assert.equal($('#v527MilkHub').hidden,false);
   $('#collectorBack').click();assert.equal($('#v498CollectorHome').hidden,false);
   $('#v498CollectorHome [data-collector-view=sales-hub]').click();$('#v527SalesHub [data-collector-view=sales-history]').click();
   assert.equal($('#collectorSalePanel').hidden,false);assert.equal($('#csRecords').hidden,false);
   $('#csOpenRegister').click();assert.equal($('#collectorSaleForm').hidden,false);assert.equal($('#csRecent').hidden,false);assert.equal($('#csRecords').hidden,true);
   $('#collectorBack').click();assert.equal($('#csRecords').hidden,false);
   $('#collectorBack').click();assert.equal($('#v527SalesHub').hidden,false);
   $('#collectorBack').click();assert.equal($('#v498CollectorHome').hidden,false);
  }finally{dom.window.close();}
 });
}
test('v527 hides only the bill notice that matches a visible finalized snapshot',()=>{
 const vm=require('node:vm'),state={finalizedBills:[{start:'2026-12-01',end:'2026-12-10',period_id:10,snapshot:{payable:500}}],previousFinalizedBill:null};
 const ctx={state,billHistory:[]};vm.runInNewContext(farmer.slice(farmer.indexOf('  function v527VisibleNotice'),farmer.indexOf('  function inboxItems'))+'; result=v527VisibleNotice;',ctx);
 const f=ctx.result;
 assert.equal(f({kind:'BILL_FINALIZED',billing_period_id:10}),false);
 assert.equal(f({kind:'BILL_FINALIZED',message:'2026-12-01 ते 2026-12-10'}),false);
 assert.equal(f({kind:'BILL_FINALIZED',billing_period_id:77}),true);
 assert.equal(f({kind:'MILK_CORRECTED',billing_period_id:10}),true);
 assert.equal(f({kind:'OWNER_MESSAGE',billing_period_id:10}),true);
});
test('v527 cached collector roll uses local verified context, falls back for ambiguity or absent context',async()=>{
 const vm=require('node:vm'),farmer={id:7,code:'7',name:'Farmer',milk_category:'COW1'},state={directory:[farmer],term:'7',rows:[farmer],scope:'1:2:3',center:{id:3},date:'2026-12-28',shift:'morning',view:'milk',active:-1,cacheAvailable:true,token:'token',draftMap:new Map(),v527ProgressScope:'1:2:3',todayKey:'2026-12-28|morning',todayProgress:{date:'2026-12-28',shift:'morning',center_id:3,farmers:[{farmer_id:7,entries:[]}]},requestSeq:0};
 let local=0,remote=0,warnings=[];const ctx={state,navigator:{onLine:true},demo:false,matches:(f,q)=>f.code===q,$:()=>({value:''}),load:async()=>{remote++;},loadLocalSearch:async()=>{local++;return true;},notification:m=>warnings.push(m),pendingFor:()=>null,renderRows(){},canEdit:()=>true,focusGrid(){}};
 vm.runInNewContext(collector.slice(collector.indexOf(' async function pickRoll'),collector.indexOf(' function resetRoll')),ctx);
 await ctx.pickRoll();assert.equal(local,1);assert.equal(remote,0);assert.equal(state.active,0);
 state.todayKey='';await ctx.pickRoll();assert.equal(local,2,'durable acknowledgement may invalidate progress without forcing a roll API');
 state.v527ProgressScope='different';await ctx.pickRoll();assert.equal(remote,1,'unverified account cache must not be reused');
 state.v527ProgressScope=state.scope;state.todayProgress.farmers[0].entries=[{milk_type:'cow'},{milk_type:'buffalo'}];await ctx.pickRoll();assert.equal(remote,2);assert.match(warnings.at(-1),/दूध प्रकार/);
});
