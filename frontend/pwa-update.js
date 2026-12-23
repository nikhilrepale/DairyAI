/* v467: silent updates after local durability checks. Older clients receive a
   guarded compatibility path in the worker; unsaved edits still veto. */
(()=>{
 'use strict';
 if(!('serviceWorker' in navigator)||!window.isSecureContext)return;
 const RELEASE='470'; // Keep in sync with /api/version and the shell cache.
 const sw=navigator.serviceWorker;
 let registration=null,checking=false,lastCheck=0,reloadPending=false,reloading=false;
 let lease=null,timer=null,hadController=!!sw.controller;
 // inert prevents pointer/focus interaction; capture document shortcuts too.
 for(const type of ['keydown','click','submit','beforeinput','pointerdown'])
   document.addEventListener(type,event=>{if(lease||reloading){event.preventDefault();event.stopImmediatePropagation();}},true);
 const editing=()=>!!document.activeElement?.matches?.('input:not([type="button"]):not([type="submit"]),textarea,select,[contenteditable="true"]');
 async function guard(){
   try{
     if(!window.DairyAIUpdateGuard||editing()||window.DairyAIPrompt?.busy()||
        document.querySelector('dialog[open],.farmer-modal:not([hidden]),.farmer-sheet:not([hidden])'))return false;
     const detail=await window.DairyAIUpdateGuard();
     return !!detail.home&&!detail.blocked&&!editing()&&!window.DairyAIPrompt?.busy()&&!document.querySelector('dialog[open]');
   }catch{return false;}
 }
 function release(id){
   if(!lease||lease.id!==id)return;
   clearTimeout(lease.timer);
   document.body.inert=lease.wasInert;
   lease=null;
 }
 function defer(){
   if(timer)return;
   timer=setTimeout(()=>{timer=null;void attempt();},5000);
 }
 async function reloadWhenSafe(){
   if(reloading||!reloadPending||document.hidden)return;
   if(!await guard()){defer();return;}
   // Freeze input while doing the final async local-storage check.
   const previous=document.body.inert;
   document.body.inert=true;
   if(!await guard()){document.body.inert=previous;defer();return;}
   reloading=true;location.reload();
 }
 async function attempt(){
   if(document.hidden||!navigator.onLine||reloading)return;
   if(reloadPending){await reloadWhenSafe();return;}
   if(!registration?.waiting||!sw.controller)return;
   if(!await guard()){defer();return;}
   // The waiting worker coordinates all tabs; never tell it to skipWaiting directly.
   registration.waiting?.postMessage({type:'DAIRYAI_REQUEST_SAFE_UPDATE',protocol:1});
   defer();
 }
 sw.addEventListener('message',async event=>{
   const msg=event.data||{};
   if(msg.type==='DAIRYAI_RELEASE_UPDATE'){release(msg.id);defer();return;}
   if(msg.type!=='DAIRYAI_PREPARE_UPDATE'||msg.protocol!==1||!event.ports?.[0])return;
   const reply=ok=>event.ports[0].postMessage({id:msg.id,ok});
   // Only our current waiting worker can ask to freeze the app.
   if(event.source!==registration?.waiting||lease||reloadPending||!navigator.onLine||!await guard()){reply(false);return;}
   if(lease||event.source!==registration?.waiting||reloadPending){reply(false);return;}
   const wasInert=document.body.inert;
   document.body.inert=true;
   lease={id:msg.id,wasInert,timer:setTimeout(()=>{release(msg.id);defer();},12000)};
   // Recheck after preventing new input. No update is approved on IDB failure.
   if(!await guard()||lease?.id!==msg.id){release(msg.id);reply(false);return;}
   reply(true);
 });
 sw.addEventListener('controllerchange',()=>{
   if(!hadController){hadController=true;return;} // Initial installation.
   reloadPending=true;
   if(lease){const id=lease.id;void (async()=>{if(await guard()&&lease?.id===id){reloading=true;location.reload();}else{release(id);void reloadWhenSafe();}})();}
   else void reloadWhenSafe();
 });
 function status(message){
   const toast=document.createElement('div');toast.setAttribute('role','status');
   toast.style.cssText='position:fixed;z-index:2147483647;top:12px;right:12px;max-width:340px;padding:11px 14px;border-radius:10px;background:#114d35;color:#fff;font:14px system-ui,sans-serif';
   toast.textContent=message;document.body.append(toast);setTimeout(()=>toast.remove(),4000);
 }
 async function check(manual=false){
   // Local-only acknowledgement: release old static caches after all live
   // clients have reopened on this release, never their offline records.
   try{sw.controller?.postMessage?.({type:'DAIRYAI_CLIENT_READY',release:RELEASE});}catch{}
   if(!navigator.onLine){if(manual)status('इंटरनेट उपलब्ध नाही.');return;}
   if(checking||(!manual&&Date.now()-lastCheck<60000)){void attempt();return;}
   checking=true;lastCheck=Date.now();
   try{
     const reg=registration||await sw.getRegistration('/');
     if(!reg)return;
     registration=reg;await reg.update();
     if(manual)status(reg.waiting||reg.installing||reloadPending?'नवीन आवृत्ती सुरक्षितपणे आपोआप सुरू होईल.':'DairyAI v'+RELEASE+' चालू आहे.');
   }catch{if(manual)status('अपडेट तपासता आले नाही. इंटरनेट तपासा.');}
   finally{checking=false;void attempt();}
 }
 const label=document.createElement('small');label.id='dairyai-version-label';label.textContent='DairyAI v'+RELEASE;
 label.style.cssText='position:fixed;top:2px;right:5px;z-index:1000;font:10px system-ui;color:#64748b;pointer-events:none';(document.querySelector?.('#shell .owner-heading')||document.body).append(label);
 window.DairyAIUpdate=Object.freeze({check,version:RELEASE});
 sw.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(()=>sw.ready).then(reg=>{
   registration=reg;
   reg.addEventListener('updatefound',()=>{const worker=reg.installing;worker?.addEventListener('statechange',()=>{if(worker.state==='installed')void attempt();});});
   void check();
   window.addEventListener('online',()=>{void check();void attempt();});
   window.addEventListener('focus',()=>{void check();void attempt();});
   document.addEventListener('visibilitychange',()=>{if(!document.hidden){void check();void attempt();}});
   setInterval(()=>void check(),30*60*1000);
 }).catch(()=>{});
})();
