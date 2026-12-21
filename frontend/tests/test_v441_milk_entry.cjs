const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8');
const css=fs.readFileSync('frontend/owner-adaptive.css','utf8');
const context=vm.createContext({clean:v=>String(v),money:v=>'₹'+v});
const evaluate=s=>vm.runInContext(s,context);
evaluate(app.slice(app.indexOf('function milkDecimal'),app.indexOf('function quickFarmer')));
test('milk register removes redundant zeros without changing historical measurements',()=>{
 for(const [v,want] of [['23.500','23.5'],['3.500','3.5'],['8.500','8.5'],['0.000','0'],['23.125','23.125']])
  assert.equal(context.milkDecimal(v),want);
});
test('quality auto decimal, single fractional digit, Devanagari and deliberate edits',()=>{
 const f=context.qualityInputValue;
 assert.equal(f('3','','insertText',15),'3.');
 assert.equal(f('3.5','3.','insertText',15),'3.5');
 assert.equal(f('3.55','3.5','insertText',15),'3.5');
 assert.equal(f('३','','insertText',15),'3.');
 assert.equal(f('3.५','3.','insertText',15),'3.5');
 assert.equal(f('3','3.','deleteContentBackward',15),'3');
 assert.equal(f('35','3','insertText',15),'3.5');
 assert.equal(f('10.5','','insertFromPaste',15),'10.5');
});
test('amount and per litre rate fit one cell and estimate is marked',()=>{
 assert.match(evaluate("milkPreviewText(40,940,true)"),/<strong>₹940<\/strong><small>₹40\/लि\. · ~<\/small>/);
 assert.equal(evaluate("milkPreviewText(null,null)"),'—');
 assert.match(app,/data-term-price/);
 assert.match(app,/data-review-amount=.*data-review-rate=/);
});
test('keyboard chain, visible milk inputs and save return to roll',()=>{
 assert.match(app,/nextField=\{quickRoll:'quickLitres',quickLitres:'quickFat',quickFat:'quickSnf'\}/);
 assert.match(app,/inputRoll\.focus\(\{preventScroll:true\}\);ownerKeepFocusedVisible/);
 assert.match(app,/visualViewport\?\.addEventListener\('resize',ownerKeepFocusedVisible\)/);
 assert.match(css,/owner-quick-values .quick-milk-form .entry-shifts\{display:none!important/);
});
test('quick entry quality input advancing is event driven and extra digits are ignored',()=>{
 const handlers={};let advanced=0;
 const field={dataset:{},value:'',addEventListener:(name,fn)=>handlers[name]=fn,select:()=>{}};
 context.bindQualityInput(field,15,()=>advanced++);
 handlers.focus();
 field.value='3';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.');
 field.value='3.5';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.5');assert.equal(advanced,1);
 field.value='3.55';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.5');assert.equal(advanced,1);
});
test('previous three days includes priced records and excludes other shift/type',()=>{
 assert.match(app,/\['RECEIVED','PRICED'\]\.includes\(r.state\)/);
 assert.match(app,/r.date>=start&&r.date<day&&r.shift===shift&&r.milk_type===defaultMilkType\(farmer\)/);
});
