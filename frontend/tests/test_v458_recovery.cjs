'use strict';
const {asset}=require('./release_contract.js');
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const layout=require('../ecosystem/bill-layout.js');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');

test('actual deduction and due are aligned; previous feed remains its own row',()=>{
 const html=layout.financeTable({credits:[['दूध जमा','2500']],finance_deductions:[
  {label:'मागील पशुखाद्य बाकी',due:1000,recovered:1000,outstanding:0},
  {label:'पशुखाद्य',due:900,recovered:500,outstanding:400}],total_earnings:2500,total_deductions:1500,total_outstanding:400});
 assert.match(html,/मागील पशुखाद्य बाकी<\/th><td>−1,000\.00<\/td><td>0\.00<\/td>/);
 assert.match(html,/पशुखाद्य<small>देय ₹900\.00<\/small><\/th><td>−500\.00<\/td><td>400\.00<\/td>/);
 assert.match(html,/येणे बाकी<\/th><td><\/td><td>400\.00/);
 assert.match(html,/येणे बाकी ₹/);
});
test('both milk shifts and the finance table are shared; all columns receive a divider',()=>{
 assert.match(layout.milkTable([{date:'2026-11-01',session:'morning',litres:5,fat:3.5,snf:8.5,rate:40,amount:200}],'2026-11-01','2026-11-10'),/v458-milk-register/);
 const css=read('ecosystem/bill-layout.css');
 assert.match(css,/border-left:1px solid #cdded1/);
 for(const file of ['index.html','ecosystem/farmer.html'])assert.match(read(file),asset('bill-layout.js'));
 assert.match(read('service-worker.js'),/\/ecosystem\/bill-layout\.js/);
 assert.match(read('ecosystem/app.js'),/DairyAIBillLayout.financeTable\(b,snapshot,false\)/);
 assert.match(read('app.js'),/layout.financeTable\(b,bill,false\)/);
});
test('owner configuration moves one priority and persists the full permutation',async()=>{
 const source=read('app.js'),a=source.indexOf('const recoveryLabels='),b=source.indexOf('async function settingsPage()',a);
 const target={innerHTML:''};let result;
 const ctx=vm.createContext({state:{session:{role:'OWNER'},recoveryPriority:['feed','advance_principal','anamat']},$:()=>target,t:(mr,en)=>en,clean:String,btn:()=>'',toast(){},put:async(p,b)=>{result={p,b};return b;}});
 vm.runInContext(source.slice(a,b),ctx);
 ctx.renderRecoveryPriority();assert.match(target.innerHTML,/Cattle feed/);
 ctx.moveRecoveryPriority({dataset:{index:'1',step:'-1'}});
 await ctx.saveRecoveryPriority();
 assert.equal(result.p,'/api/v2/billing/recovery-priority');
 assert.deepEqual(Array.from(result.b.priority),['advance_principal','feed','anamat']);
});
