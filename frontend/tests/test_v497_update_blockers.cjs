'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const {MessageChannel}=require('node:worker_threads');
const source=fs.readFileSync(path.join(__dirname,'../service-worker.js'),'utf8');
const {release}=require('./release_contract.js');

function setup(windows){
 const events={},messages=[];let activations=0;
 const clients=windows.map(([url,vote],i)=>({id:String(i),type:'window',url:'https://dairy.test'+url,postMessage(msg,ports){
  messages.push([i,msg.type]);if(msg.type==='DAIRYAI_PREPARE_UPDATE'&&vote!==null){ports[0].postMessage({id:msg.id,ok:vote});ports[0].close();}
 }}));
 const self={location:{origin:'https://dairy.test'},addEventListener:(k,f)=>events[k]=f,clients:{matchAll:async()=>clients},skipWaiting:async()=>{activations++;}};
 vm.runInNewContext(source,{self,MessageChannel,Date,Math,Promise,setTimeout,clearTimeout,console:{warn(){}},URL});
 async function request(type='DAIRYAI_REQUEST_SAFE_UPDATE'){let work;events.message({data:{type,protocol:1},source:clients[0],waitUntil:p=>work=p});await work;}
 return {request,messages,get activations(){return activations}};
}
test('admin and onboarding tabs do not veto a safe owner and collector upgrade',async()=>{
 const f=setup([['/owner/',true],['/collector/',true],['/platform-admin/',null],['/onboarding/staff.html',null],['/farmer/activate',null],['/api/version',null]]);
 await f.request();assert.equal(f.activations,1);
 assert.deepEqual(f.messages,[[0,'DAIRYAI_PREPARE_UPDATE'],[1,'DAIRYAI_PREPARE_UPDATE']]);
});
test('real unsaved role edits still prevent an update while admin is open',async()=>{
 const f=setup([['/owner/',true],['/collector/',false],['/platform-admin/',null]]);
 await f.request();assert.equal(f.activations,0);
 assert.deepEqual(f.messages.filter(x=>x[1]==='DAIRYAI_RELEASE_UPDATE').map(x=>x[0]),[0,1]);
});
test('legacy one-role update can proceed with network-only admin tab open',async()=>{
 const f=setup([['/owner/',null],['/platform-admin/',null]]);
 await f.request('DAIRYAI_ACTIVATE_UPDATE');assert.equal(f.activations,1);
});
test('complete release stages every required asset and never removes old caches',async()=>{
 const {webcrypto,createHash}=require('node:crypto'),root=path.join(__dirname,'..'),events={},puts=[],deleted=[];
 const mapping={'/owner/':'index.html','/collector/':'ecosystem/collector.html','/farmer/':'ecosystem/farmer.html',
   '/owner/manifest.webmanifest':'manifest.json','/collector/manifest.webmanifest':'ecosystem/collector-manifest.json',
   '/farmer/manifest.webmanifest':'ecosystem/farmer-manifest.json'};
 const paths=[...source.match(/const REQUIRED_SHELL_ASSETS = \[([\s\S]*?)\];/)[1].matchAll(/"(\/[^"]+)"/g)].map(m=>m[1]);
 const files=Object.fromEntries(paths.map(url=>[url,fs.readFileSync(path.join(root,mapping[url]||url.slice(1)))]));
 const manifest=Object.fromEntries(Object.entries(files).map(([url,bytes])=>[url,createHash('sha256').update(bytes).digest('hex').slice(0,12)]));
 const self={addEventListener:(k,f)=>events[k]=f};
 vm.runInNewContext(source,{self,crypto:webcrypto,Uint8Array,URL,Response,Promise,console:{warn(){}},
   caches:{open:async()=>({put:async key=>puts.push(key)}),delete:async key=>deleted.push(key)},
   fetch:async url=>url==='/api/version'?new Response(JSON.stringify({pwa_release:release,schema_ready:true,shell_ready:true,offline_payload_versions:[1,2],shell_assets:manifest})):new Response(files[url])});
 let installation;events.install({waitUntil:p=>installation=p});await installation;
 assert.deepEqual(new Set(puts),new Set(paths));assert.deepEqual(deleted,[]);
});
