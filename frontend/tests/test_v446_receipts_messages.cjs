const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ecosystem/app.js'),'utf8');
function fixture(){
  const ctx=vm.createContext({state:{seenIds:new Set(),session:{dairy:'चाचणी'},profile:{name:'दिलीप'}},currency:v=>'₹'+Number(v).toFixed(2),esc:v=>String(v??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')});
  const cut=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
  vm.runInContext(cut('  const inboxRecent','  async function downloadProtectedPdf')+'\n'+cut('  function milkRegister','  function latestFinalizedFarmerBill'),ctx);
  return ctx;
}
test('V446 messages: milk notices collapsed by date, deductions and corrections visible',()=>{
  const c=fixture();
  c.notes=[
    {id:1,kind:'EARNINGS_SENT_V3',collection_id:1,created_at:new Date().toISOString(),message:'confirmed'},
    {id:2,kind:'MILK_CORRECTED_V4',collection_id:1,created_at:new Date().toISOString(),correction:{before:{litres:'10',amount:'400'},after:{litres:'9',amount:'360'}}},
    {id:3,kind:'FEED_SALE',feed_sale_id:1,created_at:new Date().toISOString(),message:'2026-12-15 | पशुखाद्य: Kandi 1 BAG | कपात ₹1220.00'}
  ];
  const html=vm.runInContext('noticeMarkup(notes)',c);
  assert.equal((html.match(/class="farmer-message-day"/g)||[]).length,1);
  assert.match(html,/−₹40\.00/);
  assert.match(html,/−₹1220\.00/);
  assert.match(html,/<details class="farmer-routine-notices">/);
  assert.ok(html.indexOf('data-message-uid="n-2"')<html.indexOf('<details'));
  assert.ok(html.indexOf('data-message-uid="n-1"')>html.indexOf('<details'));
});
test('V446 correction comparison never invents missing amounts or signs',()=>{
  const c=fixture();
  c.collection={collection_date:'2026-12-13',shift:'morning'};
  c.historical={before:{litres:'10',amount:'400'},after:{litres:'9',amount:'360'}};
  const corrected=vm.runInContext('correctionMarkup(collection,historical)',c);
  assert.match(corrected,/13-12-2026/);
  assert.match(corrected,/−₹40\.00/);
  assert.match(corrected,/10\.0/);
  const partial=vm.runInContext('correctionMarkup(collection,{before:{},after:{amount:"360"}})',c);
  assert.match(partial,/जुना तपशील उपलब्ध नाही/);
  assert.doesNotMatch(partial,/\+₹360/);
});
test('V446 farmer receipt shows two shifts per day, missing rows and published balance',()=>{
  const c=fixture();
  c.bill={name:'दिलीप',milk_amount:'120',litres:'3',feed_amount:'160',total_earnings:'120',total_deductions:'160',final_payable:'-40',milk_lines:[{date:'2026-12-21',session:'morning',litres:'3',fat:'3.5',snf:'8.5',rate:'40',amount:'120'}]};
  const html=vm.runInContext('farmerBillMarkup(bill,"2026-12-21","2026-12-31")',c);
  assert.equal((html.match(/<tbody>/g)||[]).length,11);
  assert.equal((html.match(/<tr>/g)||[]).length,23);
  assert.match(html,/21–31 डिसेंबर 2026/);
  assert.match(html,/डेअरीला द्यायची रक्कम/);
  assert.match(html,/₹40\.00/);
  assert.match(html,/दर ₹/);
  assert.doesNotMatch(html,/23-12-2026/);
});
