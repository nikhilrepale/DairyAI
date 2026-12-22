/* DairyAI safe updates: stage first, then reload only the consenting idle client. */
(()=>{
 'use strict';
 if(!('serviceWorker' in navigator)||!window.isSecureContext)return;
 const RELEASE='461'; // Keep in sync with /api/version.
 const ui=window.DairyAIPrompt;
 const role=ui?.roleFor()||'owner';
 let pending=null,available='',reloadPending=false,activating=false,lastCheck=0,registration=null,dialog=null,dismissed='',checking=false,presenting=false;
 let retryTimer=null,waitForClear=false,hadController=!!navigator.serviceWorker.controller;
 function editing(){
   const a=document.activeElement;
   return !!(a&&a.matches?.('input:not([type="button"]):not([type="submit"]),textarea,select,[contenteditable="true"]'));
 }
 async function guard(){
   try{
     const detail=window.DairyAIUpdateGuard?await window.DairyAIUpdateGuard():{home:true,blocked:false};
     return {...detail,home:detail.home&&!editing()&&!document.querySelector('dialog[open]:not(.dai-pwa-dialog)')};
   }catch{return {home:false,blocked:true};}
 }
 function status(message){
   document.getElementById('dairyai-update-status')?.remove();
   const toast=document.createElement('div');toast.id='dairyai-update-status';toast.setAttribute('role','status');
   toast.style.cssText='position:fixed;z-index:2147483647;top:12px;right:12px;max-width:340px;padding:11px 14px;border-radius:10px;background:#114d35;color:#fff;box-shadow:0 4px 18px #0004;font:14px system-ui,sans-serif';
   toast.textContent=message;document.body.append(toast);setTimeout(()=>toast.remove(),5000);
 }
 const releaseKey=()=>available||'waiting';
 const defer=()=>{if(retryTimer||(!pending&&!available&&!reloadPending))return;retryTimer=setTimeout(()=>{retryTimer=null;void present();},3000)};
 async function present(){
   if(presenting||dialog||activating||(!pending&&!reloadPending)||document.hidden||dismissed===releaseKey())return;
   if(ui?.busy()){defer();return;}
   presenting=true;
   try{
     const safe=await guard();
     if(!safe.home||(waitForClear&&safe.blocked)){defer();return;}
     waitForClear=false;
     if(!ui)return;
     dialog=ui.open({kind:'update',role,title:'नवीन अपडेट उपलब्ध',detail:ui.names[role]+' ची नवीन आवृत्ती तयार आहे.',
       action:'↓ ॲप अपडेट करा',later:'नंतर अपडेट करा',
       onAction:applyUpdate,onDismiss:()=>{dismissed=releaseKey();dialog=null;}});
     if(!dialog){defer();return;}
     if(safe.blocked){dialog.showHelp(safe.message||'अपूर्ण किंवा ऑफलाइन नोंदी आधी जतन व Sync करा.',true);dialog.button.textContent='आधी नोंदी पूर्ण करा';}
   }finally{presenting=false;}
 }
 async function applyUpdate(h){
   if(activating)return;
   activating=true;h.button.disabled=true;
   const safe=await guard();
   if(!safe.home||safe.blocked){activating=false;waitForClear=true;dialog=null;h.close();defer();return;}
   if(!navigator.onLine){activating=false;h.button.disabled=false;h.showHelp('इंटरनेट जोडून पुन्हा अपडेट करा.',true);return;}
   h.button.disabled=true;h.button.textContent='अपडेट सुरू आहे…';
   let sentActivation=false;
   try{
     const reg=registration||await navigator.serviceWorker.getRegistration('/');
     if(!reg)throw Error('No registration');
     await reg.update();
     pending=reg.waiting||pending;
     if(pending&&pending.state==='installed'){
       pending.postMessage({type:'DAIRYAI_ACTIVATE_UPDATE'});sentActivation=true;
       // If activation fails, do not leave the dialog stuck forever.
       setTimeout(()=>{if(activating){activating=false;h.button.disabled=false;h.button.textContent='↓ ॲप अपडेट करा';h.showHelp('अपडेट पूर्ण झाले नाही. पुन्हा प्रयत्न करा.',true);}},20000);
       return;
     }
     if(reg.installing){h.showHelp('नवीन आवृत्ती डाउनलोड होत आहे. थोड्या वेळाने पुन्हा अपडेट करा.');return;}
     // A different tab may already have activated the new worker.
     const finalGuard=await guard();
     if(reloadPending&&finalGuard.home&&!finalGuard.blocked){location.reload();return;}
     h.showHelp(reloadPending?'नोंदी आधी जतन करा.':'नवीन आवृत्ती अजून तयार नाही. थोड्या वेळाने पुन्हा प्रयत्न करा.',true);
   }catch{h.showHelp('अपडेट तपासता आले नाही. इंटरनेट तपासा.',true);}
   finally{if(!sentActivation){activating=false;h.button.disabled=false;h.button.textContent='↓ ॲप अपडेट करा';}}
 }
 function waiting(worker){if(!worker||!navigator.serviceWorker.controller)return;pending=worker;void present();}
 async function check(manual=false){
   if(!navigator.onLine){if(manual)status('इंटरनेट उपलब्ध नाही. ऑनलाइन झाल्यावर अपडेट तपासा.');return;}
   if(checking||(!manual&&Date.now()-lastCheck<60000))return;
   checking=true;lastCheck=Date.now();
   try{
     const reg=registration||await navigator.serviceWorker.getRegistration('/');
     if(!reg){if(manual)status('ऑफलाइन सेवा अजून सक्रिय नाही. पान पुन्हा उघडा.');return;}
     registration=reg;await reg.update();
     const response=await fetch('/api/version',{cache:'no-store'});
     if(response.ok){const deployed=await response.json();if(deployed.pwa_release&&String(deployed.pwa_release)!==RELEASE){available=String(deployed.pwa_release);if(dismissed==='waiting')dismissed=available;}}
     if(manual)dismissed='';
     if(reg.waiting)waiting(reg.waiting);
     else if(available||reloadPending)void present();
     else if(manual)status(reg.installing?'नवीन आवृत्ती डाउनलोड होत आहे…':'✓ नवीन अपडेट नाही. DairyAI v'+RELEASE+' चालू आहे.');
   }catch{if(registration?.waiting)waiting(registration.waiting);else if(manual)status('अपडेट तपासता आले नाही. इंटरनेट आणि सर्व्हर तपासा.');}
   finally{checking=false;}
 }
 const versionLabel=document.createElement('small');versionLabel.id='dairyai-version-label';versionLabel.textContent='DairyAI v'+RELEASE;
 versionLabel.style.cssText='position:fixed;top:2px;right:5px;z-index:1000;font:10px system-ui;color:#64748b;pointer-events:none';document.body.append(versionLabel);
 window.DairyAIUpdate=Object.freeze({check,version:RELEASE});
 navigator.serviceWorker.addEventListener('controllerchange',async()=>{
   if(!hadController){hadController=true;return;}
   const requested=activating;activating=false;pending=null;reloadPending=true;
   if(requested){const safe=await guard();if(safe.home&&!safe.blocked){location.reload();return;}}
   if(dialog){dialog.button.disabled=false;dialog.button.textContent='↓ ॲप अपडेट करा';}
   void present();
 });
 navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(()=>navigator.serviceWorker.ready).then(reg=>{
   registration=reg;if(reg.waiting)waiting(reg.waiting);
   reg.addEventListener('updatefound',()=>{const worker=reg.installing;if(worker)worker.addEventListener('statechange',()=>{if(worker.state==='installed'&&navigator.serviceWorker.controller)waiting(reg.waiting||worker);});});
   void check();window.addEventListener('online',()=>void check());window.addEventListener('focus',()=>void check());
   document.addEventListener('visibilitychange',()=>{if(!document.hidden){void check();void present();}});
   setInterval(()=>void check(),30*60*1000);
 }).catch(()=>{});
})();
