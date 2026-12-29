'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const register=fs.readFileSync(require.resolve('../ecosystem/register-v486.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const DAY='2026-12-28';
for(const width of [390,1440])test('advance '+width+'px: card navigation, fixed date, issue and repay keep original request and loop',async()=>{
 const dom=new JSDOM('<div id="view"></div>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true});const w=dom.window,d=w.document;
 let keys,submitted=[],quotes=0;const $=s=>d.querySelector(s),$$=s=>[...d.querySelectorAll(s)];
 const tick=()=>new Promise(r=>setTimeout(r,5));
 try{
  Object.defineProperty(w,'innerWidth',{value:width});
  w.eval(register);
  Object.assign(w,{$,$$,t:(m,e)=>e,clean:String,money:n=>'₹'+Number(n).toFixed(2),value:id=>$('#'+id)?.value||'',dairyDay:()=>DAY,ownerOfflineScope:()=> 'T1',state:{page:'advances',customers:[{id:1,code:'7',center_id:2,name:'Farmer 7',active:true}],centers:[{id:2,name:'Centre'}]},
   termFor:()=>({start:'2026-12-21',end:'2026-12-31'}),compactTermLabel:()=> '21–31 December',loadFinancialFarmers:async()=>{},centerLabel:()=> 'Centre',qs:o=>new URLSearchParams(o).toString(),
   input:(id,label,value,type,attrs='')=>'<label>'+label+'<input id="'+id+'" type="'+type+'" value="'+value+'" '+attrs+'></label>',select:()=>'',loading:()=>'',empty:()=>'<p>No records</p>',dairyNavIcon:n=>'<svg data-icon="'+n+'"></svg>',v524FilterIcon:n=>'<svg data-icon="'+n+'"></svg>',
   v520CardKeys(){},v486TodayCount(){},v500CorrectAdvance(){},toast(){},confirm:()=>true,run:fn=>fn(),go:()=>w.advancesPage(),milkRequestId:()=> 'fixed-id',api:async path=>path.includes('/quote?')?(quotes++,{outstanding:500,interest:{rate:5,basis:'ANNUAL'}}):{outstanding:500,rows:[]},post:async(path,body)=>{submitted.push({path,body});},DairyAIEntryKeys:{bind(_form,opts){keys=opts;}}});
  w.eval(take('let v532Editor=null;','async function customersPage()')+take('const v532AdvanceState=','function v500CorrectAdvance(')+';window._advance=v500Advance;');
  await w.advancesPage();
  assert.deepEqual($$('[data-advance-tab]').map(b=>b.dataset.advanceTab),['issue','repay','history']);
  $('[data-advance-tab="issue"]').click();await tick();
  assert.equal($('#v500AdvanceDay').value,DAY);
  assert.deepEqual([...keys.fields()].map(x=>x.id),['v500AdvanceRoll','v500AdvanceAmount','v500Installment']);
  $('#v500AdvanceRoll').value='7';$('#v500AdvanceRoll').dispatchEvent(new w.Event('input',{bubbles:true}));
  $('#v500AdvanceAmount').value='100';$('#v500AdvanceAmount').dispatchEvent(new w.Event('input',{bubbles:true}));
  $('#v500Installment').value='20';$('#v500Installment').dispatchEvent(new w.Event('input',{bubbles:true}));
  await keys.save();await tick();
  assert.equal(submitted.length,1);assert.match(submitted[0].path,/\/issue$/);assert.equal(submitted[0].body.advance_date,DAY);assert.equal(submitted[0].body.customer_id,1);assert.equal(submitted[0].body.installment,'20');assert.equal($('#v500AdvanceRoll').value,'');
  // Same view can be reached through its hub on both devices.
  w._advance.tab='hub';await w.advancesPage();$('[data-advance-tab="repay"]').click();await tick();
  assert.deepEqual([...keys.fields()].map(x=>x.id),['v500AdvanceRoll','v500AdvanceAmount']);
  $('#v500AdvanceRoll').value='7';$('#v500AdvanceRoll').dispatchEvent(new w.Event('input',{bubbles:true}));
  $('#v500AdvanceAmount').value='50';$('#v500AdvanceAmount').dispatchEvent(new w.Event('input',{bubbles:true}));
  keys.save();await tick();assert.match(submitted[1].path,/\/repay$/);assert.equal(submitted[1].body.paid_on,DAY);
  w._advance.tab='hub';await w.advancesPage();$('[data-advance-tab="history"]').click();await tick();
  assert.deepEqual($$('[data-v532-mode]').map(b=>b.dataset.v532Mode),['farmer','term']);assert.ok($('.v532-sheet'));assert.equal($('#v532Register'),null);assert.equal($$('[data-new-advance]').length,0);
 }finally{dom.window.close();}
});
