'use strict';
// Execute the production keypad in simulated mobile and desktop DOM fixtures.
// This exercises event handling, not browser layout; browser smoke tests remain separate.
const {test}=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const src=n=>fs.readFileSync(path.join(__dirname,'../ecosystem',n),'utf8');
function fixture(mobile){
 const events={},attrs={},head={},next={},classList={add(){},remove(){}},style={setProperty(){},removeProperty(){}};
 const doc={documentElement:{classList,style},body:{append(){}},querySelector:()=>null,querySelectorAll:()=>[],addEventListener:(k,fn)=>{(events[k]??=[]).push(fn)},createElement:()=>({setAttribute(){},addEventListener(){},hidden:true,querySelector:s=>s==='strong'?head:next,getBoundingClientRect:()=>({top:530,height:300})})};
 const form={isConnected:true,parentElement:null,querySelectorAll:()=>[]};
 class E {constructor(type,opts={}){Object.assign(this,opts,{type});this.defaultPrevented=false;} preventDefault(){this.defaultPrevented=true;}stopImmediatePropagation(){}}
 const dispatch=(event,el)=>{event.target=el;for(const fn of events[event.type]||[])fn(event);return !event.defaultPrevented;};
 const field=(id,val='',type='text')=>({id,type,tagName:type==='select'?'SELECT':'INPUT',value:val,defaultValue:val,selectionStart:val.length,selectionEnd:val.length,inputMode:'decimal',isConnected:true,parentElement:form,dataset:{},matches(s){if(s.includes('input:not('))return this.tagName==='INPUT';if(s==='input')return this.tagName==='INPUT';if(s.includes('data-v513-one-decimal'))return false;if(s.includes('data-v513-field'))return true;if(s.includes('#quick'))return ['quickLitres','quickFat','quickSnf'].includes(id)&&s.includes('#'+id);return false;},closest(s){return s==='form'?form:null;},getAttribute(k){return attrs[k]||null},setAttribute(k,v){attrs[k]=v},getBoundingClientRect:()=>({top:100,bottom:145}),focus(){doc.activeElement=this;dispatch(new E('focusin'),this);},blur(){doc.activeElement=null;},setSelectionRange(a,b){this.selectionStart=a;this.selectionEnd=b;},dispatchEvent(e){return dispatch(e,this)},reportValidity(){return true;},cloneNode(){return {value:this.value,readOnly:this.readOnly,checkValidity(){return true;}};}});
 const c=vm.createContext({document:doc,matchMedia:()=>({matches:mobile}),addEventListener(){},requestAnimationFrame:()=>1,cancelAnimationFrame(){},setTimeout,Event:E,InputEvent:E,KeyboardEvent:E,scrollBy(){},getComputedStyle:()=>({overflowY:'visible'})});
 c.window=c;vm.runInContext(src('milk-decimal.js')+'\n'+src('entry-keypad.js'),c);
 return {c,doc,form,field,events,dispatch,key:(el,key)=>dispatch(new E('keydown',{key,cancelable:true}),el),E};
}
test('mobile: roll backspace resolves current value, arrows choose product, Next saves and payment defaults stay explicit',()=>{
 const f=fixture(true),roll=f.field('roll'),product=f.field('product','1','select'),qty=f.field('qty'),pay=f.field('pay','BILL','select');
 product.options=[{value:'1'},{value:'2'},{value:'3'}];pay.options=[{value:'BILL'},{value:'CASH'},{value:'UPI'}];
 let saved;f.c.DairyAIEntryKeys.bind(f.form,{fields:()=>[roll,product,qty,pay],validate:el=>el!==roll||el.value==='12',save:()=>saved=[roll.value,product.value,qty.value,pay.value]});
 roll.focus();const press=f.c.DairyAIEntryKeys.press;['1','2','3','back'].forEach(press);assert.equal(roll.value,'12');assert.equal(roll.inputMode,'none');press('next');assert.equal(f.doc.activeElement,product);
 press('down');assert.equal(product.value,'2');press('next');assert.equal(f.doc.activeElement,qty);press('2');press('next');assert.equal(f.doc.activeElement,pay);assert.equal(pay.value,'BILL');press('down');press('next');assert.deepEqual(saved,['12','2','2','CASH']);
});
test('laptop: physical Enter and arrows move through fields without the mobile keypad',()=>{
 const f=fixture(false),roll=f.field('roll','12'),product=f.field('product','1','select'),q=f.field('qty','3'),pay=f.field('pay','BILL','select');product.options=[{value:'1'},{value:'2'}];pay.options=[{value:'BILL'},{value:'CASH'},{value:'UPI'}];let saved;
 f.c.DairyAIEntryKeys.bind(f.form,{fields:()=>[roll,product,q,pay],save:()=>saved=pay.value});roll.focus();f.key(roll,'Enter');assert.equal(f.doc.activeElement,product);f.key(product,'ArrowDown');assert.equal(product.value,'2');f.key(product,'Enter');assert.equal(f.doc.activeElement,q);f.key(q,'Enter');assert.equal(f.doc.activeElement,pay);f.key(pay,'ArrowDown');f.key(pay,'ArrowDown');f.key(pay,'Enter');assert.equal(saved,'UPI');assert.equal(roll.inputMode,'decimal');
});
test('mobile: one-decimal replacement and date navigation without advancing accidentally',()=>{
 const f=fixture(true),litres=f.field('quickLitres'),fat=f.field('quickFat'),snf=f.field('quickSnf'),date=f.field('day','2026-12-26','date');
 f.c.DairyAIEntryKeys.bind(f.form,{fields:()=>[litres,fat,snf,date]});const press=f.c.DairyAIEntryKeys.press;
 litres.focus();['3','.','2','3'].forEach(press);assert.equal(litres.value,'3.3');assert.equal(f.doc.activeElement,litres);
 press('next');assert.equal(f.doc.activeElement,fat);['3','2','3'].forEach(press);assert.equal(fat.value,'3.3');press('next');assert.equal(f.doc.activeElement,snf);['8','5'].forEach(press);assert.equal(snf.value,'8.5');press('next');press('up');assert.equal(date.value,'2026-12-25');press('down');assert.equal(date.value,'2026-12-26');
});

test('collector feed register: real DOM product picker, mobile keyboard, cash receipt and reset to deduction',async()=>{
 const {JSDOM}=require('jsdom'),dom=new JSDOM('<main id="host"></main>',{runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,doc=w.document,host=doc.querySelector('#host');
 w.matchMedia=()=>({matches:true});w.scrollBy=()=>{};w.HTMLElement.prototype.scrollIntoView=function(){};
 w.eval(src('milk-decimal.js'));w.eval(src('entry-keypad.js'));w.eval(src('register-v486.js'));
 const payloads=[];
 try{
  w.DairyAIRegister486.feedRegister(host,{scope:'v513-collector-test',single:true,mode:'date',start:'2026-12-26',end:'2026-12-26',people:[{id:10,code:'12',name:'Farmer 12'},{id:11,code:'123',name:'Farmer 123'}],products:[{id:1,name:'First',unit:'BAG',price:100,active:true},{id:2,name:'Second',unit:'BAG',price:200,active:true}],notify(){},save:async row=>payloads.push({...row}),refresh:async()=>{}});
  const roll=host.querySelector('[data-field=roll]'),press=w.DairyAIEntryKeys.press;
  roll.focus();['1','2','3','back'].forEach(press);assert.equal(roll.value,'12');assert.equal(host.querySelector('.v487-roll-name').textContent,'Farmer 12');
  press('next');assert.ok(doc.activeElement.matches('[data-v513-chooser]'));press('down');const selected=host.querySelector('[data-field=product]').value;assert.ok(selected);press('next');assert.equal(doc.activeElement.dataset.field,'quantity');press('2');host.querySelector('[data-field=payment_mode]')._v513Focus();assert.equal(doc.activeElement._v513Select?.dataset.field,'payment_mode');press('down');press('next');assert.equal(doc.activeElement.dataset.field,'payment_amount');press('next');await new Promise(r=>setTimeout(r,20));
  assert.equal(payloads.length,1);assert.equal(payloads[0].person,10);assert.equal(payloads[0].payment_mode,'CASH');assert.equal(payloads[0].product,selected);assert.equal(payloads[0].quantity,'2');assert.equal(host.querySelector('[data-field=payment_mode]').value,'BILL');assert.equal(doc.activeElement.dataset.field,'roll');
 }finally{dom.window.close();}
});

test('shared farmer term register: mobile and laptop edit the same selected reading and count one changed entry',async()=>{
 const {JSDOM}=require('jsdom');
 for(const mobile of [true,false]){
  const dom=new JSDOM('<main id="host"></main>',{runScripts:'outside-only',pretendToBeVisual:true}),w=dom.window,doc=w.document,host=doc.querySelector('#host');
  w.matchMedia=()=>({matches:mobile});w.HTMLElement.prototype.scrollIntoView=function(){};w.eval(src('register-v486.js'));
  const rows=[{label:'21/12',morning:{editable:true,values:{litres:'10',fat:'3.55',snf:'8.5'}},evening:{editable:false,values:{litres:'12',fat:'3.5',snf:'8.5'}}}];let saved=0;
  try{
   w.DairyAIRegister486.grid(host,{rows,change(){},save:async()=>saved++,notify(){}});
   const input=host.querySelector('#v486GridValue'),click=k=>host.querySelector('[data-key486="'+k+'"]').click(),key=k=>input.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,bubbles:true,cancelable:true}));
   host.querySelector('[data-cell486="0:1"]').click();assert.equal(input.value,'3.55');
   (mobile?click:key)('3');(mobile?click:key)('2');(mobile?click:key)('3');assert.equal(input.value,'3.3');assert.equal(rows[0].morning.values.fat,'3.3');
   (mobile?()=>click('→'):()=>key('ArrowRight'))();(mobile?click:key)('8');(mobile?click:key)('5');
   assert.equal(input.value,'8.5');assert.match(host.querySelector('.v486-save').textContent,/\(1\)/);assert.equal(host.querySelector('[data-cell486="0:3"]').disabled,true);
   assert.equal(host.querySelector('.v486-keypad').hidden,!mobile);host.querySelector('.v486-save').click();await Promise.resolve();assert.equal(saved,1);
  }finally{dom.window.close()}
 }
});
