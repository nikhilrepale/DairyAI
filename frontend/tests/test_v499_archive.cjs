'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {IDBFactory,IDBKeyRange}=require('fake-indexeddb');
const script=fs.readFileSync(path.join(__dirname,'../finalized-bills.js'),'utf8');
const start='2026-12-11',end='2026-12-20',scope='dairy1:owner2';
const detail={customer_id:7,code:'07',name:'Demo',start,end,bill_breakdown:{payable:'80'},milk_lines:[{rate:'40'}]};
const preview={status:'FINALIZED',start,end,period_id:1,bill_count:1,bills:[detail],totals:{payable:'80'}};
const load=(indexedDB,free=100*1048576)=>{
 const window={};vm.runInNewContext(script,{window,indexedDB,IDBKeyRange,TextEncoder,Date,navigator:{storage:{estimate:async()=>({quota:free,usage:0})}}});return window.DairyAIFinalizedBills;
};
test('compact index and on-demand frozen detail persist, stay scoped and never rewrite cached terms',async()=>{
 const db=new IDBFactory(),a=load(db);
 assert.equal(await a.putIndex(scope,{...preview,status:'DRAFT'}),false);
 assert.equal(await a.putIndex(scope,{...preview,bill_count:2}),false);
 assert.equal(await a.putBill(scope,start,end,detail),false);
 assert.equal(await a.putIndex(scope,preview),true);
 const term=await a.term(scope,start,end);assert.equal(term.bills.length,1);assert.equal(term.bills[0].milk_lines,undefined);
 assert.equal(await a.bill(scope,start,end,7),null);
 assert.equal(await a.putBill(scope,start,end,{...detail,customer_id:8}),false);
 assert.equal(await a.putBill(scope,start,end,detail),true);
 const b=load(db);assert.equal((await b.bill(scope,start,end,7)).bill_breakdown.payable,'80');
 assert.equal(await b.term('other',start,end),null);assert.equal(await b.bill('other',start,end,7),null);
 assert.equal(await b.putIndex(scope,preview),true);assert.equal((await b.bill(scope,start,end,7)).milk_lines[0].rate,'40');
 assert.ok(await b.usage()>0);
});
test('archive can reopen existing v496 whole-term cache and refuses new writes above its budget',async()=>{
 const db=new IDBFactory(),a=load(db);assert.equal(await a.put(scope,preview),true);
 const b=load(db,16);assert.equal((await b.bill(scope,start,end,7)).bill_breakdown.payable,'80');
 assert.equal(await b.putIndex('new',preview),false);assert.equal(await b.term('new',start,end),null);
 assert.equal((await b.term(scope,start,end)).status,'FINALIZED');
});
