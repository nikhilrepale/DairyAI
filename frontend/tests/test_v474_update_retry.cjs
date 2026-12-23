'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const manager=fs.readFileSync(path.join(__dirname,'../pwa-update.js'),'utf8');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
test('already installing worker is observed, failed staging retries, successful install requests activation',async()=>{
 const listeners={},timers=new Map(),posted=[];let seq=0,updates=0;
 const worker={state:'installing',addEventListener:(k,f)=>listeners[k]=f,postMessage:m=>posted.push(m.type)};
 const reg={installing:worker,waiting:null,addEventListener(){},update:async()=>{updates++}};
 const sw={controller:{postMessage(){}}, register:async()=>reg,getRegistration:async()=>reg,addEventListener(){}};
 const document={hidden:false,activeElement:null,querySelector:()=>null,body:{append(){}},addEventListener(){},createElement:()=>({style:{},setAttribute(){},remove(){}})};
 const window={isSecureContext:true,DairyAIUpdateGuard:async()=>({home:true,blocked:false}),addEventListener(){}};
 vm.runInNewContext(manager,{window,document,navigator:{onLine:true,serviceWorker:sw},location:{reload(){}},
   setTimeout:(fn,ms)=>{timers.set(++seq,{fn,ms});return seq},clearTimeout:id=>timers.delete(id),setInterval(){},Date,Math,Promise});
 await settle();assert.equal(updates,1);assert.equal(typeof listeners.statechange,'function');
 worker.state='redundant';reg.installing=null;listeners.statechange();
 const retry=[...timers.entries()].find(([,timer])=>timer.ms>=10000&&timer.ms<12000);
 assert.ok(retry,'a retry is scheduled even if updatefound occurred before register resolved');
 timers.delete(retry[0]);retry[1].fn();await settle();assert.equal(updates,2);
 worker.state='installed';reg.waiting=worker;listeners.statechange();await settle();
 assert.ok(posted.includes('DAIRYAI_REQUEST_SAFE_UPDATE'));
});
test('new active worker discovered without controllerchange reloads only once local work is safe',async()=>{
 const {MessageChannel}=require('node:worker_threads');
 const {release}=require('./release_contract.js');
 let safe=false,reloads=0;
 const reg={active:{postMessage(msg,ports){if(msg.type==='DAIRYAI_ACTIVE_RELEASE'){ports[0].postMessage({release:String(Number(release)+1)});ports[0].close();}}},update:async()=>{},addEventListener(){}};
 const sw={controller:null,register:async()=>reg,getRegistration:async()=>reg,addEventListener(){}};
 const document={hidden:false,activeElement:null,querySelector:()=>null,body:{append(){}},addEventListener(){},createElement:()=>({style:{},setAttribute(){},remove(){}})};
 const window={isSecureContext:true,DairyAIUpdateGuard:async()=>({home:true,blocked:!safe}),addEventListener(){}};
 vm.runInNewContext(manager,{window,document,navigator:{onLine:true,serviceWorker:sw},location:{reload(){reloads++}},
   setTimeout:(fn,ms)=>{const timer=setTimeout(fn,ms);timer.unref();return timer},clearTimeout,setInterval(){},Date,Math,Promise,MessageChannel,fetch:async()=>({ok:true,json:async()=>({pwa_release:release})})});
 await new Promise(resolve=>setTimeout(resolve,30));assert.equal(reloads,0);
 safe=true;await window.DairyAIUpdate.check(true);
 await settle();assert.equal(reloads,1);
});
