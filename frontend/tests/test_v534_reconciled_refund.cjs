const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const source=fs.readFileSync('frontend/app.js','utf8');
const code=source.slice(source.indexOf('async function voidTermFeed('),source.indexOf('function saveTermFeed('));
function setup(row){
 const dialogs=[],calls=[],fields={v538RefundMethod:{value:''},v538RefundDay:{value:'2026-12-29'},v538RefundConfirm:{disabled:true,isConnected:true}};
 const context={v528FeedRow:()=>row,state:{feedRows:[]},t:(mr,en)=>en,clean:String,money:v=>'₹'+v,
  showModal:(title,content,foot)=>dialogs.push({title,content,foot}),select:()=>'',input:()=>'',value:k=>fields[k].value,$:s=>fields[s.slice(1)],
  dairyDay:()=> '2026-12-29',validCalendarDate:value=>value==='2026-12-29',run:fn=>fn(),v528FeedDeleting:false,
  v528VoidFeed:async (r,refund)=>calls.push({r,refund:JSON.parse(JSON.stringify(refund))})};
 vm.createContext(context);vm.runInContext(code,context);
 return {dialogs,calls,fields,run:()=>context.voidTermFeed({dataset:{id:1}})};
}
test('split cash refund uses app dialog with actual paid amount, method and date',async()=>{
 const s=setup({sale_total:'1220',received_amount:'500',payment_mode:'CASH'});
 await s.run();assert.equal(s.dialogs.length,1);
 assert.match(s.dialogs[0].content,/₹500/);assert.doesNotMatch(s.dialogs[0].content,/₹1220/);
 assert.equal(s.fields.v538RefundConfirm.disabled,true);
 s.fields.v538RefundMethod.value='CASH';s.fields.v538RefundMethod.onchange();
 await s.fields.v538RefundConfirm.onclick();
 assert.deepEqual(s.calls[0].refund,{refund_confirmed:true,refund_method:'CASH',refunded_on:'2026-12-29'});
});
test('cancel without confirming leaves paid receipt untouched; bill-only void needs no refund prompt',async()=>{
 const paid=setup({sale_total:'1220',received_amount:'500',payment_mode:'CASH'});
 await paid.run();assert.equal(paid.calls.length,0);
 const bill=setup({sale_total:'1220',received_amount:'0',payment_mode:'BILL'});
 await bill.run();assert.equal(bill.dialogs.length,0);assert.deepEqual(bill.calls[0].refund,{});
});
