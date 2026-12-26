'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const {MessageChannel}=require('node:worker_threads');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'../service-worker.js'),'utf8');
const {release}=require('./release_contract.js');
const shell=v=>'dairyai-shell-v'+v+'-safe-update';
const priorKeys=[-4,-3,-2,-1,0,1].map(delta=>shell(Number(release)+delta));
function fixture(votes,change=false,urls=[]){
 const events={},messages=[];let activations=0,listCalls=0;
 const clients=votes.map((vote,i)=>({id:String(i),type:'window',url:urls[i]||'https://dairy.test/farmer/',postMessage(msg,ports){
   messages.push([i,msg.type]);if(msg.type==='DAIRYAI_PREPARE_UPDATE'&&vote!==null){ports[0].postMessage({id:msg.id,ok:vote});ports[0].close();}
 }}));
 const self={location:{origin:'https://dairy.test'},addEventListener:(k,f)=>events[k]=f,
  clients:{matchAll:async()=>{listCalls++;return change&&listCalls===2?[...clients,{id:'new'}]:clients}},
  skipWaiting:async()=>{activations++;}};
 vm.runInNewContext(source,{self,MessageChannel,Date,Math,Promise,setTimeout,clearTimeout,console:{warn(){}},crypto:webcrypto,URL,Response});
 async function request(type='DAIRYAI_REQUEST_SAFE_UPDATE',source=clients[0]){
  let promise;events.message({data:{type,protocol:1},source,waitUntil:p=>promise=p});await promise;
 }
 return {request,messages,clients,get activations(){return activations}};
}
test('all live role tabs must permit update; editing tab vetoes and unfreezes safe tabs',async()=>{
 const f=fixture([true,false,true]);await f.request();assert.equal(f.activations,0);
 assert.equal(f.messages.filter(x=>x[1]==='DAIRYAI_RELEASE_UPDATE').length,3);
});
test('all safe tabs activate once; new tab during vote vetoes',async()=>{
 const all=fixture([true,true,true]);await all.request();assert.equal(all.activations,1);
 const race=fixture([true,true],true);await race.request();assert.equal(race.activations,0);
});
test('v464 guarded legacy activation works for one role tab only',async()=>{
 const f=fixture([null]);await f.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(f.activations,1);
 assert.equal(f.messages.filter(x=>x[1]==='DAIRYAI_PREPARE_UPDATE').length,0);
 const multiple=fixture([null,false]);await multiple.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(multiple.activations,0);
 const race=fixture([null],true);await race.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(race.activations,0);
});
test('legacy activation rejects non-role, unknown, activation and cross-origin sources',async()=>{
 const f=fixture([null]);
 for(const source of [null,{...f.clients[0],type:'worker'},{...f.clients[0],id:'missing'},{...f.clients[0],url:'https://dairy.test/platform-admin/'},{...f.clients[0],url:'https://evil.test/farmer/'},{...f.clients[0],url:'https://dairy.test/farmer/activate'}]){
   await f.request('DAIRYAI_ACTIVATE_UPDATE',source);assert.equal(f.activations,0);
 }
});
test('forced activation preserves all cached releases while living tabs exist',async()=>{
 const events={},deleted=[],keys=[...priorKeys,'other-app'];
 let windows=[{id:'old'}];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f,clients:{matchAll:async()=>windows}},
  caches:{keys:async()=>keys,delete:async key=>deleted.push(key)},console:{warn(){}}});
 let activation;events.activate({waitUntil:p=>activation=p});await activation;assert.deepEqual(deleted,[]);
 windows=[];events.activate({waitUntil:p=>activation=p});await activation;assert.deepEqual(deleted,[priorKeys[0]]);
});
test('prior cache cleanup only follows all live clients reporting the new release',async()=>{
 const events={},deleted=[],keys=[...priorKeys,'private-other-cache'];
 const windows=['old','new'].map(id=>({id,type:'window',url:'https://dairy.test/owner/'}));
 vm.runInNewContext(source,{self:{location:{origin:'https://dairy.test'},addEventListener:(k,f)=>events[k]=f,clients:{matchAll:async()=>windows}},
  caches:{keys:async()=>keys,delete:async key=>deleted.push(key)},console:{warn(){}},URL});
 const ready=async(source,release)=>{let work;events.message({source,data:{type:'DAIRYAI_CLIENT_READY',release},waitUntil:p=>work=p});await work;};
 await ready(windows[1],release);await ready(windows[0],'464');assert.deepEqual(deleted,[]);
 await ready(windows[0],release);assert.deepEqual(deleted,[priorKeys[0]]);
});
test('unmigrated backend refuses shell staging without touching prior caches',async()=>{
 const events={},deleted=[],puts=[];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f},console:{warn(){}},crypto:webcrypto,
  caches:{open:async()=>({put:async key=>puts.push(key)}),delete:async key=>deleted.push(key)},
  fetch:async()=>({ok:true,json:async()=>({pwa_release:release,schema_ready:false,offline_payload_versions:[1,2]})})});
 let installation;events.install({waitUntil:p=>installation=p});
 await assert.rejects(installation,/migration not yet ready/);assert.deepEqual(puts,[]);
 assert.deepEqual(deleted,[shell(release)]);
});
test('unresponsive old tab times out and releases the safe clients',async()=>{
 const f=fixture([true,null]);await f.request();assert.equal(f.activations,0);
 assert.equal(f.messages.filter(x=>x[1]==='DAIRYAI_RELEASE_UPDATE').length,2);
});
test('mixed shell bytes fail staging rather than deleting previous release caches',async()=>{
 const events={},deleted=[];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f},console:{warn(){}},crypto:webcrypto,Uint8Array,
  caches:{open:async()=>({put:async()=>{}}),delete:async key=>deleted.push(key)},
  fetch:async url=>url==='/api/version'?{ok:true,json:async()=>({pwa_release:release,schema_ready:true,shell_ready:true,offline_payload_versions:[1,2],shell_assets:{'/owner/':'wrong'}})}:new Response('wrong release')});
 let installation;events.install({waitUntil:p=>installation=p});
 await assert.rejects(installation,/Missing DairyAI asset digest|Mixed or incomplete DairyAI asset/);
 assert.deepEqual(deleted,[shell(release)]);
});

test('actual older update manager can activate the staged worker', {skip:!process.env.DAIRYAI_PREVIOUS_FRONTENDS}, async()=>{
 const previous=process.env.DAIRYAI_PREVIOUS_FRONTENDS.split(path.delimiter);
 for(const directory of previous){
   const old=fs.readFileSync(path.join(directory,'pwa-update.js'),'utf8');
   const auto=old.includes('DAIRYAI_REQUEST_SAFE_UPDATE'),f=fixture([auto?true:null]);let reloads=0,work,opened;
   const events={},settle=()=>new Promise(resolve=>setImmediate(resolve));
   const waiting={state:'installed',postMessage(msg){work=f.request(msg.type).then(async()=>{if(f.activations){reg.waiting=null;await events.controllerchange();}})}};
   const reg={waiting,update:async()=>{},addEventListener(){}};
   const sw={controller:{},register:async()=>reg,ready:Promise.resolve(reg),getRegistration:async()=>reg,addEventListener:(k,v)=>events[k]=v};
   const window={isSecureContext:true,addEventListener(){},DairyAIUpdateGuard:async()=>({home:true,blocked:false}),
    DairyAIPrompt:{roleFor:()=> 'farmer',names:{farmer:'Farmer'},busy:()=>false,open(opts){opened={opts,h:{button:{},showHelp(){},close(){}}};return opened.h;}}};
   const document={hidden:false,activeElement:null,querySelector:()=>null,getElementById:()=>null,createElement:()=>({style:{},setAttribute(){},remove(){}}),body:{append(){}},addEventListener(){}};
   vm.runInNewContext(old,{window,document,navigator:{serviceWorker:sw,onLine:true},location:{reload(){reloads++}},fetch:async()=>({ok:true,json:async()=>({pwa_release:release})}),setTimeout:()=>1,clearTimeout(){},setInterval(){},Date,Promise});
   await settle();if(!auto){assert.ok(opened,directory+' legacy prompt opened');await opened.opts.onAction(opened.h);}else{assert.equal(opened,undefined);assert.ok(work,directory+' automatic activation requested');}await work;await settle();
   assert.equal(f.activations,1,directory);assert.equal(reloads,1,directory+' reload after controllerchange');
 }
});

test('a diagnostic version tab never blocks an otherwise safe role update',async()=>{
 const f=fixture([true,null],false,['https://dairy.test/owner/','https://dairy.test/api/version']);
 await f.request();assert.equal(f.activations,1);
 assert.deepEqual(f.messages,[[0,'DAIRYAI_PREPARE_UPDATE']]);
 const old=fixture([null,null],false,['https://dairy.test/collector/','https://dairy.test/api/version']);
 await old.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(old.activations,1);
 const busy=fixture([true,false,null],false,['https://dairy.test/owner/','https://dairy.test/collector/','https://dairy.test/api/version']);
 await busy.request();assert.equal(busy.activations,0);
});

test('stalled release metadata request aborts and keeps the installed cache',async()=>{
 const events={},deleted=[];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f},console:{warn(){}},AbortController,
   setTimeout:(fn,_ms)=>setTimeout(fn,2),clearTimeout,
   caches:{open:async()=>({}),delete:async key=>deleted.push(key)},
   fetch:async(_url,{signal})=>new Promise((_resolve,reject)=>signal.addEventListener('abort',()=>reject(Error('aborted'))))});
 let installation;events.install({waitUntil:p=>installation=p});
 await assert.rejects(installation,/aborted/);assert.deepEqual(deleted,[shell(release)]);
});
