'use strict';
const {release,asset}=require('./release_contract.js');
const fs=require('node:fs');
const path=require('node:path');
const assert=require('node:assert/strict');
const root=path.resolve(__dirname,'../..');
const app=fs.readFileSync(path.join(root,'frontend/ecosystem/app.js'),'utf8');
const css=fs.readFileSync(path.join(root,'frontend/ecosystem/farmer-experience.css'),'utf8');
const html=fs.readFileSync(path.join(root,'frontend/ecosystem/farmer.html'),'utf8');

assert.match(app,/function latestFinalizedFarmerBill\(\)/);
assert.match(app,/candidates\.sort\(\(a,b\)=>String\(b\.end\|\|'\'\)\.localeCompare\(String\(a\.end\|\|'\'\)\)\)/,
  'latest finalized bill is selected by descending billing end date');
assert.match(app,/state\.previousFinalizedBill\?\.snapshot/,
  'when current term is not finalized, the last completed bill is shown');
assert.match(app,/loadBillHistory/);
assert.match(app,/selectedBillKey/);
assert.match(app,/billHistory/);
assert.match(app,/माझी बिले/);
assert.match(app,/अजून अंतिम बिल तयार झालेले नाही/);
assert.doesNotMatch(app,/\$\{values\(rows\)\}\$\{selectedBills\}/,
  'the finalized bill is not duplicated as a separate section in milk records');
assert.match(app,/\['अनामत',snapshot\.anamat_amount\]/,
  'anamat remains a single item under deductions, not a separate bill');
assert.match(app,/receipt-table-wrap/);
assert.match(app,/data-step/);
assert.match(app,/\['फॅट'\]|फॅट/);
assert.match(css,/receipt-table-wrap/);
assert.match(html,asset('app.js'));
console.log('PASS: latest finalized bill and historical navigation, anamat stays under deductions, natural vertical scrolling');


// Exercise the real history selector: newest first, duplicate suppression, bounded
// navigation, prior finalized bill on an open term, correct PDF term.
{
  const markup=app.slice(app.indexOf('  function latestFinalizedFarmerBill(){'),
    app.indexOf('  async function farmerBillsPrint(){'));
  const old={start:'2026-11-21',end:'2026-11-30',snapshot:{final_payable:100}};
  const newest={start:'2026-12-01',end:'2026-12-10',snapshot:{final_payable:250}};
  const buttons=[{dataset:{step:'1'}},{dataset:{step:'-1'}}];
  const detail={addEventListener(_e,handler){this.click=handler}};
  const list={querySelectorAll:()=>buttons,querySelector:q=>q==='[data-open-bill]'?detail:null,scrollIntoView(){}};
  const nodes={farmerBillHistory:list,farmerBillResult:{},farmerBillsPdf:{},billStart:{},billEnd:{},billTermLabel:{}};
  const state={finalizedBills:[old,newest],finance:{status:'OPEN'},previousFinalizedBill:old};
  const make=new Function('state','document','esc','currency','farmerBillMarkup','periodLabel',
    markup+';return {latestFinalizedFarmerBill,showLatestFarmerBill,setHistory:history=>billHistory=history};');
  const ui=make(state,{getElementById:id=>nodes[id]},String,v=>'₹'+v,(bill,start,end)=>start+'|'+end,(a,b)=>a+' — '+b);
  assert.equal(ui.latestFinalizedFarmerBill().end,newest.end);
  state.finalizedBills=[];
  assert.equal(ui.latestFinalizedFarmerBill().end,old.end);
  ui.setHistory([old,newest,newest]);
  ui.showLatestFarmerBill(false);
  assert.match(list.innerHTML,/2026-12-01 — 2026-12-10/);
  assert.equal(nodes.farmerBillResult.hidden,false);
  assert.equal(nodes.farmerBillResult.innerHTML,newest.start+'|'+newest.end);
  assert.doesNotMatch(list.innerHTML,/billMonth|data-open-bill/);
  assert.match(list.innerHTML,/data-step="-1"[^>]*disabled/);
  assert.equal(nodes.billEnd.value,newest.end);
  buttons[0].onclick();
  assert.equal(nodes.billEnd.value,old.end);
  assert.match(list.innerHTML,/data-step="1"[^>]*disabled/);
  assert.equal(nodes.farmerBillResult.hidden,false);
  assert.equal(nodes.farmerBillsPdf.hidden,false);
  assert.equal(nodes.farmerBillResult.innerHTML,old.start+'|'+old.end);
}
