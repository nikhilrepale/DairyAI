const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('frontend/app.js','utf8');
const code=source.slice(source.indexOf('async function voidTermFeed('),source.indexOf('function saveTermFeed('));
function setup(row,answers){
 const prompts=[],calls=[];
 const context={v528FeedRow:()=>row,state:{feedRows:[]},t:(mr,en)=>en,
  prompt:(message,initial)=>{prompts.push({message,initial});return answers.shift();},
  dairyDay:()=> '2026-12-29',validCalendarDate:value=>value==='2026-12-29',
  v528VoidFeed:async (r,refund)=>calls.push({r,refund:JSON.parse(JSON.stringify(refund))})};
 vm.createContext(context);vm.runInContext(code,context);
 return {prompts,calls,run:()=>context.voidTermFeed({dataset:{id:1}})};
}
test('split cash refund asks about only the paid amount, then records method/date without a third dialog',async()=>{
 const s=setup({sale_total:'1220',received_amount:'500',payment_mode:'CASH'},['CASH','2026-12-29']);
 await s.run();
 assert.equal(s.prompts.length,2);
 assert.match(s.prompts[0].message,/₹500 has actually been refunded/);
 assert.doesNotMatch(s.prompts[0].message,/₹1220/);
 assert.deepEqual(s.calls[0].refund,{refund_confirmed:true,refund_method:'CASH',refunded_on:'2026-12-29'});
});
test('cancelling a paid refund leaves the receipt untouched; bill-only void needs no refund prompt',async()=>{
 const paid=setup({sale_total:'1220',received_amount:'500',payment_mode:'CASH'},[null]);
 await paid.run();assert.equal(paid.calls.length,0);
 const bill=setup({sale_total:'1220',received_amount:'0',payment_mode:'BILL'},[]);
 await bill.run();assert.equal(bill.prompts.length,0);assert.deepEqual(bill.calls[0].refund,{});
});
