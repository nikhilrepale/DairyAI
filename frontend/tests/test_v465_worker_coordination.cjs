'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const {MessageChannel}=require('node:worker_threads');
const {webcrypto}=require('node:crypto');
const source=fs.readFileSync(path.join(__dirname,'../service-worker.js'),'utf8');
function fixture(votes,change=false){
 const events={},messages=[];let activations=0,listCalls=0;
 const clients=votes.map((vote,i)=>({id:String(i),postMessage(msg,ports){
   messages.push([i,msg.type]);if(msg.type==='DAIRYAI_PREPARE_UPDATE'&&vote!==null){ports[0].postMessage({id:msg.id,ok:vote});ports[0].close();}
 }}));
 const self={location:{origin:'https://dairy.test'},addEventListener:(k,f)=>events[k]=f,
  clients:{matchAll:async()=>{listCalls++;return change&&listCalls===2?[...clients,{id:'new'}]:clients}},
  skipWaiting:async()=>{activations++;}};
 vm.runInNewContext(source,{self,MessageChannel,Date,Math,Promise,setTimeout,clearTimeout,console:{warn(){}},crypto:webcrypto,URL,Response});
 async function request(type='DAIRYAI_REQUEST_SAFE_UPDATE'){
  let promise;events.message({data:{type,protocol:1},waitUntil:p=>promise=p});await promise;
 }
 return {request,messages,get activations(){return activations}};
}
test('all live role tabs must permit update; editing tab vetoes and unfreezes safe tabs',async()=>{
 const f=fixture([true,false,true]);await f.request();assert.equal(f.activations,0);
 assert.equal(f.messages.filter(x=>x[1]==='DAIRYAI_RELEASE_UPDATE').length,3);
});
test('all safe tabs activate once; new tab during vote vetoes',async()=>{
 const all=fixture([true,true,true]);await all.request();assert.equal(all.activations,1);
 const race=fixture([true,true],true);await race.request();assert.equal(race.activations,0);
});
test('legacy single-tab force activation is ignored',async()=>{
 const f=fixture([true]);await f.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(f.activations,0);
});
test('unmigrated backend refuses shell staging without touching prior caches',async()=>{
 const events={},deleted=[],puts=[];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f},console:{warn(){}},crypto:webcrypto,
  caches:{open:async()=>({put:async key=>puts.push(key)}),delete:async key=>deleted.push(key)},
  fetch:async()=>({ok:true,json:async()=>({pwa_release:'466',schema_ready:false,offline_payload_versions:[1,2]})})});
 let installation;events.install({waitUntil:p=>installation=p});
 await assert.rejects(installation,/migration not yet ready/);assert.deepEqual(puts,[]);
 assert.deepEqual(deleted,['dairyai-shell-v466-safe-update']);
});
test('unresponsive old tab times out and releases the safe clients',async()=>{
 const f=fixture([true,null]);await f.request();assert.equal(f.activations,0);
 assert.equal(f.messages.filter(x=>x[1]==='DAIRYAI_RELEASE_UPDATE').length,2);
});
test('mixed shell bytes fail staging rather than deleting previous release caches',async()=>{
 const events={},deleted=[];
 vm.runInNewContext(source,{self:{addEventListener:(k,f)=>events[k]=f},console:{warn(){}},crypto:webcrypto,Uint8Array,
  caches:{open:async()=>({put:async()=>{}}),delete:async key=>deleted.push(key)},
  fetch:async url=>url==='/api/version'?{ok:true,json:async()=>({pwa_release:'466',schema_ready:true,offline_payload_versions:[1,2],assets:{}})}:new Response('wrong release')});
 let installation;events.install({waitUntil:p=>installation=p});
 await assert.rejects(installation,/Mixed or incomplete DairyAI asset/);
 assert.deepEqual(deleted,['dairyai-shell-v466-safe-update']);
});
