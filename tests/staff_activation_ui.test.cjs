/* Exercise the current shared activation form, not the retired staff markup. */
'use strict';
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const {JSDOM}=require('jsdom');
const read=p=>fs.readFileSync(path.join(__dirname,'../frontend',p),'utf8');
(async()=>{
 const dom=new JSDOM('<main></main>',{url:'https://test.invalid/collector/activate'});
 const document=dom.window.document,window={matchMedia:()=>({matches:true})},calls=[],paths=[],stored={};
 let status=401;
 const context={document,window,URL,URLSearchParams,location:{pathname:'/collector/activate',origin:'https://test.invalid',replace:p=>paths.push(p)},history:{replaceState(){}},navigator:{},sessionStorage:{setItem:(k,v)=>stored[k]=v},localStorage:{setItem(){},removeItem(){}},setTimeout,clearTimeout,AbortController,fetch:async(path,opts)=>{
  calls.push({path,body:JSON.parse(opts.body)});
  const code=path.endsWith('/prepare')?200:status;
  return {ok:code===200,status:code,json:async()=>code===200?(path.endsWith('/prepare')?{name:'Test Collector',dairy_name:'Test Dairy'}:{access_token:'test-token',role:'COLLECTOR'}):{detail:'invalid'}};
 }};
 vm.runInNewContext(read('install-flow.js'),context);
 await window.DairyAIActivation.invitation('collector','x'.repeat(60));
 const form=document.querySelector('#d459PinForm'),pin=document.querySelector('#d459Pin'),confirm=document.querySelector('#d459Confirm'),error=form.querySelector('[role=alert]');
 assert.ok(form);assert.match(pin.pattern,/\[0-9\]\{4\}/);
 const submit=async(a,b)=>{pin.value=a;confirm.value=b;await form.onsubmit({preventDefault(){}})};
 await submit('6093','7295');assert.match(error.textContent,/जुळत नाही/);assert.equal(calls.length,1);
 await submit('6093','6093');assert.match(error.textContent,/खाते तपासता आले नाही/);
 assert.deepEqual(Object.keys(calls.at(-1).body).sort(),['confirm_pin','pin']);
 status=410;await submit('6093','6093');assert.match(error.textContent,/मुदत संपली/);
 status=200;await submit('6093','6093');assert.equal(stored['dairyai-collector-token'],'test-token');assert.deepEqual(paths,['/collector/?welcome=1']);
 dom.window.close();console.log('PASS current shared collector activation: mismatched PIN, 401, 410, success');
})().catch(err=>{console.error(err);process.exitCode=1});
