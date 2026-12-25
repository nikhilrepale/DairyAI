const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const app=read('app.js'),extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
test('payment entry cards are direct bank Excel and actual PDF preview for draft and final',()=>{
 const state={session:{role:'OWNER'}};
 const ctx=vm.createContext({state,dairyNavIcon:()=>'',t:(a,b)=>b,btn:(label,action)=>'<button data-action="'+action+'">'+label+'</button>'});
 vm.runInContext(extract('function v495ViewTitle','function v495CompactBills'),ctx);
 const draft=ctx.v495PaymentCards(false,false);
 assert.match(draft,/Payment Excel/);assert.match(draft,/Bill PDF/);
 assert.match(draft,/data-kind="bank"/);assert.match(draft,/data-kind="pdf"/);
 assert.doesNotMatch(draft,/data-kind="excel"|v495BankDownload|v495PdfDownload/);
 assert.match(draft,/Download after finalization/);
 assert.match(ctx.v495PaymentCards(true,false),/View and download bank payments/);
 assert.match(ctx.v495PaymentCards(true,true),/Payment Excel/);
 assert.match(ctx.v495PaymentCards(true,true),/Payslip PDF/);
 state.session.role='MANAGER';assert.doesNotMatch(ctx.v495PaymentCards(true,false),/data-kind="bank"/);
});
test('payment back returns to selected main workspace not another cached tab',()=>{
 const state={page:'billing',billingSubview:'pdf'},calls=[];
 const ctx=vm.createContext({state,go:(p,o)=>calls.push([p,o?.payrollSubview||null]),v495PayrollDiscard:()=>true});
 vm.runInContext(extract('function ownerPageBack','async function rulesPage'),ctx);
 ctx.ownerPageBack();state.page='payroll';state.payrollSubview='bank';ctx.ownerPageBack();
 assert.deepEqual(calls,[['billing',null],['payroll',null]]);
});
test('report jobs preserve selected farmer and employee IDs, rather than downloading all',()=>{
 const src=read('ecosystem/report-download.js'),start=src.indexOf('  function describe'),end=src.indexOf('  async function getReport');
 const ctx=vm.createContext({URL,location:{origin:'https://example.test'}});
 vm.runInContext(src.slice(start,end),ctx);
 const p=ctx.describe('/api/v2/billing/2/bills.pdf?customer_ids=1,5');
 assert.equal(p.kind,'OWNER_BILLS');assert.equal(JSON.stringify(p.customer_ids),'[1,5]');
 const s=ctx.describe('/api/v2/payroll/runs/6/slips.pdf?line_ids=8,9');
 assert.equal(s.kind,'PAYROLL_PDF');assert.equal(JSON.stringify(s.line_ids),'[8,9]');
});
test('settings and billing have only intended actions',()=>{
 const settings=extract('async function settingsPage','async function refreshFcmStatus');
 assert.doesNotMatch(settings,/recoveryPriority\">|id="fcmHealth"|refreshFcmStatus/);
 const controls=extract('function renderV479BillingControls','async function bulkBankAccounts');
 assert.doesNotMatch(controls,/applyOpenBakshis|bulkBankAccounts/);
 assert.doesNotMatch(extract('function workspaceTabs','function decorateWorkspace'),/\['rebates'/);
});
