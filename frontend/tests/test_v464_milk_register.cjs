'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const app=fs.readFileSync(path.join(__dirname,'../app.js'),'utf8');
const source=app.slice(app.indexOf('function milkTabs(active)'),app.indexOf('function milkCenterSummaryMarkup'));
function setup(overrides={}){
 const controls=new Map(),calls=[];
 const $=id=>{if(!controls.has(id))controls.set(id,{value:'',hidden:false,disabled:false,isConnected:true,innerHTML:'',textContent:'',querySelectorAll(){return []}});return controls.get(id)};
 const c=vm.createContext({$,state:{page:'milkSales',lang:'en',pendingReviewCount:4,session:{role:'OWNER'}},
  t:(_mr,en)=>en,clean:String,money:v=>'₹'+Number(v).toFixed(2),qs:x=>new URLSearchParams(x).toString(),
  navigator:{onLine:true},document:{activeElement:null},value:id=>$('#'+id).value,
  dairyDay:()=> '2026-12-21',dairyShift:()=> 'morning',ownerOfflineScope:()=> 'd1:u2',
  ownerLocalQuote:()=>null,ownerSnapshot:async()=>undefined,ownerSnapshotFresh:()=>false,ownerTemporaryReadError:()=>true,
  validCalendarDate:s=>/^\d{4}-\d{2}-\d{2}$/.test(s),setTimeout,clearTimeout,confirm:()=>true,
  milkRequestId:()=> 'request-1234567890',toast(){},ownerKeepFocusedVisible(){},...overrides});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext(source,c);
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext("saleUI.scope='d1:u2';saleUI.form=true;",c);
 const body={milkSaleDay:'2026-12-21',milkSaleShift:'morning',milkSaleType:'cow',milkSaleBuyer:'Buyer',milkSaleLitres:'10',milkSaleFat:'3.5',milkSaleSnf:'8.5'};
 for(const [key,val] of Object.entries(body))$('#'+key).value=val;
 return {c,$,calls};
}
test('rapid date changes discard out-of-order snapshots',async()=>{
 const pending=[];
 const {c,$}=setup({api:p=>new Promise(resolve=>pending.push({p,resolve}))});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext("paintMilkSaleHistory=()=>{};paintSaleBuyers=()=>{};",c);
 const first=c.loadMilkSaleHistory();await new Promise(setImmediate);
 $('#milkSaleDay').value='2026-12-20';
 const second=c.loadMilkSaleHistory();await new Promise(setImmediate);
 assert.equal(pending[1].p,'/api/v2/milk-sales?day=2026-12-20');
 pending[1].resolve({rows:[{id:2}]});await second;
 pending[0].resolve({rows:[{id:1}]});await first;
 assert.equal(vm.runInContext('saleUI.rows[0].id',c),2);
 assert.equal(vm.runInContext('saleUI.rowsDay',c),'2026-12-20');
});
test('offline uses scoped snapshot without network and marks history cached',async()=>{
 let hits=0;
 const {c}=setup({navigator:{onLine:false},ownerSnapshot:async(scope,path)=>{assert.equal(scope,'d1:u2');assert.match(path,/milk-sales/);return {value:{rows:[{id:7}]}}},api:async()=>{hits++;throw Error('unexpected')}});
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext("paintMilkSaleHistory=()=>{};paintSaleBuyers=()=>{};",c);
 await c.loadMilkSaleHistory();
 assert.equal(hits,0);assert.equal(vm.runInContext('saleUI.cached',c),true);
 assert.equal(vm.runInContext('saleUI.rows[0].id',c),7);
});
test('today correction uses chart and record version; duplicate submit is suppressed',async()=>{
 let release,updates=0,backs=0;
 const {c}=setup({put:(p,b)=>{updates++;assert.equal(p,'/api/v2/milk-sales/19');assert.equal(b.expected_version,3);assert.equal(b.expected_chart_id,8);return new Promise(r=>{release=r;});},post:async(p)=>{assert.match(p,/preview\?sale_id=19/);return {chart_id:8,rate_per_litre:45,amount:450};}});
 c.back=()=>{backs++;};
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext("saleUI.all=true;saleUI.edit={id:19,version:3,dispatch_date:'2026-12-21'};milkSaleAll=async()=>back();",c);
 const first=c.milkSaleSave();await Promise.resolve();await Promise.resolve();
 await c.milkSaleSave();
 assert.equal(updates,1);release({id:19});await first;
 assert.equal(backs,1);
 assert.equal(vm.runInContext('saleUI.saving',c),false);
});
test('today cancellation sends the expected version and reloads only after acknowledgement',async()=>{
 let release,backs=0;
 const {c}=setup({api:(p,m)=>{assert.equal(p,'/api/v2/milk-sales/5?expected_version=2');assert.equal(m,'DELETE');return new Promise(r=>release=r);}});
 c.back=()=>backs++;
 require('./v515-fixture-helpers.cjs').attachQuality(c);
 vm.runInContext("saleUI.all=true;saleUI.allRows=[{id:5,version:2,dispatch_date:'2026-12-21'}];milkSaleAll=async()=>back();",c);
 const work=c.milkSaleDeleteRow(5);
 assert.equal(backs,0);release({deleted:true});await work;assert.equal(backs,1);
});
