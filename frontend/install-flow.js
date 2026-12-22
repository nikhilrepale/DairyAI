/* Common invitation-to-installed-PIN workflow for all three role apps. */
(()=>{
 'use strict';
 const names={owner:'डेअरी मालक',collector:'दूध संकलक',farmer:'शेतकरी'};
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const standalone=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||window.matchMedia?.('(display-mode: fullscreen)').matches||navigator.standalone===true);
 const loggedPath=r=>'/'+r+'/';
 const slots={owner:['dairyai_token','dairyai-v3-token'],collector:['dairyai-collector-token'],farmer:['dairyai-farmer-token']};
 let gateChecked=false,gatePromise=null;
 async function api(path,body,token){
   const r=await fetch(path,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},body:JSON.stringify(body),signal:globalThis.AbortSignal?.timeout?.(15000)});
   const data=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(typeof data.detail==='string'?data.detail:'HTTP '+r.status),{status:r.status});return data;
 }
 function save(r,result){
   for(const key of slots[r])try{sessionStorage.setItem(key,result.access_token)}catch{}
   // The invite may be a recovery for a different account. Advance account
   // revision and scope caches; never cache PIN or handoff in browser storage.
   const user=result.user||{},dairy=result.dairy||{};
   window.DairyAIRememberedLogin?.remember(r,{identifier:user.phone||user.email||result.phone,
       dairy_code:dairy.dairy_code||result.dairy_code,dairy_name:dairy.name||result.dairy_name,display_name:user.name||result.name});
   try{localStorage.setItem('dairyai-activity-v459-'+r,String(Date.now()));localStorage.removeItem('dairyai-locked-v459-'+r)}catch{};window.DairyAISession?.markLogin(result.access_token);
   if(r==='farmer'){
     const revision='activation:'+Date.now()+':'+Math.random().toString(36).slice(2);
     try{sessionStorage.setItem('dairyai-farmer-auth-change',revision);localStorage.setItem('dairyai-farmer-auth-change',revision);sessionStorage.removeItem('dairyai-farmer-offline-session');localStorage.removeItem('dairyai-farmer-offline-session')}catch{}
   }
 }
 function showError(node,e){node.textContent=e.status===410?'कोड किंवा लिंकची मुदत संपली. WhatsApp मधील मूळ लिंक पुन्हा उघडा.':e.status===422?'PIN जुळत नाही किंवा खूप सोपा आहे. दुसरा PIN वापरा.':e.status===429?'खूप प्रयत्न झाले. थोड्या वेळाने प्रयत्न करा.':e.status===401?'खाते तपासता आले नाही. योग्य लिंक / PIN वापरा.':e.message||'इंटरनेट तपासून पुन्हा प्रयत्न करा.';node.hidden=false}
 function card(r,title,sub,content){return '<section class="d459-auth-card"><img src="/icons/'+r+'-192.png" width="64" height="64" alt=""><h2>'+esc(title)+'</h2>'+(sub?'<p>'+esc(sub)+'</p>':'')+content+'</section>'}
 function pinForm(host,r,info,code,existingToken=null){
   const length=r==='collector'?6:4;
   host.innerHTML=card(r,'नमस्कार, '+(info.name||names[r]),(info.dairy_name||'')+' · '+names[r],'<form id="d459PinForm"><label>नवीन PIN<input id="d459Pin" type="password" inputmode="numeric" autocomplete="new-password" maxlength="'+length+'" pattern="'+(r==='collector'?'[0-9]{4}|[0-9]{6}':'[0-9]{4}')+'" required></label><label>PIN पुन्हा टाका<input id="d459Confirm" type="password" inputmode="numeric" autocomplete="new-password" maxlength="'+length+'" required></label><button type="submit">खाते सुरू करा</button><p role="alert" hidden></p></form><button type="button" class="d459-link" id="d459Other">दुसरे खाते / कोड</button>');
   const form=host.querySelector('form'),error=form.querySelector('[role=alert]'),button=form.querySelector('button'),pin=form.querySelector('#d459Pin'),confirmation=form.querySelector('#d459Confirm');
   host.querySelector('#d459Other').onclick=()=>codeForm(host,r);
   form.onsubmit=async ev=>{ev.preventDefault();if(button.disabled)return;error.hidden=true;
     if(pin.value!==confirmation.value){showError(error,{status:422});return}
     button.disabled=true;
     try{
       // Notification permission is only requested on this explicit activation
       // gesture; never block enrollment if the user declines.
       if(r==='farmer'&&window.isSecureContext&&window.Notification?.permission==='default')try{void Notification.requestPermission().catch(()=>{})}catch{}
       const result=await api('/api/auth/install/'+r+(existingToken?'/enroll-pin':'/activate'),{...(code?{code}:{}),pin:pin.value,confirm_pin:confirmation.value},existingToken);
       if(!result.access_token)throw Error('खाते सुरू झाले नाही');form.reset();save(r,result);location.replace(loggedPath(r)+'?welcome=1');
     }catch(e){showError(error,e);pin.value='';confirmation.value='';pin.focus()}finally{button.disabled=false}
   };
   // Do not automatically pop the keyboard before the user can see identity.
 }
 function codeForm(host,r,onBack){
   host.innerHTML=card(r,'खाते सुरू करा',names[r],'<p>WhatsApp लिंकवरील ॲप सुरू करण्याचा कोड टाका.</p><form><label>ॲप सुरू करण्याचा कोड<input name="code" maxlength="20" autocapitalize="characters" autocomplete="off" required></label><button>पुढे</button><p role="alert" hidden></p></form>'+(onBack?'<button class="d459-link" type="button" id="d459Back">मागे · PIN टाका</button>':''));
   const form=host.querySelector('form'),button=form.querySelector('button'),error=form.querySelector('[role=alert]');
   if(onBack)host.querySelector('#d459Back').onclick=onBack;
   form.onsubmit=async e=>{e.preventDefault();if(button.disabled)return;button.disabled=true;error.hidden=true;const code=form.elements.code.value.trim();
     try{const info=await api('/api/auth/install/'+r+'/info',{code});pinForm(host,r,info,code)}catch(e){showError(error,e)}finally{button.disabled=false}};
 }
 async function check(host,r,onBack){
   if(!standalone()||gateChecked||navigator.onLine===false)return false;
   if(gatePromise)return gatePromise;
   gateChecked=true;
   gatePromise=(async()=>{try{const info=await api('/api/auth/install/'+r+'/info',{});pinForm(host,r,info,null);return true}catch(e){return false}})();
   try{return await gatePromise}finally{gatePromise=null}
 }
 async function invitation(r,invite){
   const main=document.querySelector('main')||document.body;
   main.innerHTML=card(r,'ॲप इन्स्टॉल करा',names[r],'<p>खासगी लिंक तपासत आहोत…</p><p role="alert" hidden></p>');
   try{
     const data=await api('/api/auth/install/'+r+'/prepare',{invite});
     // Clear bearer-like invitation from visible history after preparation.
     if(standalone()){history.replaceState(null,'',location.pathname);pinForm(main,r,data,null);return}
     main.innerHTML=card(r,'ॲप मोबाईलमध्ये इन्स्टॉल करा',data.dairy_name+' · '+data.name,
       '<button id="d459Install" type="button">↓ ॲप इन्स्टॉल करा</button><p>होम स्क्रीनवरून ॲप उघडा. आधी इन्स्टॉल केले असल्यास तेच ॲप उघडा. कोड विचारल्यास हा कोड टाका.</p><div class="d459-code">'+esc(data.code)+'</div><button type="button" class="d459-link" id="d459Copy">कोड कॉपी करा</button><p role="status" id="d459CopyStatus"></p>');
     main.querySelector('#d459Install').onclick=()=>window.DairyAIInstall?.show();
     main.querySelector('#d459Copy').onclick=async()=>{try{await navigator.clipboard.writeText(data.code);main.querySelector('#d459CopyStatus').textContent='कोड कॉपी झाला.'}catch{main.querySelector('#d459CopyStatus').textContent='वरील कोड लक्षात ठेवा.'}};
     window.DairyAIInstall?.activationReady(r,data);
   }catch(e){
     main.innerHTML=card(r,'लिंक तपासा',names[r],'<p role="alert"></p><button type="button" id="d459Retry">पुन्हा प्रयत्न करा</button>');showError(main.querySelector('[role=alert]'),e);main.querySelector('#d459Retry').onclick=()=>invitation(r,invite);
   }
 }
 window.DairyAIActivation=Object.freeze({standalone,check,codeForm,pinForm,invitation,api,save});
})();
