const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const app=read('app.js'),extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
test('payment entry cards have preview in drafts and primary downloads only when finalized',()=>{
 const state={session:{role:'OWNER'}};
 const ctx=vm.createContext({state,t:(a,b)=>b,btn:(label,action)=>'<button data-action="'+action+'">'+label+'</button>'});
 vm.runInContext(extract('function v495ViewTitle','function v495CompactBills'),ctx);
 let draft=ctx.v495PaymentCards(false,false);
 assert.match(draft,/Payment Excel/);assert.match(draft,/Bill PDF/);assert.doesNotMatch(draft,/v495BankDownload|v495PdfDownload/);
 const final=ctx.v495PaymentCards(true,false);assert.match(final,/v495BankDownload/);assert.match(final,/v495PdfDownload/);
 assert.match(ctx.v495PaymentCards(true,true),/salaryExcel/);assert.match(ctx.v495PaymentCards(true,true),/v495SalaryPdf/);
 state.session.role='MANAGER';assert.doesNotMatch(ctx.v495PaymentCards(true,false),/v495BankDownload|Payment Excel/);
});
test('payment back returns to selected main workspace not another cached tab',()=>{
 const state={page:'billing',billingSubview:'pdf'},calls=[];
 const ctx=vm.createContext({state,go:p=>calls.push(p),v495PayrollDiscard:()=>true});
 vm.runInContext(extract('function ownerPageBack','async function rulesPage'),ctx);
 ctx.ownerPageBack();state.page='payroll';state.payrollSubview='bank';ctx.ownerPageBack();
 assert.deepEqual(calls,['billing','payroll']);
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
