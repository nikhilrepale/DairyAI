/* DairyAI safe updates. Never silently reload unsaved/offline collector work. */
(() => {
  'use strict';
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  const RELEASE='435'; // Keep in sync with /api/version; bump each release.
  const farmer=location.pathname.startsWith('/farmer/')||location.pathname.endsWith('/farmer.html');
  const collector=location.pathname.startsWith('/collector/')||location.pathname.includes('/collector.html');
  let pending=null,activating=false,lastCheck=0,registration=null;
  function safeToReload(){
    if(!farmer&&!confirm('अपूर्ण / ऑफलाइन नोंदी आधी जतन किंवा Sync केल्या आहेत का?'))return false;
    const active=document.activeElement;
    if(active&&/^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName)&&active.value&&active.value!==active.defaultValue&&
       !confirm('सध्या भरलेली माहिती जतन झाली आहे का?'))return false;
    return true;
  }
  function banner(message,action,onClick){
    document.getElementById('dairyai-update-banner')?.remove();
    const box=document.createElement('aside');box.id='dairyai-update-banner';box.setAttribute('role','status');
    box.style.cssText='position:fixed;z-index:2147483647;bottom:calc(14px + env(safe-area-inset-bottom,0px));left:12px;right:12px;max-width:520px;margin:auto;background:#fff;color:#183629;border:2px solid #14724b;border-radius:14px;padding:14px;box-shadow:0 5px 30px #0004;font:15px system-ui,sans-serif';
    const note=document.createElement('div');note.textContent=message;
    const button=document.createElement('button');button.type='button';button.textContent=action;
    button.style.cssText='margin-top:10px;background:#14724b;color:#fff;border:0;border-radius:9px;padding:10px 18px;font:inherit;cursor:pointer';
    button.onclick=()=>onClick(button);
    const later=document.createElement('button');later.type='button';later.textContent='नंतर';
    later.style.cssText='margin-left:8px;padding:9px;background:#fff;border:1px solid #a7c8b0;border-radius:9px;font:inherit';
    later.onclick=()=>box.remove();box.append(note,button,later);document.body.append(box);
  }
  function showWaiting(worker){
    if(!worker||!navigator.serviceWorker.controller)return;
    pending=worker;
    // A worker is shared by all roles; never auto-activate over another role's work.
    banner('DairyAI ची नवीन आवृत्ती उपलब्ध आहे. अपूर्ण नोंदी आधी जतन करा.','✓ अपडेट करा',button=>{
      if(!safeToReload())return;
      activating=true;button.disabled=true;button.textContent='अपडेट सुरू आहे…';
      pending.postMessage({type:'DAIRYAI_ACTIVATE_UPDATE'});
    });
  }
  function showReload(){
    banner('सर्व्हरवर DairyAI ची नवीन आवृत्ती आहे. जतन केलेली कामे तपासून रीलोड करा.','↻ नवीन आवृत्ती उघडा',()=>{
      if(safeToReload())location.reload();
    });
  }
  function status(message){
    document.getElementById('dairyai-update-status')?.remove();
    const toast=document.createElement('div');toast.id='dairyai-update-status';toast.setAttribute('role','status');
    toast.style.cssText='position:fixed;z-index:2147483647;top:calc(12px + env(safe-area-inset-top,0px));right:12px;max-width:340px;padding:11px 14px;border-radius:10px;background:#114d35;color:#fff;box-shadow:0 4px 18px #0004;font:14px system-ui,sans-serif';
    toast.textContent=message;document.body.append(toast);setTimeout(()=>toast.remove(),5000);
  }
  async function check(manual=false){
    if(!navigator.onLine){if(manual)status('इंटरनेट उपलब्ध नाही. ऑनलाइन झाल्यावर अपडेट तपासा.');return;}
    if(!manual&&Date.now()-lastCheck<60000)return;
    lastCheck=Date.now();
    try{
      const reg=registration||await navigator.serviceWorker.getRegistration('/');
      if(!reg){if(manual)status('ऑफलाइन सेवा अजून सक्रिय नाही. पान पुन्हा उघडा.');return;}
      registration=reg;
      await reg.update();
      if(reg.waiting){showWaiting(reg.waiting);return;}
      const response=await fetch('/api/version',{cache:'no-store'});
      if(!response.ok)throw Error('Version API '+response.status);
      const deployed=await response.json();
      if(deployed.pwa_release&&String(deployed.pwa_release)!==RELEASE){showReload();return;}
      if(manual)status(reg.installing?'नवीन आवृत्ती डाउनलोड होत आहे…':`✓ नवीन अपडेट नाही. DairyAI v${RELEASE} चालू आहे.`);
    }catch(error){if(manual)status('अपडेट तपासता आले नाही. इंटरनेट आणि सर्व्हर तपासा.');}
  }
  const versionLabel=document.createElement('small');
  versionLabel.id='dairyai-version-label';
  versionLabel.textContent='DairyAI v'+RELEASE;
  versionLabel.style.cssText='position:fixed;top:2px;right:5px;z-index:1000;font:10px system-ui;color:#64748b;pointer-events:none';
  document.body.append(versionLabel);
  window.DairyAIUpdate=Object.freeze({check,version:RELEASE});
  navigator.serviceWorker.addEventListener('controllerchange',()=>{
    if(activating)location.reload();else showReload();
  });
  navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(()=>navigator.serviceWorker.ready).then(reg=>{
    registration=reg;if(reg.waiting)showWaiting(reg.waiting);
    reg.addEventListener('updatefound',()=>{
      const worker=reg.installing;if(!worker)return;
      worker.addEventListener('statechange',()=>{
        if(worker.state==='installed'&&navigator.serviceWorker.controller)showWaiting(reg.waiting||worker);
      });
    });
    void check();
    window.addEventListener('online',()=>void check(true));
    window.addEventListener('focus',()=>void check());
    document.addEventListener('visibilitychange',()=>{if(!document.hidden)void check();});
    setInterval(()=>void check(),30*60*1000);
  }).catch(()=>{});
})();
