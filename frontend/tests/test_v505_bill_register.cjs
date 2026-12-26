const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const read=p=>fs.readFileSync(path.join(__dirname,'..',p),'utf8');
const layout=require('../ecosystem/bill-layout.js');
test('ten and eleven day bills use distinct milk columns for both shifts and keep empty days',()=>{
 for(const end of ['2026-12-30','2026-12-31']){
  const rows=[{date:'2026-12-21',session:'morning',litres:'1250.125',fat:3.5,snf:8.5,rate:41.5,amount:51880.1875},
   {date:'2026-12-21',session:'evening',litres:10,fat:3.0,snf:8.0,rate:40,amount:400}];
  const html=layout.milkTable(rows,'2026-12-21',end);
  assert.equal((html.match(/<tbody>/g)||[]).length,Number(end.slice(-2))-20);
  const first=html.match(/<tbody>(.*?)<\/tbody>/s)[1];
  assert.equal((first.match(/<td /g)||[]).length,10);
  assert.match(first,/>1250\.125<\/td>/);assert.match(first,/>41\.50<\/td>/);assert.match(first,/>51880\.19<\/td>/);
  assert.match(first,/>400\.00<\/td>/);
  assert.equal((html.match(/दर ₹/g)||[]).length,2);
 }
});
test('billing main loads only history; PDF stays in its own view; keyboard and entry count retained',()=>{
 const s=read('app.js'),grid=read('ecosystem/register-v486.js');
 const landing=s.slice(s.indexOf('async function v505BillingLanding'),s.indexOf('async function billingPage'));
 assert.match(landing,/render\(\);/);assert.match(landing,/billing\/history/);
 assert.doesNotMatch(landing,/billing\/preview|milk-margin/);
 assert.match(s,/sub==='bank'&&!finalized&&state.session.role==='OWNER'/);
 assert.match(s,/position.restoreFocus=false/);
 assert.match(grid,/Number\(!!r.morning\?\.changed\)\+Number\(!!r.evening\?\.changed\)/);
 assert.doesNotMatch(grid,/aria-label="अंक कीपॅड"/);
 assert.match(grid,/ArrowLeft:'←',ArrowRight:'→',ArrowUp:'↑',ArrowDown:'↓'/);
});
