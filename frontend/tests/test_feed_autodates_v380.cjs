'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const app=fs.readFileSync(path.join(root,'frontend/app.js'),'utf8');
const schema=fs.readFileSync(path.join(root,'backend/app/schemas.py'),'utf8');
const api=fs.readFileSync(path.join(root,'backend/app/services/feed_inventory.py'),'utf8');
const scope=(from,to)=>app.slice(app.indexOf(from),app.indexOf(to,app.indexOf(from)));

test('new feed type asks only for name and unit and stock arrival collects prices',()=>{
 const code=scope('function newProductDialog(', 'async function saveBulkStock(');
 assert.match(code,/input\('fpName'/);
 assert.match(code,/select\('fpUnit'/);
 for(const removed of ['fpCategory','fpLow','fpPurchase','fpSell','fpCode'])assert.doesNotMatch(code,new RegExp(removed));
 assert.match(code,/feedQuickUI\.stockProduct=String\(created\.id\)/);
 assert.match(code,/stock-buy/);
 assert.match(code,/stock-sell/);
 assert.match(code,/prefillStockRates/);
 assert.match(schema,/product_code: str \| None = Field\(default=None/);
 assert.match(api,/secrets\.token_hex\(6\)/);
});

test('date filters have no separate Show / Apply button',()=>{
 const snippets=[
  scope('function termControls(', 'function actionTile('),
  scope('async function termLedgerPage(', 'async function ledgerApply('),
  scope('function feedLedgerFilters(', 'function bindFeedLedger('),
  scope('async function rebatesPage(', 'function rebatePayload(')
 ];
 for(const s of snippets)assert.doesNotMatch(s,/btn\([^\n]*(?:'दाखवा'|'Apply'|'View')/);
 for(const id of ['periodRangeError','ledgerRangeError','feedRangeError','rebateRangeError'])assert.match(app,new RegExp(id));
});

function makeHarness(){
 const elements={};
 const add=id=>{const el={value:'',hidden:true,textContent:'',attrs:{},setAttribute(k,v){this.attrs[k]=v}};elements[id]=el;return el;};
 for(const id of ['periodStart','periodEnd','periodRangeError','ledgerFrom','ledgerTo','ledgerRangeError','feedFrom','feedTo','feedRangeError','rebatePayoutStart','rebatePayoutEnd','rebateRangeError','rebateYear'])add(id);
 let callbacks=[],calls=[];
 const t=(mr,en)=>mr;
 const ctx={
  t,value:id=>elements[id].value,$:selector=>elements[selector.slice(1)],state:{page:'billing',start:'2026-11-21',end:'2026-11-30'},
  termDates:(start,end)=>{const result=[];let d=new Date(start+'T12:00:00Z'),last=new Date(end+'T12:00:00Z');for(;d<=last&&result.length<35;d.setUTCDate(d.getUTCDate()+1))result.push(d.toISOString().slice(0,10));return result;},
  staffUI:{year:2026,rebatePayout:{start:'2026-11-21',end:'2026-11-30'}},
  go:page=>{calls.push('go '+page)},ledgerApply:()=>{calls.push('ledger')},feedLedgerApply:()=>{calls.push('feed')},rebatesPage:()=>{calls.push('rebates')},
  run:fn=>fn(),clearTimeout:()=>{callbacks=[]},setTimeout:fn=>{callbacks.push(fn);return 1}
 };
 vm.createContext(ctx);
 const snippet=scope('const AUTO_DATE_FILTERS=', "document.addEventListener('change',event=>{if(event.target?.id");
 vm.runInContext(snippet,ctx);
 return {ctx,elements,calls,flush(){while(callbacks.length)callbacks.shift()()}};
}

test('invalid date range shows red error and does not call an API',()=>{
 const h=makeHarness();h.elements.periodStart.value='2026-12-05';h.elements.periodEnd.value='2026-12-01';
 h.ctx.scheduleAutoDateFilter('periodStart');h.flush();
 assert.equal(h.calls.length,0);
 assert.equal(h.elements.periodRangeError.hidden,false);
 assert.equal(h.elements.periodStart.attrs['aria-invalid'],'true');
 assert.equal(h.ctx.state.start,'2026-11-21');
});

test('valid term date changes load automatically without Show click',()=>{
 const h=makeHarness();h.elements.periodStart.value='2026-11-11';h.elements.periodEnd.value='2026-11-20';
 h.ctx.scheduleAutoDateFilter('periodEnd');h.flush();
 assert.deepEqual(h.calls,['go billing']);
 assert.equal(h.ctx.state.start,'2026-11-11');
 assert.equal(h.elements.periodRangeError.hidden,true);
});

test('full-term range over 35 days is rejected before loading',()=>{
 const h=makeHarness();h.elements.ledgerFrom.value='2026-01-01';h.elements.ledgerTo.value='2026-03-01';
 h.ctx.scheduleAutoDateFilter('ledgerTo');h.flush();
 assert.equal(h.calls.length,0);assert.equal(h.elements.ledgerRangeError.hidden,false);
});

test('feed sales date change loads automatically',()=>{
 const h=makeHarness();h.elements.feedFrom.value='2026-11-21';h.elements.feedTo.value='2026-11-30';
 h.ctx.scheduleAutoDateFilter('feedFrom');h.flush();assert.deepEqual(h.calls,['feed']);
});
