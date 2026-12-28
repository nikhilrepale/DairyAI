const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const source=fs.readFileSync(path.join(__dirname,'../ecosystem/app.js'),'utf8');
function fixture(){
  const ctx=vm.createContext({DairyAIBillLayout:require('../ecosystem/bill-layout.js'),state:{seenIds:new Set(),session:{dairy:'चाचणी'},profile:{name:'दिलीप'}},currency:v=>'₹'+Number(v).toFixed(2),esc:v=>String(v??'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;')});
  const cut=(a,b)=>source.slice(source.indexOf(a),source.indexOf(b));
  vm.runInContext(cut('  const inboxRecent','  async function downloadProtectedPdf')+'\n'+cut('  const marathiNumberWords','  function latestFinalizedFarmerBill'),ctx);
  return ctx;
}
test('V447 messages: category tabs preserve corrections and per-category unread counts',()=>{
  const c=fixture();
  c.notes=[
    {id:1,kind:'EARNINGS_SENT_V3',collection_id:1,created_at:new Date().toISOString(),message:'confirmed'},
    {id:2,kind:'MILK_CORRECTED_V4',collection_id:1,created_at:new Date().toISOString(),correction:{before:{litres:'10',amount:'400'},after:{litres:'9',amount:'360'}}},
    {id:3,kind:'FEED_SALE',feed_sale_id:1,created_at:new Date().toISOString(),message:'2026-12-15 | पशुखाद्य: Kandi 1 BAG | कपात ₹1220.00'}
  ];
  const html=vm.runInContext('noticeMarkup(notes)',c);
  assert.match(html,/data-message-section="milk"/);
  assert.match(html,/data-section-unread="milk" >2/);
  assert.match(html,/−₹40\.00/);
  assert.doesNotMatch(html,/−₹1220\.00/);
  assert.doesNotMatch(html,/<details/);
  const feed=vm.runInContext('noticeMarkup(notes,[],"feed")',c);
  assert.match(feed,/−₹1220\.00/);
  assert.doesNotMatch(feed,/data-message-uid="n-2"/);
  c.notes[2].created_at=new Date(Date.now()+1000).toISOString();
  assert.equal(vm.runInContext('preferredSection(notes)',c),'feed');
  c.state.seenIds.add('n-3');
  assert.equal(vm.runInContext('preferredSection(notes)',c),'milk');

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
test('V447 farmer receipt pairs shifts per date and includes complete bill',()=>{
  const c=fixture();
  c.bill={name:'दिलीप',milk_amount:'120',litres:'3',feed_amount:'160',total_earnings:'120',total_deductions:'160',final_payable:'-40',feed_lines:[{date:'2026-12-21',amount:'160',items:[{product:'Hira',quantity:'1.000',unit:'BAG',amount:'160'}]}],milk_lines:[{date:'2026-12-21',session:'morning',litres:'3',fat:'3.5',snf:'8.5',rate:'40',amount:'120'}]};
  const html=vm.runInContext('farmerBillMarkup(bill,"2026-12-21","2026-12-31")',c);
  assert.equal((html.match(/<tbody>/g)||[]).length,13);
  assert.equal((html.match(/<tr>/g)||[]).length,16);
  assert.match(html,/21–31 डिसेंबर 2026/);
  assert.doesNotMatch(html,/डेअरीला द्यायची रक्कम/);assert.match(html,/एकूण देय \/ बाकी<\/th><td>0\.00<\/td><td>40\.00/);
  assert.match(html,/>40\.00</);
  assert.match(html,/दर ₹/);
  assert.match(html,/Hira/);
  assert.match(html,/class="v458-finance"/);
  assert.ok(html.indexOf('farmer-register')<html.indexOf('v458-finance'));
  assert.ok(html.indexOf('Hira')<html.lastIndexOf('एकूण देय / बाकी'));
  assert.doesNotMatch(html,/23-12-2026/);
});

test('V447 preserves recorded precision, extra milk types and general broadcasts',()=>{
  const c=fixture();
  const html=vm.runInContext('milkRegister([{date:"2026-12-01",session:"morning",milk_type:"cow",litres:"23.500",fat:"3.500",snf:"8.500",rate:"41.1250",amount:"966.44"},{date:"2026-12-01",session:"morning",milk_type:"buffalo",litres:"1.125",fat:"5.500",snf:"8.700",rate:"51",amount:"57.38"}],"2026-12-01","2026-12-10")',c);
  assert.match(html,/23\.5/);
  assert.doesNotMatch(html,/23\.500/);
  assert.match(html,/41\.13/);
  assert.match(html,/1\.125/);
  assert.match(html,/rowspan="2"/);
  assert.match(html,/म्हैस/);
  const inbox=vm.runInContext('noticeMarkup([],[{id:1,created_at:new Date().toISOString(),message:"Important broadcast"}],"feed")',c);
  assert.match(inbox,/Important broadcast/);
});

test('v479 rate is distinct from milk earnings, including old notices',()=>{
  const c=fixture();
  c.note={uid:'n-1',kind:'EARNINGS_SENT_V3',collection_id:1,created_at:new Date().toISOString(),
    message:'2026-12-23 · morning · 10 L | FAT 3.0 | SNF 8.0 | ₹435.00 | दर ₹43.50/लि.'};
  const html=vm.runInContext('noticeCard(note)',c);
  assert.match(html,/दर ₹43\.50/);
  assert.match(html,/farmer-message-amount[^>]*>₹435\.00/);
  c.note.message='2026-12-23 · morning · 10 L | FAT 3 | SNF 8 | ₹420.00';
  const old=vm.runInContext('noticeCard(note)',c);
  assert.match(old,/farmer-message-amount[^>]*>₹420\.00/);
});
