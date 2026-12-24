const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const app=read('app.js'),extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
test('correction drill retains the selected term and Excel table state, hardware back restores it',()=>{
 const state={page:'billing',start:'2026-12-21',end:'2026-12-31'},calls=[],table={search:'001',all:true,sort:2,dir:-1,scroll:80};
 let pop,entry={};
 const ctx=vm.createContext({state,ownerOfflineScope:()=> 'd1:u2',history:{get state(){return entry},pushState:x=>entry=x,replaceState:x=>entry=x,back(){entry={};pop()}},window:{addEventListener:(_e,f)=>pop=f},$:(x)=>x==='#settlementRows'?{_v496Snapshot:()=>table}:null,go:(p,o)=>{state.page=p;calls.push([p,o.billingSubview])},termUI:{},saleUI:{},feedQuickUI:{},ledgerConfirmDiscard:()=>true,milkSaleConfirmDiscard:()=>true,t:(_m,e)=>e});
 vm.runInContext(extract('let v496Drill=null','function v496ReturnLink'),ctx);
 ctx.v496StartDrill('check');state.page='check';
 assert.equal(ctx.v496ReturnBilling(),true);assert.deepEqual(calls,[['billing','excel']]);
 assert.equal(ctx.v496BillingReviewState(),table);
 assert.equal(ctx.v496BillingReviewState(),null);
});
test('Marathi digits and ordinary roll numbers match the same PDF search',()=>{
 const ctx=vm.createContext({});
 vm.runInContext(extract('const v496SearchText=','async function v496FullBill')+';globalThis.norm=v496SearchText;',ctx);
 assert.equal(ctx.norm(' ००१ · FARMER '),'001 · farmer');
});
test('finalized archive rejects drafts and incomplete terms without opening the database',async()=>{
 const window={},ctx=vm.createContext({window,TextEncoder,indexedDB:{open(){throw Error('must not open')}}});
 vm.runInContext(read('finalized-bills.js'),ctx);
 const archive=window.DairyAIFinalizedBills;
 assert.equal(await archive.put('scope',{status:'DRAFT',bills:[]}),false);
 assert.equal(await archive.put('scope',{status:'FINALIZED',bill_count:2,bills:[{customer_id:1}]}),false);
 assert.equal(await archive.put('',{status:'FINALIZED',bill_count:0,bills:[]}),false);
});
