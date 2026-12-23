'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=f=>fs.readFileSync(path.resolve(__dirname,'..',f),'utf8');
const {release}=require('./release_contract.js');
const settle=()=>new Promise(resolve=>setImmediate(resolve));
function fixture({first=false,home=true,blocked=false,staged=true}={}){
 const events={},opened=[],posted=[];let reloads=0,safe={home,blocked},active=null;
 const worker={state:'installed',postMessage(m){posted.push(m.type)}};
 const registration={waiting:!first&&staged?worker:null,update:async()=>{},addEventListener(){}};
 const sw={controller:first?null:{},ready:Promise.resolve(registration),register:async()=>registration,
  addEventListener(k,f){events[k]=f},getRegistration:async()=>registration};
 const window={isSecureContext:true,addEventListener(){},DairyAIUpdateGuard:async()=>safe,
  DairyAIPrompt:{roleFor:()=> 'owner',names:{owner:'Owner'},busy:()=>!!active,open(opts){
    const h={button:{},showHelp(msg){h.help=msg},close(){active=null}};
    opened.push({opts,h});active=h;return h;
  }}};
 const document={hidden:false,activeElement:null,querySelector:()=>null,getElementById:()=>null,
  createElement:()=>({style:{},setAttribute(){},remove(){}}),body:{append(){}},addEventListener(){}};
 vm.runInNewContext(read('pwa-update.js'),{window,document,navigator:{serviceWorker:sw,onLine:true},
  location:{reload(){reloads++}},fetch:async()=>({ok:true,json:async()=>({pwa_release:first?release:String(Number(release)+1)})}),
  setTimeout(){return 1},clearTimeout(){},setInterval(){},Date,Promise});
 return {events,opened,posted,sw,registration,worker,window,document,get reloads(){return reloads},
  setSafe(next){safe=next}};
}
test('first service worker install is not treated as a version update',async()=>{
 const f=fixture({first:true});await settle();f.sw.controller={};
 await f.events.controllerchange();await settle();
 assert.equal(f.opened.length,0);assert.equal(f.reloads,0);
});
test('automatic update is requested only when the role reports safe and worker is staged',async()=>{
 const f=fixture({home:false});await settle();assert.deepEqual(f.posted,[]);
 f.setSafe({home:true,blocked:false});await f.window.DairyAIUpdate.check(true);await settle();
 assert.ok(f.posted.includes('DAIRYAI_REQUEST_SAFE_UPDATE'));assert.equal(f.opened.length,0);
 const unstaged=fixture({staged:false});await settle();assert.deepEqual(unstaged.posted,[]);
});
test('pending writes veto silently; safe tab freezes and reloads after worker activation',async()=>{
 const f=fixture({blocked:true});await settle();
 const votes=[];const event={source:f.worker,data:{type:'DAIRYAI_PREPARE_UPDATE',protocol:1,id:'1'},ports:[{postMessage:v=>votes.push(v.ok)}]};
 await f.events.message(event);assert.deepEqual(votes,[false]);assert.equal(f.reloads,0);
 f.setSafe({home:true,blocked:false});await f.events.message(event);assert.deepEqual(votes,[false,true]);
 assert.equal(f.document.body.inert,true);
 await f.events.controllerchange();await settle();assert.equal(f.reloads,1);assert.equal(f.opened.length,0);
});
test('foreign activation during editing defers reload, then resumes without consent dialog',async()=>{
 const f=fixture({home:false});await settle();await f.events.controllerchange();await settle();
 assert.equal(f.reloads,0);assert.equal(f.opened.length,0);
 f.setSafe({home:true,blocked:false});await f.window.DairyAIUpdate.check(true);await settle();
 assert.equal(f.reloads,1);
});
test('WhatsApp action opens the validated recipient URL and supports a popup-blocked fallback',()=>{
 let target='',closed=false;
 const tab={document:{body:{}},location:{replace(url){target=url}},close(){closed=true}};
 const window={open:()=>tab};vm.runInNewContext(read('ecosystem/pwa-dialog.js'),{window});
 const share=window.DairyAIWhatsApp;
 const reserved=share.reserveShare();assert.equal(reserved,tab);assert.equal(tab.opener,null);
 assert.equal(share.launchShare(reserved,'https://wa.me/919876543210?text=Invite'),true);
 assert.equal(target,'https://wa.me/919876543210?text=Invite');
 assert.equal(share.launchShare(reserved,'https://example.org/?text=Invite'),false);
 share.cancelShare(reserved);assert.equal(closed,true);
 window.open=()=>null;assert.equal(share.reserveShare(),null);
 assert.equal(share.launchShare(null,target),false);
});
