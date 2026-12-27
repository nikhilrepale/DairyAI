'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {JSDOM}=require('jsdom');
const asset=n=>fs.readFileSync(path.join(__dirname,'../ecosystem',n),'utf8');
for(const mobile of [true,false]){
 test('v514 '+(mobile?'touch':'laptop')+' register: supplier/date picker, one keyboard, final direction submits',()=>{
  const dom=new JSDOM('<form id="f"><label>Dealer<select id="dealer"><option value="1">One</option><option value="2">Two</option></select></label><label>Date<input type="date" id="day" value="2026-12-26" max="2026-12-26"></label><label>Amount<input id="amount" type="number" inputmode="decimal"></label><button type="submit">Save</button></form>',{runScripts:'outside-only',pretendToBeVisual:true,url:'https://fixture.invalid'});
  const w=dom.window,d=w.document,$=id=>d.getElementById(id),form=$('f'),output=[];
  try{
   w.matchMedia=()=>({matches:mobile});w.scrollBy=()=>{};w.eval(asset('milk-decimal.js'));w.eval(asset('entry-keypad.js'));
   w.DairyAIEntryKeys.bind(form,{fields:()=>[$('dealer'),$('day'),$('amount')],save:()=>output.push([$ ('dealer').value,$('day').value,$('amount').value])});
   const press=k=>mobile?w.DairyAIEntryKeys.press(k):d.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:({down:'ArrowDown',up:'ArrowUp',right:'ArrowRight',next:'Enter'})[k],bubbles:true,cancelable:true}));
   $('dealer')._v513Focus();assert.equal(d.activeElement._v513Select,$('dealer'));assert.equal($('dealer').tabIndex,-1);press('down');assert.equal($('dealer').value,'2');
   press('next');assert.equal(d.activeElement._v513Select,$('day'));press('up');assert.equal($('day').value,'2026-12-25');press('right');assert.equal(d.activeElement,$('amount'));
   if(mobile){assert.equal($('amount').inputMode,'none');['1','0','0'].forEach(press);assert.equal(d.querySelectorAll('.v513-entry-keypad:not([hidden])').length,1);}
   else{$('amount').value='100';assert.equal(d.querySelectorAll('.v513-entry-keypad:not([hidden])').length,0);}
   press('down');assert.deepEqual(output,[['2','2026-12-25','100']]);press('right');assert.equal(output.length,2);
  }finally{dom.window.close();}
 });
}
test('combined owner review approves ready sales then sends complete milk; warnings remain',async()=>{
 const vm=require('node:vm'),app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
 const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
 const good={id:50,version:4,litres:10,fat:3.5,snf:8.5,amount:450,dispatch_date:'2026-12-26'},
       flagged={...good,id:51,litres:20,volume_baseline:3},incomplete={...good,id:52,snf:null};
 const milk=[{id:1,version:2,litres:10,fat:3.5,snf:8.5},{id:2,version:3,litres:20,fat:3.5,snf:8.5,volume_baseline:3}];
 const calls=[],state={page:'check',workflowSeq:1,session:{role:'OWNER'},v514Combined:true,workflowRows:milk,pendingReviewCount:2};
 const c=vm.createContext({state,navigator:{onLine:true},ownerOfflineScope:()=>'tenant', $:()=>null,$$:()=>[],
  v514ReadPendingSales:async()=>[good,flagged,incomplete],v510SaleVolume:()=>false,workflowVague:(r,q)=>r.volume_baseline!=null&&Math.abs(q-r.volume_baseline)>=10,
  DairyAIRegister486:{quality:()=>false},t:(_m,en)=>en,pendingPath:()=>'/pending',api:async()=>({rows:milk,next_cursor:null}),
  post:async(p,b)=>{calls.push([p,b]);return {confirmed_ids:[1],skipped_ids:[]};},toast(){},updatePendingBadge(){},schedulePendingRefresh(){}});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(extract('function v496SaleWarning','let v510SalePrior')+'let v514SalePendingRows=[];'+extract('function v514SaleEligible','async function v514PaintCombinedSales')+extract('async function sendEligibleReview()','// Shared spreadsheet navigation'),c);
 await c.sendEligibleReview();
 assert.equal(calls.length,2);assert.equal(calls[0][0],'/api/v2/milk-sales/50/review');assert.equal(calls[0][1].expected_version,4);
 assert.deepEqual(Object.keys(calls[1][1].entries),['1']);assert.equal(state.pendingReviewCount,1);assert.equal(state.workflowRows[0].id,2);
});
