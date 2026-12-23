'use strict';
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const {test}=require('node:test');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');
const app=read('frontend/app.js');

test('duplicate rolls remain distinct by immutable farmer ID and centre in the term grid',()=>{
 const start=app.indexOf('function termDates('),end=app.indexOf('function termGridBody()',start);
 assert.ok(start>0&&end>start);
 const ctx={state:{ledgerStart:'2026-11-21',ledgerEnd:'2026-11-22',centers:[
  {id:1,name:'Centre A'},{id:2,name:'Centre B'}],ledgerRows:[{id:50,farmer_id:10,code:'1',name:'A',center_id:1,
  shift:'morning',milk_type:'cow',date:'2026-11-21',litres:'6.000',editable:true,state:'CHECK'}],
  ledgerExtraFarmers:[{farmer_id:20,code:'1',name:'B',center_id:2,shift:'morning',milk_type:'cow'}]},
 t:(mr,en)=>en,clean:v=>String(v??''),num:Number,milkDecimal:v=>Number(v).toFixed(1),Date};
 vm.createContext(ctx);
 vm.runInContext(app.slice(start,end)+'\nglobalThis.grid=termGridRows();',ctx);
 assert.match(ctx.grid,/data-term-open="50"/);
 assert.match(ctx.grid,/Centre A/);
 assert.match(ctx.grid,/Centre B/);
 assert.match(ctx.grid,/data-term-new="10\|morning\|cow"/);
 assert.match(ctx.grid,/data-term-new="20\|morning\|cow"/);
 assert.equal((ctx.grid.match(/data-term-group=/g)||[]).length,2);
});

test('cash payout is assumed settled by the finalized bill, without an owner confirmation',()=>{
 const models=read('backend/app/models.py'),bank=read('backend/app/routes/banking.py');
 const settle=read('backend/app/services/settlements.py'),billing=read('backend/app/routes/experience.py');
 assert.match(models,/class CashBillPayment\(Base\)/);
 assert.match(models,/bill_id = Column\(Integer, ForeignKey\('customer_bills.id'\), nullable=False, unique=True\)/);
 assert.match(bank,/if _method\(bill,customer\)=='CASH'/);
 assert.match(billing,/cash_settled_total\+=cash_payout/);
 assert.match(billing,/db.add\(CashBillPayment\(/);
 assert.match(billing,/cash_assumed_settled_total/);
 assert.match(settle,/'payout_method': customer.payout_method/);
 assert.doesNotMatch(app,/cashBillPaid|Mark cash paid|रोख दिले/);
 assert.doesNotMatch(bank,/\/cash\/\{customer_id\}\/paid/);
 assert.match(app,/Cash settlement summary/);
});

test('bulk milk approval prices stored readings with rate charts and skips incomplete entries',()=>{
 const owner=read('backend/app/routes/owner_workflow.py');
 assert.match(owner,/RateChartService\(db, ctx.dairy.id, ctx.user.id\)/);
 assert.match(owner,/@router.post\('\/confirm-send-eligible'\)/);
 assert.match(owner,/V3MilkCollection.collector_fat.isnot\(None\)/);
 assert.match(owner,/V3MilkCollection.collector_snf.isnot\(None\)/);
 assert.match(owner,/_prepare_impl\(row.id,StoredPrepareIn/);
 assert.match(owner,/ctx,db,send=True,commit=False/);
 assert.match(app,/data-review-amount/);
 assert.match(app,/workflowSendEligible:sendEligibleReview/);
});

test('bulk cattle feed sales use farmer ID, stable request keys and one database commit',()=>{
 const routes=read('backend/app/routes/feed_inventory.py');
 assert.match(routes,/@router.post\('\/sales\/bulk', status_code=201\)/);
 assert.match(routes,/max_length=250/);
 assert.match(routes,/_commit\(db\)/);
 assert.match(app,/data-request-id="\$\{crypto.randomUUID\(\)\}"/);
 assert.match(app,/idempotency_key:r.dataset.requestId/);
 assert.match(app,/customer_id:Number\(r.dataset.customer\)/);
 assert.match(app,/Save & next farmer/);
});
