'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm');
const {JSDOM}=require('jsdom');
const app=fs.readFileSync(require.resolve('../app.js'),'utf8');
const take=(a,b)=>app.slice(app.indexOf(a),app.indexOf(b,app.indexOf(a)+1));
const keys=fs.readFileSync(require.resolve('../ecosystem/entry-keypad.js'),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,25));
for(const mobile of [true,false])test('v531 '+(mobile?'390px':'1440px')+' rates: view, edit, draft guard, keypad, atomic save',async()=>{
 const dom=new JSDOM('<main id="view"></main><dialog id="dialog"><div id="dialogBody"></div></dialog>',{url:'https://fixture.invalid',runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,d=w.document,$=s=>d.querySelector(s),calls=[];
 const state={products:[{id:1,product_name:'Feed A',stock_quantity:'59.000',purchase_price:'1600.00',selling_price:'1680.00',unit:'BAG',active:true},{id:2,product_name:'Feed B',stock_quantity:'20',purchase_price:'1000',selling_price:'0',unit:'BAG',active:true}]};
 Object.assign(w,{$,state,t:(_m,en)=>en,clean:String,dairyNavIcon:()=>'<svg></svg>',money:n=>'₹'+Number(n).toLocaleString('en-IN',{maximumFractionDigits:2}),feedQuantity:n=>String(Number(n)),feedUnit:()=> 'bags',ownerOfflineScope:()=> 'tenant',toast(){},scrollBy(){},matchMedia:()=>({matches:mobile}),
  showModal:(_t,c,f)=>{$('#dialogBody').innerHTML=c+f;$('#dialog').setAttribute('open','');},closeModal:()=>$('#dialog').removeAttribute('open'),v523FeedRead:async()=>state.products,
  api:async(path,method,body)=>{calls.push({path,method,body});return {updated:body.rates.length};}});
 try{
  Object.defineProperty(w,'innerWidth',{value:mobile?390:1440});w.eval(keys);w.eval(take('let v529FeedEditor=null','function v517RestoreSaleRows'));
  $('#view').innerHTML=w.v531RatesMarkup();w.v531BindRates();assert.equal(d.querySelectorAll('tbody input').length,0);assert.equal($('tbody tr').cells[1].textContent,'59 bags');assert.equal($('tbody tr').cells[3].textContent,'₹1,680');
  $('#v531RateEdit').click();const [a,b]=d.querySelectorAll('[data-v531-rate-input]');assert.equal(a.value,'1680');assert.equal(b.value,'');
  a.value='1700.50';a.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal($('#v531RateSave').disabled,false);
  let exits=0;assert.equal(w.v531GuardNavigation(()=>exits++),true);$('#v531Continue').click();assert.equal(a.value,'1700.50');assert.equal(exits,0);
  a.focus();if(mobile){w.DairyAIEntryKeys.press('down');assert.equal(d.activeElement,b);w.DairyAIEntryKeys.press('1');w.DairyAIEntryKeys.press('2');w.DairyAIEntryKeys.press('00');}
  else{a.dispatchEvent(new w.KeyboardEvent('keydown',{key:'ArrowDown',bubbles:true,cancelable:true}));assert.equal(d.activeElement,b);b.value='1200';b.dispatchEvent(new w.Event('input',{bubbles:true}));}
  assert.equal(b.value,'1200');assert.equal(calls.length,0);
  b.dispatchEvent(new w.KeyboardEvent('keydown',{key:'s',ctrlKey:true,bubbles:true,cancelable:true}));await tick();
  assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/feed/selling-rates');assert.equal(calls[0].method,'PUT');
  assert.deepEqual(JSON.parse(JSON.stringify(calls[0].body)),{rates:[{product_id:1,expected_price:'1680.00',selling_price:'1700.50'},{product_id:2,expected_price:'0',selling_price:'1200'}]});
  assert.equal(state.products[0].stock_quantity,'59.000');assert.equal(state.products[0].purchase_price,'1600.00');assert.equal($('tbody tr').cells[3].textContent,'₹1,700.5');
  $('#v531RateEdit').click();const input=$('[data-v531-rate-input]');input.value='';input.dispatchEvent(new w.Event('input',{bubbles:true}));assert.equal(w.v531GuardNavigation(()=>exits++),true);assert.equal($('#v531SaveLeave').disabled,true);$('#v531Discard').click();assert.equal(exits,1);assert.equal(calls.length,1);assert.equal($('tbody tr').cells[3].textContent,'₹1,700.5');
 }finally{dom.window.close();}
});
test('v531 business time is anchored to server UTC and monotonic elapsed time, not device clock',()=>{
 let monotonic=500;
 const c=vm.createContext({performance:{now:()=>monotonic},Date,Intl});
 vm.runInContext(take('let v531Clock=null;','function termFor')+take('function dairyDay(){','state.entryDay=dairyDay();'),c);
 c.v531SetClock('2026-12-29T08:29:59Z');assert.equal(c.dairyDay(),'2026-12-29');assert.equal(c.dairyShift(),'morning');monotonic+=2000;assert.equal(c.dairyShift(),'evening');
 c.v531SetClock('2026-12-29T18:29:59Z');monotonic+=2000;assert.equal(c.dairyDay(),'2026-12-30');assert.equal(c.dairyShift(),'morning');
});
