const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const script=fs.readFileSync(path.join(__dirname,'../ecosystem/business-rules.js'),'utf8');
const layout=require('../ecosystem/bill-layout.js');
const bill={start:'2027-01-01',end:'2027-01-10',litres:'100',billable_litres:'100',payable:'4000',milk_lines:[
 {date:'2027-01-01',session:'morning',litres:'10',fat:'3.5',snf:'8.5',rate:'42',amount:'420'}],
 bill_breakdown:{payable:'4000',credits:[['दूध रक्कम','4200']],deductions:[['अनामत','200']],total_deductions:'200',total_earnings:'4200'}};
function render(api){
 const context=vm.createContext({window:{DairyAIBillLayout:api}});
 vm.runInContext(script.replace('root.DairyAIRules=Object.freeze({mount,farmer,adminSetup});','root.DairyAIRules={billView,migrationView};'),context);
 return context.window.DairyAIRules;
}
test('bill preview works with exact older cached layout missing payableSummary',()=>{
 const old={number:layout.number,milkTable:layout.milkTable,financeTable:layout.financeTable};
 const html=render(old).billView({bill,original_amount:'4200',chart_name:'Cow',owner_reserve:150});
 assert.match(html,/4,000\.00/);assert.match(html,/एकूण देय/);assert.match(html,/दूध नोंदी/);
 assert.match(html,/अनामत/);assert.match(html,/150\.00/);
});
test('new layout and completely missing layout both show server values',()=>{
 for(const legacy of [layout,undefined]){
  const html=render(legacy).billView({bill,original_amount:'4200',chart_name:'Cow'});
  assert.match(html,/4,000\.00/);assert.match(html,/420\.00/);assert.match(html,/200\.00/);
 }
});
test('migration review shows counts, changes and custom names escaped',()=>{
 const html=render(layout).migrationView({farmers:182,inherited:160,counts:{anamat:2,anamat_zero:180,bonus_changed:2},
  bonus_before:{IMMEDIATE:1,DEFERRED:1,NONE:180},bonus_after:{IMMEDIATE:180,DEFERRED:2,NONE:0},
  custom_compatibility:{bonus:['<script>']},disabled_existing:['quantity']},'2027-01-01',{bonus:'बक्षीस',quantity:'लिटर घट'});
 assert.match(html,/182/);assert.match(html,/2027-01-01/);assert.match(html,/2 शेतकऱ्यांचा/);
 assert.match(html,/&lt;script&gt;/);assert.doesNotMatch(html,/<script>/);
});
