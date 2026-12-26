/* v474: automatic release discovery, bounded retries, and safe coordinated activation. */
(()=>{
 'use strict';
 if(!('serviceWorker' in navigator)||!window.isSecureContext)return;
 const RELEASE='508'; // Keep in sync with /api/version and the shell cache.
 const sw=navigator.serviceWorker;
 let registration=null,checking=false,lastCheck=0,reloadPending=false,reloading=false,reloadChecking=false,attempting=false;
 let lease=null,timer=null,hadController=!!sw.controller;
 let retryTimer=null,retryDelay=10000;
 const observedRegs=new WeakSet(),observedWorkers=new WeakSet();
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
   if(reloading||reloadChecking||!reloadPending||document.hidden)return;
   reloadChecking=true;
   try{
     if(!await guard()){defer();return;}
     if(reloading)return;
     const previous=document.body.inert;
     document.body.inert=true;
     if(!await guard()){document.body.inert=previous;defer();return;}
     if(!reloading){reloading=true;location.reload();}
   }finally{reloadChecking=false;}
 }
 async function attempt(){
   if(document.hidden||!navigator.onLine||reloading||attempting)return;
   attempting=true;
   try{
     if(reloadPending){await reloadWhenSafe();return;}
     if(!registration?.waiting||!sw.controller)return;
     if(!await guard()){defer();return;}
     registration.waiting?.postMessage({type:'DAIRYAI_REQUEST_SAFE_UPDATE',protocol:1});
     defer();
   }finally{attempting=false;}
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
   if(lease){const id=lease.id;void (async()=>{if(await guard()&&lease?.id===id){if(!reloading){reloading=true;location.reload();}}else{release(id);void reloadWhenSafe();}})();}
   else void reloadWhenSafe();
 });
 function status(message){
   const toast=document.createElement('div');toast.setAttribute('role','status');
   toast.style.cssText='position:fixed;z-index:2147484647;top:12px;right:12px;max-width:340px;padding:11px 14px;border-radius:10px;background:#114d35;color:#fff;font:14px system-ui,sans-serif';
   toast.textContent=message;document.body.append(toast);setTimeout(()=>toast.remove(),4000);
 }
 function clearRetry(){
   if(retryTimer!==null)clearTimeout(retryTimer);
   retryTimer=null;retryDelay=10000;
 }
 function retryLater(){
   if(retryTimer!==null||reloading)return;
   const wait=retryDelay+Math.floor(Math.random()*2000);
   retryDelay=Math.min(120000,retryDelay*2);
   retryTimer=setTimeout(()=>{
     retryTimer=null;
     if(!document.hidden&&navigator.onLine)void check(false,true);
   },wait);
 }
 function watchWorker(worker){
   if(!worker||observedWorkers.has(worker))return;
   observedWorkers.add(worker);
   const changed=()=>{
     if(worker.state==='installed'){clearRetry();void attempt();defer();}
     else if(worker.state==='redundant')retryLater();
   };
   worker.addEventListener?.('statechange',changed);changed();
 }
 function observe(reg){
   if(!reg)return;
   registration=reg;
   if(!observedRegs.has(reg)){
     observedRegs.add(reg);
     reg.addEventListener?.('updatefound',()=>watchWorker(reg.installing));
   }
   // updatefound may have fired before register() resolved. Do not miss it.
   watchWorker(reg.installing);
   if(reg.waiting){clearRetry();void attempt();defer();}
 }
 async function checkActiveRelease(reg){
   // A browser may miss controllerchange (e.g. an uncontrolled tab or a
   // suspended page). Ask the installed active worker, not the backend, which
   // may already advertise a release that is still downloading.
   if(!reg?.active||typeof MessageChannel==='undefined')return;
   const worker=reg.active;
   const activeRelease=await new Promise(resolve=>{
     const channel=new MessageChannel();
     const finish=value=>{clearTimeout(deadline);channel.port1.close();resolve(value);};
     const deadline=setTimeout(()=>finish(null),2000);
     channel.port1.onmessage=event=>finish(event.data?.release);
     try{worker.postMessage({type:'DAIRYAI_ACTIVE_RELEASE'},[channel.port2]);}
     catch{finish(null);}
   });
   if(reg.active===worker&&/^\d+$/.test(String(activeRelease))&&Number(activeRelease)>Number(RELEASE)){
     reloadPending=true;void attempt();
   }
 }
 async function manualStatus(reg){
   try{
     const response=await fetch('/api/version',{cache:'no-store'});
     if(!response.ok)throw Error('version unavailable');
     const version=await response.json(),latest=String(version.pwa_release||'');
     if(latest!==RELEASE){
       if(version.schema_ready!==true||version.shell_ready===false){
         status('सर्व्हर अपडेट पूर्ण होत आहे. अॅप आपोआप अपडेट होईल.');retryLater();return;
       }
       if(reg.waiting||reloadPending){
         const safe=await guard();
         status(safe?(reg.waiting?'नवीन आवृत्ती तयार आहे. इतर DairyAI विंडोतील नोंदी जतन करा.':'नवीन आवृत्ती सुरक्षितपणे सुरू होत आहे.'):'नवीन आवृत्ती तयार आहे. नोंदी जतन करून मुख्यपृष्ठावर या.');
       }else{
         status('DairyAI v'+latest+' डाउनलोड होत आहे. अॅप आपोआप अपडेट होईल.');retryLater();
       }
     }else if(reg.waiting||reg.installing||reloadPending)status('नवीन आवृत्ती सुरक्षितपणे सुरू होत आहे.');
     else status('DairyAI v'+RELEASE+' चालू आहे.');
   }catch{status('अपडेटची माहिती मिळाली नाही. इंटरनेट तपासा.');retryLater();}
 }
 async function check(manual=false,retry=false){
   // This acknowledgement is about the static shell only, never queue deletion.
   try{sw.controller?.postMessage?.({type:'DAIRYAI_CLIENT_READY',release:RELEASE});}catch{}
   if(!navigator.onLine){if(manual)status('इंटरनेट उपलब्ध नाही.');return;}
   if(checking||(!manual&&!retry&&Date.now()-lastCheck<60000)){if(manual)status('अपडेट तपासणी सुरू आहे. थोडे थांबा.');void attempt();return;}
   if(document.hidden&&!manual)return;
   checking=true;lastCheck=Date.now();
   try{
     let reg=registration||await sw.getRegistration('/');
     if(!reg)reg=await sw.register('/service-worker.js',{scope:'/',updateViaCache:'none'});
     observe(reg);
     await reg.update();observe(reg);
     await checkActiveRelease(reg);
     if(manual)await manualStatus(reg);
   }catch{retryLater();if(manual)status('अपडेट तपासता आले नाही. आपोआप पुन्हा प्रयत्न होईल.');}
   finally{checking=false;void attempt();}
 }
 const label=document.createElement('small');label.id='dairyai-version-label';label.textContent='DairyAI v'+RELEASE;
 label.style.cssText='position:fixed;top:2px;right:5px;z-index:1000;font:10px system-ui;color:#64748b;pointer-events:none';(document.querySelector?.('#shell .owner-heading')||document.body).append(label);
 window.DairyAIUpdate=Object.freeze({check,version:RELEASE});
 // Observe registration before ready; ready may wait forever after a failed first staging.
 sw.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(reg=>{
   observe(reg);void check();
 }).catch(()=>retryLater());
 window.addEventListener('online',()=>{clearRetry();void check(false,true);void attempt();});
 window.addEventListener('focus',()=>{void check();void attempt();});
 document.addEventListener('visibilitychange',()=>{if(!document.hidden){void check();void attempt();}});
 setInterval(()=>void check(),120000+Math.floor(Math.random()*30000));
})();
