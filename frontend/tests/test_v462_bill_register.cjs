const assert=require('node:assert/strict');
const {financeTable,milkTable}=require('../ecosystem/bill-layout.js');
const html=financeTable({credits:[['दूध जमा',2000]],finance_deductions:[{label:'पशुखाद्य',due:3000,recovered:2000,outstanding:1000},{label:'उचलीचे व्याज',due:100,recovered:0,outstanding:100}],total_outstanding:1100});
assert.match(html,/−2,000\.00/);
assert.match(html,/1,100\.00/);
assert.match(html,/इतर कपात/);assert.doesNotMatch(html,/उचल व्याज/);
assert.doesNotMatch(html,/एकूण जमा|एकूण कपात/);assert.match(html,/एकूण देय \/ बाकी/);assert.doesNotMatch(html,/उचलीचे व्याज/);assert.match(html,/इतर कपात/);assert.doesNotMatch(html,/उचल व्याज/);
assert.match(milkTable([{date:'2026-12-21',litres:3.5,fat:3.5,snf:8.5,rate:40,amount:140}], '2026-12-21','2026-12-22'),/FAT/);
console.log('v462 signed deductions, outstanding and milk register passed');
