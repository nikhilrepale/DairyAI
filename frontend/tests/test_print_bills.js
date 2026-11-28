'use strict';
const assert=require('node:assert/strict');
const print=require('../print-bills.js');
const mr=require('../ecosystem/marathi-typing.js');
assert.equal(mr.transliterate('Sarika Patil'),'सारिका पाटील');
assert.equal(mr.transliterate('Shubhangi'),'शुभांगी');
assert.equal(mr.transliterate('Savita'),'सविता');
assert.equal(mr.transliterate('Laxmi'),'लक्ष्मी');
assert.equal(mr.transliterate('Ganesh'),'गणेश');
assert(mr.learn('saritap','सारिता'));
assert.equal(mr.transliterate('Saritap'),'सारिता');
const bill={code:'007',name:'सारिका <script>alert(1)</script>',milk_amount:'400',
           litres:10,feed_amount:0,payable:380,anamat_amount:20,has_activity:true,
           milk_lines:[{date:'2026-11-01',session:'morning',litres:10,fat:3.5,snf:8.4,rate:40,amount:400}]};
const html=print.render({dairy:'Test Dairy',start:'2026-11-01',end:'2026-11-10',bills:[bill,bill]});
assert.equal((html.match(/class="bill" role="article"/g)||[]).length,2);
assert(html.includes('₹380.00'));
assert(html.includes('− ₹20.00'));
assert(html.includes('@page{size:A4'));
assert(html.includes('page-break-after:always'));
assert(!html.includes('<script>alert(1)</script>'));
assert(html.includes('&lt;script&gt;'));
assert.throws(()=>print.render({bills:[]}),/No finalized bills/);
console.log('Printable bills and Marathi typing checks passed');
