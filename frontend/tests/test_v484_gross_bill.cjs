const test=require('node:test');
const assert=require('node:assert/strict');
const {milkTable,financeTable,bakshisSummary}=require('../ecosystem/bill-layout.js');

test('Three-day register displays only 21–23 and the gross rate',()=>{
 const html=milkTable([{date:'2026-12-22',session:'morning',litres:'10',fat:'3.8',snf:'8.5',rate:'44.10',amount:'441.00'}],
  '2026-12-21','2026-12-23');
 assert.match(html,/>21<.*>22<.*>23</s);
 assert.doesNotMatch(html,/>24</);
 assert.match(html,/>44.10</);assert.match(html,/>441.00</);
});
test('Diwali receipt has base milk rate and Anamat only; no premium disclosure',()=>{
 const common={credits:[['दूध रक्कम','441.00']],total_earnings:'441.00',
  bakshis_notes:['₹42.60 + ₹1.50'],bakshis_cards:[{formula:'₹42.60 + ₹1.50'}]};
 assert.equal(bakshisSummary(common),'');
 const regular=financeTable({...common,finance_deductions:[],total_deductions:'0',payable:'441'});
 assert.doesNotMatch(regular,/बक्षीस|42\.60|1\.50/);
 const diwali=financeTable({credits:[['दूध रक्कम','426.00']],total_earnings:'426.00',total_deductions:'20',
  finance_deductions:[{label:'अनामत कपात',due:20,recovered:20,outstanding:0}],total_outstanding:0,payable:'406'});
 assert.match(diwali,/अनामत कपात/);assert.doesNotMatch(diwali,/बक्षीस|441\.00|15\.00|35\.00/);
 assert.match(diwali,/426\.00/);assert.match(diwali,/20\.00/);
 const cells=milkTable([{date:'2026-12-22',session:'morning',litres:'10',fat:'3.8',snf:'8.5',rate:'42.60',amount:'426.00'}],
   '2026-12-21','2026-12-23');
 assert.match(cells,/>42.60</);assert.match(cells,/>426.00</);assert.doesNotMatch(cells,/44\.10|441\.00/);
});
