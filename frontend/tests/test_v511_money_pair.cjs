const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {JSDOM}=require('jsdom');
const s=fs.readFileSync('frontend/app.js','utf8');
test('both amounts are rendered on one monetary cell with independent, existing preview bindings',()=>{
 const c=vm.createContext({});vm.runInContext(s.slice(s.indexOf('function v511MoneyNumber'),s.indexOf('function v510MilkRecent')),c);
 const d=new JSDOM(c.v511MoneyPair('44.5','1335',18)).window.document;
 assert.equal(d.querySelector('.v511-money').children.length,3);
 assert.equal(d.querySelector('[data-review-rate="18"]').textContent,'₹44.5');
 assert.equal(d.querySelector('[data-review-amount="18"]').textContent,'₹1335.0');
 assert.equal(d.querySelector('[data-review-rate]').dataset.exact,'₹44.50');
 assert.equal(d.querySelector('[data-review-amount]').dataset.exact,'₹1335.00');
 assert.equal(c.v511MoneyNumber(null),'—');assert.equal(c.v511MoneyNumber(0),'0.0');
 assert.equal(c.v511MoneyNumber('1200000.59'),'1200000.6');
 assert.equal(c.v511MoneyNumber('bad'),'—');
});
