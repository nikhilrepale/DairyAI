const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
const app=read('app.js'),collector=read('ecosystem/collector-fast.js');
const ctx=vm.createContext({t:(_m,e)=>e,money:x=>'₹'+Number(x).toFixed(2),clean:String,state:{billing:{}}});
vm.runInContext(app.slice(app.indexOf('function v498MoneyNumber'),app.indexOf('function v498ShowBillDifference')),ctx);
test('warning is inclusive, symmetric and based on net rather than gross',()=>{
 const previous={net:'10000.00',gross:'15000.00',deductions:'5000.00'};
 const diff=net=>ctx.v498AccountingDiff({net,gross:'15000',deductions:15000-Number(net)},previous);
 assert.equal(diff('15000').warning,true);
 assert.equal(diff('5000').warning,true);
 assert.equal(diff('14999.99').warning,false);
 assert.equal(diff('5000.01').warning,false);
 const changed=ctx.v498AccountingDiff({net:'10000',gross:'22000',deductions:'12000'},previous);
 assert.equal(changed.warning,false);
});
test('missing prior amounts or new farmer are not treated as zero',()=>{
 const current={net:'15000',gross:'15000',deductions:'0'};
 assert.equal(ctx.v498AccountingDiff(current,null),null);
 assert.equal(ctx.v498AccountingDiff(current,{net:null,gross:'10000',deductions:'0'}),null);
 assert.equal(ctx.v498BillDifference({customer_id:17,payable:'15000',total_earnings:'15000',total_deductions:'0'},{rows:{18:current}}),null);
});
test('explanation distinguishes increased credits from reduced deductions',()=>{
 const d=ctx.v498AccountingDiff({net:15000,gross:15000,deductions:0},{net:10000,gross:15000,deductions:5000});
 const html=ctx.v498DifferenceMarkup(d,{start:'2026-12-01',end:'2026-12-10'},'2026-12-11');
 assert.match(html,/Change in deductions.*−₹5000.00/);
 assert.doesNotMatch(html,/Change in credits/);
 assert.match(html,/does not block finalization/);
});
test('collector home counter uses one scoped existing progress endpoint',()=>{
 const fn=collector.slice(collector.indexOf('async function v498CollectorHome'),collector.indexOf('function setCollectorView'));
 assert.equal((fn.match(/await api\(/g)||[]).length,1);
 assert.match(fn,/\/api\/v3\/register\/progress/);
 assert.match(fn,/saved.day===day&&saved.shift===shift/);
 assert.match(fn,/scope===state.scope/);
});
