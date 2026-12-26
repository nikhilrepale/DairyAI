const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=name=>fs.readFileSync(path.join(__dirname,'..',name),'utf8');
const t=(mr,en)=>en,money=x=>'₹'+Number(x).toFixed(2);
function payout(width=360){const window={matchMedia:()=>({matches:width>=721})};vm.runInNewContext(read('payout-workspace.js'),{window});return window.DairyAIPayouts;}
test('exact roll search and compact warnings-first order',()=>{
 const p=payout(),rows=[{code:'101',name:'A'},{code:'1',name:'B'},{code:'१०',name:'C'}];
 assert.equal(p.matches(rows[0],'1'),false);assert.equal(p.matches(rows[1],'१'),true);
 assert.equal(p.matches(rows[2],'10'),true);
 assert.equal(p.prioritize(rows,r=>({warning:r.code==='101'}))[0].code,'101');
});
test('compact mobile table retains bank cell data; desktop expands without changing it',()=>{
 const rows=[{code:'1',name:'Farmer <1>',customer_id:1,amount:120000.15,file_cells:['XXXX1234','120000.15','SBIN0001234']}],columns=[['ACC','account'],['AMOUNT','amount'],['IFSC','ifsc']];
 const opt={t,money,kind:'FARMER',warning:()=>({warning:true,delta:5000}),detail:()=>{}};
 const small=payout().table(rows,columns,opt),large=payout(1280).table(rows,columns,opt);
 assert.match(small,/v502-payment-warning/);assert.match(small,/Farmer &lt;1&gt;/);
 assert.doesNotMatch(small,/v504-expanded/);assert.match(large,/v504-expanded/);
 assert.match(small,/data-bank-index="0">XXXX1234/);assert.match(small,/data-bank-index="2">SBIN0001234/);
 assert.equal((small.match(/class="v504-extra-cell"/g)||[]).length,6);
 assert.match(small,/₹120000.15/);assert.doesNotMatch(small,/Farmer &lt;1&gt;\s*›/);
});
test('account register returns to selected billing view and avoids cross-farmer fallback',()=>{
 const s=read('app.js');
 assert.match(s,/v496Drill.account=\{id,code:/);
 assert.match(s,/termUI.farmer=String\(account.id\)/);
 assert.match(s,/go\('billing',\{billingSubview:target.subview/);
 assert.match(s,/stage_for_review:!direct,preserve_pending:true/);
 assert.match(s,/farmer_id:a.id,limit:50,offset/);
});
