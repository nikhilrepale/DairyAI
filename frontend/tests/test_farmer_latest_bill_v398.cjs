'use strict';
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
assert.doesNotMatch(app,/billPrev|billNext|showBillTerm|पुढील बिल/,
  'no upcoming or period-navigation controls are rendered');
assert.match(app,/माझे शेवटचे अंतिम बिल/);
assert.match(app,/अजून अंतिम बिल तयार झालेले नाही/);
assert.doesNotMatch(app,/\$\{values\(rows\)\}\$\{selectedBills\}/,
  'the finalized bill is not duplicated as a separate section in milk records');
assert.match(app,/\['अनामत',snapshot\.anamat_amount\]/,
  'anamat remains a single item under deductions, not a separate bill');
assert.match(app,/farmer-day-metrics/);
assert.match(app,/\['फॅट'\]|फॅट/);
assert.match(css,/\.farmer-day-list\{max-height:none;overflow:visible/,
  'daily bill rows use the page vertical scroll instead of a nested scroll box');
assert.match(html,/app\.js\?v=398-latest-bill/);
console.log('PASS: latest finalized bill only, no upcoming selector, anamat stays under deductions, natural vertical scrolling');
