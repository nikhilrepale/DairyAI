'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {JSDOM}=require('jsdom');
const asset=n=>fs.readFileSync(require.resolve('../ecosystem/'+n),'utf8');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const extract=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
function fixture(html,mobile=true){
 const d=new JSDOM(html,{runScripts:'outside-only',pretendToBeVisual:true,url:'https://fixture.invalid'}),w=d.window,doc=w.document;
 w.matchMedia=()=>({matches:mobile});w.scrollBy=()=>{};w.HTMLElement.prototype.scrollIntoView=function(){};
 for(const n of ['milk-decimal.js','entry-keypad.js','register-v486.js'])w.eval(asset(n));
 return {d,w,doc,$:s=>doc.querySelector(s),press:w.DairyAIEntryKeys.press};
}
test('one mobile numeric IME: readonly before focus, canonical value, explicit name-search mode, desktop restoration',()=>{
 const {d,w,doc,$,press}=fixture('<form><input id="farmerSearch" inputmode="numeric"><input id="amount" inputmode="decimal" required><input id="name"><input id="original" inputmode="decimal" readonly><button></button></form>');
 try{
  const fields=()=>[$('#farmerSearch'),$('#amount'),$('#name')],form=$('form'),snapshots=[];
  w.DairyAIEntryKeys.bind(form,{fields,save:()=>snapshots.push(fields().map(x=>x.value))});
  assert.equal($('#farmerSearch').readOnly,true);assert.equal($('#amount').readOnly,true);assert.equal($('#amount').inputMode,'none');
  $('#farmerSearch').focus();['1','2','3','back'].forEach(press);assert.equal($('#farmerSearch').value,'12');
  press('right');assert.equal(doc.activeElement,$('#amount'));press('right');assert.equal(doc.activeElement,$('#amount'),'required blank must not advance despite readonly');
  ['5','.','2'].forEach(press);press('down');assert.equal(doc.activeElement,$('#name'));assert.equal(doc.querySelectorAll('.v513-entry-keypad:not([hidden])').length,0);
  w.DairyAIEntryKeys.setRollSearch($('#farmerSearch'),true);$('#farmerSearch').focus();assert.equal($('#farmerSearch').readOnly,false);assert.equal($('#farmerSearch').inputMode,'search');assert.equal(doc.querySelectorAll('.v513-entry-keypad:not([hidden])').length,0);
  w.DairyAIEntryKeys.setRollSearch($('#farmerSearch'),false);$('#farmerSearch').focus();assert.equal($('#farmerSearch').readOnly,true);assert.equal(doc.querySelectorAll('.v513-entry-keypad:not([hidden])').length,1);
  w.matchMedia=()=>({matches:false});w.dispatchEvent(new w.Event('resize'));assert.equal($('#farmerSearch').readOnly,false);assert.equal($('#amount').readOnly,false);assert.equal($('#original').readOnly,true);assert.equal(doc.querySelectorAll('.v513-entry-keypad:not([hidden])').length,0);
 }finally{d.window.close();}
});
for(const mobile of [true,false])test('collector feed loop '+(mobile?'touch':'laptop')+': stock and rate with product, payment selector saves default deduction, fresh roll',async()=>{
 const {d,w,doc,$,press}=fixture('<main id="host"></main>',mobile);
 try{
  const payloads=[],host=$('#host'),products=[{id:1,name:'Hira',unit:'BAG',price:1680,available:23,sales_count:8},{id:2,name:'Kandi',unit:'BAG',price:1220,available:65}];
  w.DairyAIRegister486.feedRegister(host,{scope:'v518',single:true,mode:'date',start:'2026-12-27',end:'2026-12-27',people:[{id:1,code:'12',name:'Farmer'}],products,save:async r=>payloads.push({...r}),notify(){},refresh:async()=>{}});
  const key=k=>mobile?press(k):doc.activeElement.dispatchEvent(new w.KeyboardEvent('keydown',{key:({right:'ArrowRight',next:'Enter',down:'ArrowDown'})[k],bubbles:true,cancelable:true}));
  const roll=$('[data-field=roll]');roll.focus();if(mobile){press('1');press('2');}else{roll.value='12';roll.dispatchEvent(new w.Event('input',{bubbles:true}));}
  key('next');assert.match($('.v518-product-meta').textContent,/23/);assert.match($('.v518-product-meta').textContent,/1,680/);
  key('down');assert.match($('.v518-product-meta').textContent,/65/);assert.match($('.v518-product-meta').textContent,/1,220/);
  key('right');const qty=$('[data-field=quantity]');assert.equal(doc.activeElement,qty);if(mobile)press('2');else{qty.value='2';qty.dispatchEvent(new w.Event('input',{bubbles:true}));qty.setSelectionRange(1,1);}
  key('down');assert.equal(doc.activeElement._v513Select.dataset.field,'payment_mode');key('right');assert.equal(doc.activeElement.dataset.field,'payment_amount');key('next');await new Promise(r=>setTimeout(r,30));assert.equal(payloads.length,1);assert.equal(payloads[0].payment_mode,'BILL');assert.equal(payloads[0].quantity,'2');assert.equal(doc.activeElement.dataset.field,'roll');assert.equal(doc.activeElement.value,'');
 }finally{d.window.close();}
});
test('managed readonly milk fields retain the original one-decimal normalization and auto-decimal',()=>{
 const {d,w,doc,$,press}=fixture('<form><input id="quickLitres" inputmode="decimal"><input id="quickFat" inputmode="decimal"><input id="quickSnf" inputmode="decimal"></form>');
 try{w.DairyAIEntryKeys.bind($('form'),{fields:()=>[$('#quickLitres'),$('#quickFat'),$('#quickSnf')]});$('#quickLitres').focus();
  ['3','.','2','3'].forEach(press);assert.equal($('#quickLitres').value,'3.3');press('down');assert.equal(doc.activeElement,$('#quickFat'));
  ['3','2','3'].forEach(press);assert.equal($('#quickFat').value,'3.3');press('next');['8','5'].forEach(press);assert.equal($('#quickSnf').value,'8.5');
 }finally{d.window.close();}
});
test('collector captures null quality; supplied invalid values and milk-sale/owner missing quality remain rejected',()=>{
 const pricing=require('../ecosystem/offline-pricing.js'),src=asset('collector-fast.js');
 const ctx={window:{DairyAIOfflinePricing:pricing},collectorPricing:{current:()=>null}};
 vm.runInNewContext(src.slice(src.indexOf(' function collectorQualityIssues('),src.indexOf(' function rowQualityArgs(')),ctx);
 const body={collection_date:'2026-12-27',milk_type:'cow'};
 for(const q of [{fat:null,snf:null},{fat:'3.5',snf:''},{fat:'',snf:'8.5'}])assert.doesNotThrow(()=>ctx.collectorQualityGuard({...body,...q}));
 for(const q of [{fat:'1.5',snf:null},{fat:null,snf:'5.0'},{fat:0,snf:null}])assert.throws(()=>ctx.collectorQualityGuard({...body,...q}));
 assert.throws(()=>ctx.collectorQualityGuard({...body,purpose:'SALE',fat:null,snf:null}));
 assert.ok(Object.keys(pricing.qualityIssues(null,{...body,fat:null,snf:null})).length===2);
});
test('owner milk history keeps all seven columns including rate/total, delete and delivery status; 4th is marked separately',()=>{
 const {d,w,$}=fixture('<main></main>',false);
 try{
  Object.assign(w,{ownerOfflineScope:()=> 'one',v510RecentScope:'one',v510RecentRows:new Map(),t:(mr,en)=>en,clean:String,workflowVague:()=>false,v486RecentDelete:()=>'<button>Delete</button>',v486DeleteButton:()=>'<button>Delete</button>',v496SaleWarning:()=>[],v510ShortName:n=>n,ownerPricing:null,v510RowStatus:()=>'<span>✓✓</span>'});
  w.eval(extract('function v511MoneyNumber(','function v513FeedRecent('));
  const rows=Array.from({length:5},(_,i)=>({id:i+1,code:String(i+1),name:'Farmer',litres:5,fat:3.5,snf:8.5,rate:40,amount:200,request_id:i+1,approval_status:'PENDING',canDelete:true}));
  for(const kind of ['milk','sale']){
   $('main').innerHTML=w.v510MilkRecent(rows,kind,null);
   assert.equal($('main .v510-ledger-head').children.length,7);
   assert.equal($('main').querySelectorAll('.v510-ledger-row:not(.v510-ledger-head)').length,4);
   assert.ok($('main .v512-age-3'));assert.ok($('main .v512-age-0 .v511-money'));
   $('main').innerHTML=w.v510MilkRecent(rows,kind,null,true);
   assert.equal($('main').querySelectorAll('.v510-ledger-row:not(.v510-ledger-head)').length,5);assert.equal($('main .v518-recent'),null);
  }
 }finally{d.window.close();}
});
