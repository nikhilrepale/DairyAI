const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const app=fs.readFileSync('frontend/app.js','utf8');
const css=fs.readFileSync('frontend/owner-adaptive.css','utf8');
const context=vm.createContext({clean:v=>String(v),money:v=>'₹'+v});
const evaluate=s=>vm.runInContext(s,context);
evaluate(app.slice(app.indexOf('function milkDecimal'),app.indexOf('function quickFarmer')));
test('milk register removes redundant zeros without changing historical measurements',()=>{
 for(const [v,want] of [['23.500','23.5'],['3.500','3.5'],['8.500','8.5'],['0.000','0.0'],['22','22.0'],['23.125','23.125']])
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
test('amount and per litre rate share one review cell with independent bindings and estimate is marked',()=>{
 assert.match(evaluate("milkPreviewText(40,940,true)"),/<strong>₹940<\/strong><small>₹40\/लि\. · ~<\/small>/);
 assert.equal(evaluate("milkPreviewText(null,null)"),'—');
 assert.match(app,/data-term-price/);
 const pair=app.slice(app.indexOf('function v511MoneyPair'),app.indexOf('function v510MilkRecent'));
 assert.match(pair,/data-review-rate/);assert.match(pair,/data-review-amount/);
 assert.match(app,/milk-money-cell v511-money-cell[^>]*>\$\{v511MoneyPair\(r.rate,r.amount,r.id\)\}/);
});
test('keyboard chain, visible milk inputs and save return to roll',()=>{
 assert.match(app,/nextField=\{quickRoll:'quickLitres',quickLitres:'quickFat',quickFat:'quickSnf'\}/);
 assert.match(app,/inputRoll\.focus\(\{preventScroll:true\}\);ownerKeepFocusedVisible/);
 assert.match(app,/visualViewport\?\.addEventListener\('resize',ownerKeepFocusedVisible\)/);
 assert.match(css,/#shell #quickMilkForm>\.entry-shifts\{[^}]*grid-template-columns:minmax/);
});
test('quick entry stays on the same field until explicit next',()=>{
 const handlers={};let advanced=0;
 const field={dataset:{},value:'',addEventListener:(name,fn)=>handlers[name]=fn,select:()=>{}};
 context.bindQualityInput(field,15,()=>advanced++);
 handlers.focus();
 field.value='3';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.');
 field.value='3.5';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.5');assert.equal(advanced,0);
 field.value='3.55';handlers.input({inputType:'insertText'});
 assert.equal(field.value,'3.5');assert.equal(advanced,0);
});
test('previous entry shows the true date, shift and values, not an average',()=>{
 const c=vm.createContext({t:(_mr,en)=>en,milkDecimal:context.milkDecimal});
 vm.runInContext(app.slice(app.indexOf('function quickPreviousText'),app.indexOf('function quickPrevious(immediate')),c);
 const row={date:'2026-12-20',shift:'morning',litres:'23.500',fat:'3.500',snf:'8.500'};
 assert.equal(c.quickPreviousText(row,'2026-12-21'),'Yesterday 20-12-2026 · Morning · 23.5 L · FAT 3.5 · SNF 8.5');
 assert.match(c.quickPreviousText({...row,date:'2026-11-01',fat:null},'2026-12-21'),/^01-11-2026.*FAT —/);
});
test('previous lookups ignore superseded farmer responses and deduplicate focus',async()=>{
 let farmer={id:1},requests=[];
 const host={isConnected:true,hidden:true,textContent:''};
 const c=vm.createContext({t:(_mr,en)=>en,milkDecimal:context.milkDecimal,quickFarmer:()=>farmer,$:q=>q==='#quickPrevious'?host:null,
 state:{entryDay:'2026-12-21',entryShift:'morning'},ownerOfflineScope:()=> 'tenant',navigator:{onLine:true},
 v510QuickHistory:new Map(),termUI:{scope:'tenant',rows:[]},v510HistoryPath:()=> 'history',ownerSnapshot:async()=>undefined,v510MilkBaseline:()=>null,defaultMilkType:()=> 'cow',qs:obj=>new URLSearchParams(obj).toString(),setTimeout,clearTimeout,
 api:url=>new Promise(resolve=>requests.push({url,resolve}))});
 vm.runInContext(app.slice(app.indexOf('let quickBaseline'),app.indexOf('function quickPrice()'))+app.slice(app.indexOf('function workflowVague'),app.indexOf('function workflowVolumeBlur')),c);
 c.quickPrevious(true);c.quickPrevious(true);await new Promise(setImmediate);assert.equal(requests.length,1);
 farmer={id:2};c.quickPrevious(true);await new Promise(setImmediate);assert.equal(requests.length,2);
 const entry={date:'2026-12-20',shift:'morning',litres:'5',fat:'3.5',snf:'8.5'};
 requests[1].resolve({entry});await new Promise(resolve=>setImmediate(resolve));
 requests[0].resolve({entry:{...entry,litres:'99'}});await new Promise(resolve=>setImmediate(resolve));
 assert.match(host.textContent,/5\.0 L/);assert.doesNotMatch(host.textContent,/99\.0 L/);
});
