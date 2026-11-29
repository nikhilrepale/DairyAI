const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const {transliterate, wordToMarathi} = require('../ecosystem/marathi-typing.js');

assert.equal(transliterate('Nikhil Repale'), 'निखिल रेपाळे');
assert.equal(transliterate('Ganesh Patil'), 'गणेश पाटील');
assert.equal(transliterate('Shankar'), 'शंकर');
assert.equal(transliterate('Namaskar'), 'नमस्कार');
assert.equal(transliterate('Nikhil 8830481920'), 'निखिल 8830481920');
assert.equal(transliterate('शेतकरी 84'), 'शेतकरी 84');
assert.equal(wordToMarathi('Nikhil'), 'निखिल');

// Simulate browser beforeinput/keydown without third-party UI libraries.
const listeners = new Map();
let selected = 'mr';
class InputEvent { constructor(type,args){this.type=type;this.bubbles=args?.bubbles} }
const context = {
  window: {}, Event:InputEvent,
  location:{pathname:'/owner/'},
  localStorage:{getItem:()=>selected},
  document:{
    documentElement:{lang:'mr'},
    addEventListener:(name,cb)=>listeners.set(name,[...(listeners.get(name)||[]),cb]),
  },
};
vm.runInNewContext(fs.readFileSync(require.resolve('../ecosystem/marathi-typing.js'),'utf8'),context);
function field(name,type='text') {
  return {
    value:'',selectionStart:0,selectionEnd:0,disabled:false,readOnly:false,
    dataset:{},id:'',name,title:'',
    matches:()=>true,getAttribute:attr=>attr==='type'?type:null,
    setRangeText(text,start,end){this.value=this.value.slice(0,start)+text+this.value.slice(end);
      this.selectionStart=this.selectionEnd=start+text.length;},
    dispatchEvent:()=>{},
  };
}
function typeCharacter(el, ch) {
  const event={target:el,inputType:'insertText',data:ch,isComposing:false,
    prevented:false,preventDefault(){this.prevented=true;}};
  for(const cb of listeners.get('beforeinput')||[])cb(event);
  if(!event.prevented){el.setRangeText(ch,el.selectionStart,el.selectionEnd)}
}
const text=field('farmer_name');
for(const c of 'Nikhil') typeCharacter(text,c);
assert.equal(text.value,'निखिल');
typeCharacter(text,' ');
for(const c of 'Repale')typeCharacter(text,c);
assert.equal(text.value,'निखिल रेपाळे');
for(const cb of listeners.get('keydown')||[])cb({target:text,key:'Backspace',preventDefault(){},
  defaultPrevented:false,isComposing:false,ctrlKey:false,altKey:false,shiftKey:false});
assert.notEqual(text.value,'निखिल रेपाळे');
const phone=field('phone');
for(const c of 'Nick')typeCharacter(phone,c);
assert.equal(phone.value,'Nick','Phone/identifier fields must never transliterate');
const english=field('village');
selected='en';for(const c of 'Pune')typeCharacter(english,c);
assert.equal(english.value,'Pune');
selected='mr';
const pasted=field('village');
for(const cb of listeners.get('paste')||[])cb({target:pasted,clipboardData:{getData:()=> 'Ganesh Patil'},preventDefault(){}});
assert.equal(pasted.value,'गणेश पाटील');
console.log('13 Marathi typing and browser-interaction checks passed');
