/* v463: verified invitation activation works in the browser or installed app. */
(()=>{
 'use strict';
 const names={owner:'डेअरी मालक',collector:'दूध संकलक',farmer:'शेतकरी'};
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const standalone=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||window.matchMedia?.('(display-mode: fullscreen)').matches||window.matchMedia?.('(display-mode: minimal-ui)').matches||navigator.standalone===true);
 const loggedPath=r=>'/'+r+'/';
 const slots={owner:['dairyai_token','dairyai-v3-token'],collector:['dairyai-collector-token'],farmer:['dairyai-farmer-token']};
 let gateChecked=false,gatePromise=null,collectorInstallSuppressed=false;
 function suppressCollectorInstall(){collectorInstallSuppressed=true;window.DairyAIInstall?.suppress?.();}

 async function api(path,body,token){
   const controller=typeof AbortController==='function'?new AbortController():null;
   const timer=controller?setTimeout(()=>controller.abort(),15000):null;
   try{
     const r=await fetch(path,{method:'POST',credentials:'same-origin',cache:'no-store',headers:{'Content-Type':'application/json',...(token?{Authorization:'Bearer '+token}:{})},body:JSON.stringify(body),...(controller?{signal:controller.signal}:{})});
     const data=await r.json().catch(()=>({}));if(!r.ok)throw Object.assign(Error(typeof data.detail==='string'?data.detail:'HTTP '+r.status),{status:r.status});return data;
   }finally{if(timer!==null)clearTimeout(timer)}
 }
 function save(r,result){
   for(const key of slots[r])try{sessionStorage.setItem(key,result.access_token)}catch{}
   // The invite may be a recovery for a different account. Advance account
   // revision and scope caches; never cache PIN or handoff in browser storage.
   const user=result.user||{},dairy=result.dairy||{};
   if(r!=='farmer')window.DairyAIRememberedLogin?.remember(r,{identifier:user.phone||user.email||result.phone,
       dairy_code:dairy.dairy_code||result.dairy_code,dairy_name:dairy.name||result.dairy_name,display_name:user.name||result.name});
   if(r!=='farmer'){try{localStorage.setItem('dairyai-activity-v459-'+r,String(Date.now()));localStorage.removeItem('dairyai-locked-v459-'+r)}catch{};window.DairyAISession?.markLogin(result.access_token);}
   if(r==='farmer'){
     const revision='activation:'+Date.now()+':'+Math.random().toString(36).slice(2);
     try{sessionStorage.setItem('dairyai-farmer-auth-change',revision);localStorage.setItem('dairyai-farmer-auth-change',revision);sessionStorage.removeItem('dairyai-farmer-offline-session');localStorage.removeItem('dairyai-farmer-offline-session')}catch{}
   }
 }
 function showError(node,e){node.textContent=e.status===410?'कोड किंवा लिंकची मुदत संपली. WhatsApp मधील मूळ लिंक पुन्हा उघडा.':e.status===422?'PIN जुळत नाही किंवा खूप सोपा आहे. दुसरा PIN वापरा.':e.status===429?'खूप प्रयत्न झाले. थोड्या वेळाने प्रयत्न करा.':e.status===401?'खाते तपासता आले नाही. योग्य लिंक / PIN वापरा.':e.message||'इंटरनेट तपासून पुन्हा प्रयत्न करा.';node.hidden=false}
 function card(r,title,sub,content){return '<section class="d459-auth-card"><img src="/icons/'+r+'-192.png" width="64" height="64" alt=""><h2>'+esc(title)+'</h2>'+(sub?'<p>'+esc(sub)+'</p>':'')+content+'</section>'}
 function pinForm(host,r,info,code){
   if(r==='farmer')return;
   if(r==='collector')suppressCollectorInstall();
   else window.DairyAIInstall?.suppress?.();
   const length=r==='collector'?6:4;
   host.innerHTML=card(r,'नमस्कार, '+(info.name||names[r]),(info.dairy_name||'')+' · '+names[r],'<form id="d459PinForm"><label>नवीन PIN'+(r==='owner'?' (४ अंक)':'')+'<input id="d459Pin" type="password" inputmode="numeric" autocomplete="new-password" maxlength="'+length+'" pattern="'+(r==='collector'?'[0-9]{4}|[0-9]{6}':'[0-9]{4}')+'" required></label><label>PIN पुन्हा टाका<input id="d459Confirm" type="password" inputmode="numeric" autocomplete="new-password" maxlength="'+length+'" required></label><button type="submit">'+(r==='owner'?'PIN जतन करा व खाते उघडा':'खाते सुरू करा')+'</button><p role="alert" hidden></p></form><button type="button" class="d459-link" id="d459Other">'+(r==='collector'?'दुसरी वैयक्तिक लिंक':'दुसरी WhatsApp लिंक')+'</button>');
   const form=host.querySelector('form'),error=form.querySelector('[role=alert]'),button=form.querySelector('button'),pin=form.querySelector('#d459Pin'),confirmation=form.querySelector('#d459Confirm');
   host.querySelector('#d459Other').onclick=()=>codeForm(host,r,r==='collector'?()=>location.replace('/collector/?login=1'):undefined);
   form.onsubmit=async ev=>{ev.preventDefault();if(button.disabled)return;error.hidden=true;
     if(pin.value!==confirmation.value){showError(error,{status:422});return}
     button.disabled=true;
     try{
       const result=await api('/api/auth/install/'+r+'/activate',{...(code?{code}:{}),pin:pin.value,confirm_pin:confirmation.value});
       if(!result.access_token)throw Error('खाते सुरू झाले नाही');form.reset();save(r,result);location.replace(loggedPath(r)+'?welcome=1');
     }catch(e){if(r==='owner'&&e.status===410){ownerSetup(host,()=>location.replace('/owner/'),'ही लिंक वापरली गेली आहे किंवा तिची मुदत संपली आहे. प्रशासकाकडून नवीन लिंक मागा.');return}showError(error,e);pin.value='';confirmation.value='';pin.focus()}finally{button.disabled=false}
   };
   // Do not automatically pop the keyboard before the user can see identity.
 }
 function collectorCredentials(value){
   const typed=String(value||'').trim();
   if(/^[A-Za-z0-9 -]{12,20}$/.test(typed)&&typed.replace(/[ -]/g,'').length===12)return {code:typed};
   try{
     const link=new URL(typed),invite=new URLSearchParams(link.hash.slice(1)).get('invite')||'';
     if(link.origin===location.origin&&['/collector/activate','/onboarding/staff.html'].includes(link.pathname)&&/^[A-Za-z0-9_-]{40,150}$/.test(invite))return {invite};
   }catch{}
   throw Error('डेअरीकडून आलेली वैध WhatsApp लिंक वापरा.');
 }
 function collectorSetup(host,onBack,notice=''){
   if(window.DairyAIInstall?.installed?.()||collectorInstallSuppressed)suppressCollectorInstall();
   host.innerHTML=card('collector','खाते सुरू करा','', '<p>'+esc(notice||'पहिल्यांदा खाते सुरू करण्यासाठी डेअरीची वैयक्तिक WhatsApp लिंक वापरा.')+'</p><form id="d461CollectorSetup"><label>वैयक्तिक लिंक<input name="link" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" required maxlength="600"></label><button type="submit">खाते सुरू करा</button><p role="alert" hidden></p></form><button type="button" class="d459-link" id="d461CollectorLogin">आधीच खाते आहे? लॉगिन करा</button>');
   const form=host.querySelector('form'),button=form.querySelector('button'),error=form.querySelector('[role=alert]'),input=form.elements.link;
   host.querySelector('#d461CollectorLogin').onclick=onBack||(()=>location.replace('/collector/?login=1'));
   form.onsubmit=async e=>{e.preventDefault();if(button.disabled)return;button.disabled=true;error.hidden=true;
     try{
       const credential=collectorCredentials(input.value);
       const info=credential.invite?await api('/api/auth/install/collector/prepare',credential):await api('/api/auth/install/collector/info',credential);
       input.value='';pinForm(host,'collector',info,credential.code||null);
     }catch(e){showError(error,e)}finally{button.disabled=false}
   };
 }
 // Owners can use the same one-time invitation on a new phone, laptop or
 // installed app. The full private URL is accepted only for this origin/role.
 function ownerCredentials(value){
   const typed=String(value||'').trim();
   if(/^[A-Za-z0-9 -]{12,20}$/.test(typed)&&typed.replace(/[ -]/g,'').length===12)return {code:typed};
   try{
     const link=new URL(typed),invite=new URLSearchParams(link.hash.slice(1)).get('invite')||'';
     if(link.origin===location.origin&&['/owner/activate','/onboarding/staff.html'].includes(link.pathname)&&/^[A-Za-z0-9_-]{40,150}$/.test(invite))return {invite};
   }catch{}
   throw Error('प्रशासकाने पाठवलेली पूर्ण WhatsApp लिंक वापरा.');
 }
 function ownerSetup(host,onBack,notice=''){
   window.DairyAIInstall?.suppress?.();
   host.innerHTML=card('owner','नवीन PIN तयार करा','', '<p>'+esc(notice||'प्रशासकाने पाठवलेली वैयक्तिक WhatsApp लिंक येथे पेस्ट करा. ॲप इन्स्टॉल करण्याची गरज नाही.')+'</p><form id="d542OwnerSetup"><label>WhatsApp लिंक<input name="link" type="text" inputmode="url" autocomplete="off" autocapitalize="off" spellcheck="false" required maxlength="600"></label><button type="submit">पुढे</button><p role="alert" hidden></p></form><button type="button" class="d459-link" id="d542OwnerLogin">आधीच PIN आहे? लॉगिन करा</button>');
   const form=host.querySelector('form'),button=form.querySelector('button'),error=form.querySelector('[role=alert]'),input=form.elements.link;
   host.querySelector('#d542OwnerLogin').onclick=onBack||(()=>location.replace('/owner/'));
   form.onsubmit=async e=>{e.preventDefault();if(button.disabled)return;button.disabled=true;error.hidden=true;
     try{
       const credential=ownerCredentials(input.value);
       const info=credential.invite?await api('/api/auth/install/owner/prepare',credential):await api('/api/auth/install/owner/info',credential);
       input.value='';pinForm(host,'owner',info,credential.code||info.code||null);
     }catch(e){if(e.status===410){error.textContent='ही लिंक वापरली गेली आहे किंवा तिची मुदत संपली आहे. प्रशासकाकडून नवीन लिंक मागा.';error.hidden=false;}else showError(error,e)}finally{button.disabled=false}
   };
 }
 function codeForm(host,r,onBack){
   if(r==='farmer')return;
   if(r==='collector'){collectorSetup(host,onBack);return;}
   if(r==='owner')ownerSetup(host,onBack);
 }
 async function check(host,r,onBack){
   // Some installed Android shortcuts open with display-mode: browser. The
   // verified HttpOnly handoff, not display mode, is the security boundary.
   if((r==='owner'&&gateChecked)||navigator.onLine===false)return false;
   if(gatePromise)return gatePromise;
   gateChecked=true;
   gatePromise=(async()=>{try{
     if(r==='farmer'){await claimFarmer({});return true}
     const info=await api('/api/auth/install/'+r+'/info',{});pinForm(host,r,info,null);return true
   }catch(e){
     // The farmer caller bounds retries; a temporary claim failure is not
     // proof that the device has no verified handoff.
     if(r==='farmer'){if(!e.status||[408,425,429].includes(e.status)||e.status>=500)throw e;return false;}
     if(r!=='collector'||[404,410].includes(e.status))return false;
     // Transient network/backend failure is not proof that no handoff exists.
     suppressCollectorInstall();
     host.innerHTML=card(r,'खाते तपासत आहोत','', '<p role="alert">इंटरनेट किंवा सर्व्हर तपासा.</p><button type="button" id="d461RetrySetup">पुन्हा प्रयत्न करा</button><button type="button" class="d459-link" id="d461UseLink">वैयक्तिक लिंक वापरा</button>');
     host.querySelector('#d461RetrySetup').onclick=async()=>{if(!await check(host,r,onBack))onBack?.()};
     host.querySelector('#d461UseLink').onclick=()=>collectorSetup(host,onBack);
     return true;
   }})();
   try{return await gatePromise}finally{gatePromise=null}
 }
 async function claimFarmer(body){
   // Serialize with app refresh/logout so a new claim cannot be revoked by a
   // previous tab's in-flight logout.
   const run=async()=>{
     const result=await api('/api/auth/install/farmer/claim',body);
     if(!result.access_token||result.role!=='FARMER')throw Error('खाते सुरू झाले नाही');
     save('farmer',result);location.replace('/farmer/?welcome=1');
   };
   return navigator.locks?.request?navigator.locks.request('dairyai-farmer-refresh',run):run();
 }
 async function farmerInvitation(main,invite){
   main.innerHTML=card('farmer','माझी डेअरी','', '<p>खाते उघडत आहोत…</p>');
   try{
     if(standalone()){await claimFarmer({invite});return}
     const data=await api('/api/auth/install/farmer/prepare',{invite});
     const link=location.origin+'/farmer/activate?invite=1#invite='+encodeURIComponent(invite);
     main.innerHTML=card('farmer','माझी डेअरी',data.dairy_name+' · '+data.name,
       '<button id="d463Continue" type="button">खाते सुरू करा</button><button class="d459-link" id="d459Install" type="button">होम स्क्रीनवर ॲप जोडा</button><button type="button" class="d459-link" id="d459Copy">वैयक्तिक लिंक कॉपी करा</button><p role="status" id="d459CopyStatus"></p><p role="alert" hidden></p>');
     const button=main.querySelector('#d463Continue'),error=main.querySelector('[role=alert]');
     const proceed=async()=>{
       if(button.disabled)return;button.disabled=true;error.hidden=true;
       window.DairyAIInstall?.suppress?.();
       try{await claimFarmer({invite})}
       catch(e){if(e.status===410){location.replace('/farmer/');return}
         error.textContent=[401,403,404].includes(e.status)?'या फोनवर अ‍ॅप सुरू करण्यासाठी डेअरीशी संपर्क साधा.':'खाते सुरू झाले नाही. इंटरनेट तपासून पुन्हा प्रयत्न करा.';error.hidden=false;}
       finally{button.disabled=false;}
     };
     button.onclick=proceed;
     main.querySelector('#d459Install').onclick=()=>window.DairyAIInstall?.show();
     main.querySelector('#d459Copy').onclick=async()=>{const copied=await window.DairyAIInstall?.copyText?.(link);main.querySelector('#d459CopyStatus').textContent=copied?'लिंक कॉपी झाली.':'WhatsApp मधील मूळ लिंक कॉपी करा.'};
     window.DairyAIInstall?.activationReady('farmer',{...data,link},proceed);
   }catch(e){
     // Saved home-screen shortcuts may retain the already-consumed invite URL.
     // Restore the existing verified device session from the canonical home.
     if(e.status===410){location.replace('/farmer/');return;}
     main.innerHTML=card('farmer','खाते उघडता आले नाही','', '<p role="alert"></p><button type="button" id="d459Retry">पुन्हा प्रयत्न करा</button><a class="d459-link" href="/farmer/">माझी डेअरी उघडा</a>');
     main.querySelector('[role=alert]').textContent=[401,403,410].includes(e.status)?'या फोनवर अ‍ॅप सुरू करण्यासाठी डेअरीशी संपर्क साधा.':'इंटरनेट तपासून पुन्हा प्रयत्न करा.';
     main.querySelector('#d459Retry').onclick=()=>farmerInvitation(main,invite);
   }
 }
 async function invitation(r,invite){
   const main=document.querySelector('main')||document.body;
   if(r==='farmer')return farmerInvitation(main,invite);
   if(r==='owner')window.DairyAIInstall?.suppress?.();
   main.innerHTML=card(r,r==='owner'?'नवीन PIN तयार करा':'ॲप इन्स्टॉल करा',names[r],'<p>खासगी लिंक तपासत आहोत…</p><p role="alert" hidden></p>');
   try{
     const data=await api('/api/auth/install/'+r+'/prepare',{invite});
     // Owner setup/reset is browser-first. Keep the private fragment until
     // successful submission so reload can recover a fresh verified handoff.
     if(r==='owner'){pinForm(main,r,data,data.code||null);return}
     // Clear bearer-like invitation from visible history after preparation.
     if(standalone()){history.replaceState(null,'',location.pathname);pinForm(main,r,data,null);return}
     const collector=r==='collector';
     const link=collector?location.origin+'/collector/activate?invite=1#invite='+encodeURIComponent(invite):null;
     main.innerHTML=card(r,'ॲप सुरू करा',data.dairy_name+' · '+data.name,
       '<button id="d463Continue" type="button">खाते सुरू करा</button><button class="d459-link" id="d459Install" type="button">होम स्क्रीनवर ॲप जोडा</button>'+
       (collector?'':'<p>वेगळ्या ब्राउझरमध्ये ॲप उघडल्यास हा कोड वापरा.</p><div class="d459-code">'+esc(data.code)+'</div>')+
       '<button type="button" class="d459-link" id="d459Copy">'+(collector?'वैयक्तिक लिंक कॉपी करा':'कोड कॉपी करा')+'</button><p role="status" id="d459CopyStatus"></p>');
     const proceed=()=>{
       window.DairyAIInstall?.suppress?.();
       // The verified handoff code also works when the browser blocks cookies.
       // Staff must still set and confirm their PIN before account activation.
       pinForm(main,r,data,data.code||null);
     };
     main.querySelector('#d463Continue').onclick=proceed;
     main.querySelector('#d459Install').onclick=()=>window.DairyAIInstall?.show();
     main.querySelector('#d459Copy').onclick=async()=>{const copied=await window.DairyAIInstall?.copyText?.(collector?link:data.code);main.querySelector('#d459CopyStatus').textContent=copied?'कॉपी झाले.':collector?'WhatsApp मधील मूळ लिंक कॉपी करा.':'वरील कोड लक्षात ठेवा.'};
     window.DairyAIInstall?.activationReady(r,{...data,...(collector?{link}:{})},proceed);
   }catch(e){
     if(r==='owner'&&[401,403,404,410,422].includes(e.status)){
       ownerSetup(main,()=>location.replace('/owner/'),'ही लिंक अपूर्ण, वापरलेली किंवा कालबाह्य आहे. पूर्ण WhatsApp लिंक वापरा किंवा प्रशासकाकडून नवीन लिंक मागा.');return
     }
     // Older OS shortcuts may reopen the original activation URL on every launch.
     if(e.status===410){location.replace(loggedPath(r));return}
     main.innerHTML=card(r,'लिंक तपासा',names[r],'<p role="alert"></p><button type="button" id="d459Retry">पुन्हा प्रयत्न करा</button>');showError(main.querySelector('[role=alert]'),e);main.querySelector('#d459Retry').onclick=()=>invitation(r,invite);
   }
 }
 // Authentication succeeded; this is a configuration hold, not a bad PIN.
 function isPendingBilling(error){return error?.status===409&&String(error.message||'').includes('Dairy setup is pending');}
 function pendingBilling(host,r,retry,signout){
   host.innerHTML=card(r,'खाते सुरू झाले आहे','', '<p>डेअरीचे दरपत्रक व बिलिंग सेटअप मंजूर झाल्यावर नोंदी सुरू करता येतील. नवीन PIN किंवा निमंत्रण आवश्यक नाही.</p><button type="button" id="d526SetupRetry">पुन्हा तपासा</button><button type="button" id="d526SetupLogout" class="outline">बाहेर पडा</button>');
   const b=host.querySelector('#d526SetupRetry');b.onclick=async()=>{if(b.disabled)return;b.disabled=true;try{await retry();}finally{if(b.isConnected)b.disabled=false;}};
   host.querySelector('#d526SetupLogout').onclick=signout;
 }
 window.DairyAIActivation=Object.freeze({isPendingBilling,pendingBilling,standalone,check,codeForm,ownerSetup,pinForm,invitation,api,save,suppressCollectorInstall,collectorInstallSuppressed:()=>collectorInstallSuppressed});
})();
