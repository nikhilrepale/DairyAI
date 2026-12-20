'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const {test}=require('node:test');
const app=fs.readFileSync(require('node:path').join(__dirname,'../ecosystem/app.js'),'utf8');
const ctx=vm.createContext({esc:v=>String(v??''),currency:v=>'₹'+Number(v).toFixed(2),state:{}});
vm.runInContext(app.slice(app.indexOf('  function displayDate('),app.indexOf('  async function openMilkCorrection(')),ctx);

test('calendar register retains all 20 shifts, exact precision, pending vs blank, and correction marker',()=>{
  const rows=[{id:7,corrected:true,collection_date:'2026-12-13',shift:'morning',litres:'9.125',fat:'3.5',snf:'8.5',rate:'40',amount:'365'},
      {id:8,collection_date:'2026-12-20',shift:'morning',litres:'8',amount:null}];
  const html=ctx.milkRegister(rows,'2026-12-11','2026-12-20',{live:true});
  assert.equal((html.match(/rowspan="2"/g)||[]).length,10);
  assert.equal((html.match(/<tr>/g)||[]).length,21);
  assert.match(html,/9\.125/);assert.match(html,/data-milk-correction="7"/);assert.match(html,/milk-pending">बाकी/);
  assert.doesNotMatch(html,/2026-12-13/);assert.match(html,/rowspan="2">13<\/th>/);
  assert.equal(ctx.displayDate('2026-12-13'),'13-12-2026');
  assert.match(ctx.milkRegister([], '2026-12-31','2027-01-01'),/31-12/);
});

test('corrected money comparison gives gain/loss and no invented amount for older audit',()=>{
  const c={collection_date:'2026-12-13',shift:'morning'};
  const before={litres:'10',rate:'40',amount:'400'},after={litres:'9',rate:'40',amount:'360'};
  assert.match(ctx.correctionMarkup(c,{before,after}),/₹40\.00 कमी मिळणार/);
  assert.match(ctx.correctionMarkup(c,{before:after,after:before}),/₹40\.00 जास्त मिळणार/);
  assert.match(ctx.correctionMarkup(c,{before:{litres:10},after:{litres:9}}),/जुना तपशील उपलब्ध नाही/);
});

test('finalized view uses shared breakdown, signals discrepancies and displays debt clearly',()=>{
  const snapshot={final_payable:'-3682',litres:56.5,bill_breakdown:{credits:[['दूध जमा','2285.50']],deductions:[['अनामत','113']],total_earnings:'2398.50',total_deductions:'6080.50',credit_detail_difference:'113',deduction_detail_difference:'-113',net_difference:'0'}};
  const html=ctx.farmerBillMarkup(snapshot,'2026-12-01','2026-12-10');
  assert.match(html,/डेअरीला द्यायची रक्कम/);assert.match(html,/₹3682\.00/);
  assert.match(html,/जमा तपशीलातील फरक/);assert.match(html,/डेअरीकडे पडताळा/);assert.match(html,/दैनंदिन दूध तपशील/);
});
