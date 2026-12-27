'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const t=(_mr,en)=>en;

test('same roll is resolved only within the selected centre',()=>{
 const fields={feedQuickRoll:'१',feedQuickCentre:'2'};
 const customers=[{id:1,code:'1',center_id:1},{id:2,code:'1',center_id:2}];
 const c=vm.createContext({state:{customers},value:k=>fields[k]});
 vm.runInContext(extract('function feedQuickFarmer','async function refreshFeedQuick'),c);
 assert.equal(c.feedQuickFarmer().id,2);fields.feedQuickCentre='';assert.equal(c.feedQuickFarmer(),null);
 fields.feedQuickCentre='1';assert.equal(c.feedQuickFarmer().id,1);
});

test('feed quick entry preserves failed input and request identity on retry',async()=>{
 const fields={feedQuickRoll:'1',feedQuickCentre:'2',feedQuickProduct:'4',feedQuickQty:'2',feedQuickDay:'2026-12-22'};
 const nodes=Object.fromEntries(Object.keys(fields).map(k=>[k,{get value(){return fields[k]},set value(v){fields[k]=v},focus(){}}]));
 nodes.feedQuickName={};nodes.feedQuickPrice={};nodes.v509CentreChoice={};nodes.feedQuickForm={isConnected:true,elements:Object.values(nodes)};
 const requests=[];let fail=true,ids=0;
 const c=vm.createContext({state:{customers:[{id:8,code:'1',center_id:2}],products:[{id:4}]},feedQuickUI:{},document:{activeElement:nodes.feedQuickQty},$:sel=>nodes[sel.slice(1)],value:k=>fields[k],t,validCalendarDate:()=>true,dairyDay:()=>fields.feedQuickDay,ownerOfflineScope:()=>'scope',milkRequestId:()=>'req'+(++ids),ownerDurablePost:async(p,b)=>{requests.push(b);if(fail)throw Error('connection lost');return {queued:true};},toast(){},refreshFeedQuick(){},ownerKeepFocusedVisible(){}});
 vm.runInContext(extract('function feedQuickFarmer','async function refreshFeedQuick')+extract('async function saveFeedQuick','function stockQuickMarkup'),c);
 await assert.rejects(c.saveFeedQuick(),/connection lost/);assert.equal(fields.feedQuickQty,'2');assert.equal(fields.feedQuickRoll,'1');
 fail=false;await c.saveFeedQuick();assert.equal(requests[0].idempotency_key,requests[1].idempotency_key);assert.equal(requests[1].customer_id,8);assert.equal(fields.feedQuickRoll,'');assert.equal(fields.feedQuickQty,'');
});

test('term save-next only submits active row; failure does not advance',async()=>{
 const rows=[{key:'a'},{key:'b',locked:true},{key:'c'}],calls=[],focused=[];let success=false,eligible=true;
 const termUI={mode:'farmer',saving:false,activeKey:'a',visible:new Map(rows.map(r=>[r.key,r])),drafts:new Map([['a',{}],['c',{}]]),writes:new Map()};
 const c=vm.createContext({termUI,termRowList:()=>rows,termEligibleDrafts:()=>eligible?[{key:'a'},{key:'c'}]:[{key:'c'}],termDraftMatches:()=>false,termSaveComplete:async k=>{calls.push(k);return success;},termFocusCell:el=>focused.push(el),termFocusKey:key=>focused.push(JSON.stringify(key)),$:()=>({querySelector:s=>s.includes('input')?s:{querySelectorAll:()=>[]},click(){}}),t,toast(){}});
 vm.runInContext(extract('async function termSaveNextEntry','async function termLoadSelection'),c);
 await c.termSaveNextEntry();assert.deepEqual(calls,['a']);assert.match(focused.at(-1),/"a"/);
 eligible=false;await c.termSaveNextEntry();assert.equal(calls.length,1);
 eligible=true;success=true;await c.termSaveNextEntry();assert.deepEqual(calls,['a','a']);assert.match(focused.at(-1),/"c"/);assert.equal(termUI.drafts.size,2);
});

test('stock entry validates rates and reuses the same request on response loss',async()=>{
 const fields={stockQuickProduct:'4',stockQuickQty:'5',stockQuickBuy:'80',stockQuickSell:'100',stockQuickDay:'2026-12-22',stockQuickDealer:'2',stockQuickPaid:'20',stockQuickMethod:'CASH'};
 const nodes=Object.fromEntries(Object.keys(fields).map(k=>[k,{get value(){return fields[k]},set value(v){fields[k]=v},focus(){}}]));nodes.stockQuickPrice={};nodes.v513ProductStock={};nodes.stockQuickForm={isConnected:true,elements:Object.values(nodes),reportValidity:()=>true};
 const requests=[];let fail=true,ids=0;
 const c=vm.createContext({state:{products:[{id:4}]},feedQuickUI:{},document:{activeElement:nodes.stockQuickQty},$:sel=>nodes[sel.slice(1)],value:k=>fields[k],t,validCalendarDate:()=>true,dairyDay:()=>fields.stockQuickDay,ownerOfflineScope:()=>'scope',milkRequestId:()=>'req'+(++ids),post:async(p,b)=>{requests.push(b);if(fail)throw Error('connection lost');return {id:10};},toast(){},refreshStockQuick(){},refreshProducts:async()=>{},feedQuantity:String,feedUnit:String,v513LineTotal:(q,r)=>(Number(q)*Number(r)).toFixed(2),v486TodayCount(){},api(){},ownerKeepFocusedVisible(){}});
 const storage=new Map();c.localStorage={getItem:k=>storage.get(k)||null,setItem:(k,v)=>storage.set(k,v),removeItem:k=>storage.delete(k)};
 vm.runInContext(extract('function v514ReceiptKey','function feedQuickScope')+extract('function v514StockLine','function bindStockQuick')+extract('async function saveStockQuick','function v500FeedHistory'),c);
 fields.stockQuickSell='';await assert.rejects(c.saveStockQuick(),/Check product, quantity and rates/);assert.equal(requests.length,0);
 fields.stockQuickSell='100';await assert.rejects(c.saveStockQuick(),/connection lost/);assert.equal(c.feedQuickUI.receiptDraft[0].quantity,'5');assert.equal(c.v514ReceiptRecovery('scope').id,requests[0].idempotency_key);assert.equal(fields.stockQuickQty,'');
 fail=false;await c.saveStockQuick();assert.equal(requests[0].idempotency_key,requests[1].idempotency_key);assert.equal(fields.stockQuickQty,'');assert.equal(requests[1].dealer_id,2);assert.equal(requests[1].paid_amount,'20');assert.equal(requests[1].lines[0].quantity,'5');assert.equal(fields.stockQuickPaid,'0');assert.equal(fields.stockQuickBuy,'80');assert.equal(fields.stockQuickSell,'100');assert.equal(c.v514ReceiptRecovery('scope'),null);
});
