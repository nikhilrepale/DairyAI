/* v463: installation is optional; browser consent and verified activation are separate. */
(()=>{
 'use strict';
 const ui=window.DairyAIPrompt;if(!ui)return;
 let role=ui.roleFor(),installEvent=null,prompt=null,confirmed=false,shown=false,bridge=null,continueAccount=null,swStatus='unavailable',pending=false,nativeSeen=false;
 const path=location.pathname,params=new URLSearchParams(location.search);
 const activation=/\/activate$/.test(path)||path==='/onboarding/join.html'||path==='/onboarding/staff.html';
 const ua=navigator.userAgent||'';
 const installed=()=>!!((window.matchMedia&&['standalone','fullscreen','minimal-ui'].some(mode=>window.matchMedia('(display-mode: '+mode+')').matches))||navigator.standalone===true);
 const apple=()=>/iPhone|iPad|iPod/i.test(ua)||(/Macintosh/i.test(ua)&&navigator.maxTouchPoints>1);
 const android=()=>/Android/i.test(ua);
 const mobile=()=>apple()||android();
 const browser=()=>/SamsungBrowser/i.test(ua)?'samsung':/WhatsApp|FBAN|FBAV|Instagram|; wv\)|Version\/4\.0.*Chrome/i.test(ua)?'embedded':/EdgA?\/|EdgiOS\//i.test(ua)?'edge':/Firefox\/|FxiOS\//i.test(ua)?'firefox':/Chrome\/|CriOS\//i.test(ua)?'chrome':/Safari\//i.test(ua)?'safari':'other';
 const major=regex=>{const m=ua.match(regex);return m?Math.min(999,Number(m[1])):null};
 const key=()=> 'dairyai-install-choice-v463-'+role;
 const read=()=>{try{const value=localStorage.getItem(key());if(value)return value}catch{}try{return sessionStorage.getItem(key())||''}catch{return ''}};
 const write=v=>{try{localStorage.setItem(key(),v)}catch{}try{sessionStorage.setItem(key(),v)}catch{}};
 const manualHelp=()=>!window.isSecureContext?'सुरक्षित HTTPS लिंक Chrome किंवा Safari मध्ये उघडा.':
   apple()?'Safari मध्ये Share (↑) → Add to Home Screen → Open as Web App (दिसल्यास) → Add. मग होम स्क्रीनवरून ॲप उघडा.':
   browser()==='embedded'?'WhatsApp / इतर ॲपमधील मेनू → Open in browser. Chrome किंवा फोनच्या ब्राउझरमध्ये ⋮ → Install app / Add to Home screen.':
   browser()==='samsung'?'Samsung Internet मेनू (☰) → Add page to → Home screen (दिसल्यास). किंवा Chrome मध्ये लिंक उघडा.':
   browser()==='firefox'&&android()?'Firefox मेनू (⋮) → Install / Add to Home screen (दिसल्यास).':
   mobile()?'Chrome किंवा फोनच्या ब्राउझरमध्ये ⋮ → Install app / Add to Home screen (दिसल्यास). हा पर्याय नसल्यास ब्राउझरमध्येच खाते वापरा.':
   'Chrome / Edge मध्ये Install app (दिसल्यास) निवडा. किंवा ब्राउझरमध्ये सुरू ठेवा.';
 function roleManifest(){
   if(!role||!activation)return;
   let m=document.head.querySelector('link[rel=manifest]');if(!m){m=document.createElement('link');m.rel='manifest';document.head.append(m)}m.href='/'+role+'/manifest.webmanifest';
   let icon=document.head.querySelector('link[rel=apple-touch-icon]');if(!icon){icon=document.createElement('link');icon.rel='apple-touch-icon';document.head.append(icon)}icon.href='/icons/'+role+'-192.png';
 }
 roleManifest();
 const linkBridge=()=>role==='farmer'||(role==='collector'&&bridge&&!!bridge.link);
 const bridgeValue=()=>bridge&&(linkBridge()?bridge.link:bridge.code);
 const diagnostics=()=>({role,platform:apple()?'ios':android()?'android':'desktop',browser:browser(),
   os_major:major(apple()?/(?:CPU (?:iPhone )?OS|iPhone OS) (\d+)/i:/Android (\d+)/i),
   browser_major:major(({samsung:/SamsungBrowser\/(\d+)/i,edge:/Edg(?:A|iOS)?\/(\d+)/i,firefox:/(?:Firefox|FxiOS)\/(\d+)/i,safari:/Version\/(\d+)/i})[browser()]||/(?:Chrome|CriOS)\/(\d+)/i),
   secure:!!window.isSecureContext,manifest:!!document.head.querySelector('link[rel=manifest]'),
   service_worker:swStatus,native_prompt:nativeSeen});
 const reported=new Set();
 function report(outcome){
   // At most one report per outcome in this page. No URL, invitation, identity,
   // raw UA, credentials or PIN; the endpoint performs no database work.
   if(!role||reported.has(outcome)||reported.size>=4||navigator.onLine===false)return;
   reported.add(outcome);
   try{if(typeof fetch==='function')void fetch('/api/auth/install/diagnostic',{method:'POST',credentials:'omit',cache:'no-store',referrerPolicy:'no-referrer',headers:{'Content-Type':'application/json'},body:JSON.stringify({...diagnostics(),outcome})}).catch(()=>{});}catch{}
 }
 function codeHelp(h,text){
   const value=bridgeValue();
   h.showHelp(text+(value?(linkBridge()?'\nखाते उघडले नाही तर वैयक्तिक लिंक कॉपी करून ॲपमध्ये उघडा.':'\nॲपमध्ये कोड विचारल्यास हा कोड टाका: '+value):''));
   if(value){h.secondary.hidden=false;h.secondary.textContent=linkBridge()?'वैयक्तिक लिंक कॉपी करा':'ॲप सुरू करण्याचा कोड कॉपी करा';}
 }
 async function copyText(value){
   try{if(navigator.clipboard&&navigator.clipboard.writeText){await navigator.clipboard.writeText(value);return true}}catch{}
   // Older Android and Safari may not expose the Clipboard API.
   let field;
   try{field=document.createElement('textarea');field.value=value;field.setAttribute('readonly','');field.style.cssText='position:fixed;left:0;top:0;opacity:0;';document.body.appendChild(field);field.select();field.setSelectionRange(0,value.length);return !!document.execCommand('copy');}
   catch{return false}finally{if(field&&field.parentNode)field.parentNode.removeChild(field)}
 }
 async function copyCode(h){
   const value=bridgeValue();
   if(!value){h.showHelp(manualHelp());return}
   if(await copyText(value))codeHelp(h,(linkBridge()?'लिंक':'कोड')+' कॉपी झाला. होम स्क्रीनवरून ॲप उघडा.');
   else codeHelp(h,linkBridge()?'WhatsApp मधील मूळ लिंक कॉपी करा.':'कोड लक्षात ठेवा आणि आवश्यक असल्यास ॲपमध्ये टाका.');
 }
 function closePrompt(){
   const h=prompt;prompt=null;shown=false;if(h)h.close();
 }
 function proceed(){
   write('later');report('browser_continue');closePrompt();
   if(continueAccount)void continueAccount();
 }
 function render(h){
   if(!h)return;
   h.button.disabled=false;h.button.hidden=false;h.later.hidden=false;
   h.title.textContent=ui.names[role];
   h.secondary.hidden=false;h.secondary.textContent=bridgeValue()?(linkBridge()?'वैयक्तिक लिंक कॉपी करा':'ॲप सुरू करण्याचा कोड कॉपी करा'):'इन्स्टॉल होत नाही?';
   h.later.textContent='ब्राउझरमध्ये सुरू ठेवा';
   if(confirmed){
     h.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';
     h.detail.textContent='मोबाईलच्या होम स्क्रीनवर जा आणि '+ui.names[role]+' चिन्हावर दाबा.';
     h.button.hidden=true;h.later.textContent=activation?'ब्राउझरमध्ये खाते सुरू करा':'बंद करा';
     h.secondary.hidden=!bridgeValue();codeHelp(h,'होम स्क्रीनवरून ॲप उघडा.');return;
   }
   if(pending){
     h.title.textContent='ॲप जोडले जात आहे…';h.detail.textContent='होम स्क्रीनवर चिन्ह दिसल्यावर ते उघडा.';
     h.button.hidden=true;codeHelp(h,manualHelp());return;
   }
   if(installEvent){
     h.button.textContent='↓ ॲप इन्स्टॉल करा';
     h.detail.textContent='ॲप होम स्क्रीनवर जोडा आणि तिथून उघडा.';
     if(bridgeValue())codeHelp(h,'इन्स्टॉल झाल्यावर होम स्क्रीनवरून ॲप उघडा.');
   }else{
     h.button.textContent=activation&&continueAccount?'खाते सुरू करा':'होम स्क्रीनवर कसे जोडावे?';
     h.detail.textContent=activation&&continueAccount?'इन्स्टॉल न करताही ॲप वापरता येईल.':'इन्स्टॉल न करताही ब्राउझरमध्ये ॲप वापरता येईल.';
     // The secondary action preserves the private handoff for isolated apps.
     h.later.textContent=activation&&continueAccount?'मागे':'ब्राउझरमध्ये सुरू ठेवा';
     codeHelp(h,manualHelp());
   }
 }
 function success(){
   if(!role)return;
   confirmed=true;pending=false;installEvent=null;write('installed');report('installed');
   // A delayed appinstalled event must not reopen an already-dismissed popup.
   if(prompt)render(prompt);
 }
 async function tryInstall(h){
   if(h!==prompt)return;
   if(installed()){proceed();return}
   if(confirmed||pending)return;
   if(installEvent){
     const event=installEvent;installEvent=null;h.button.disabled=true;
     try{
       await event.prompt();const choice=await event.userChoice;
       if(h!==prompt)return;
       // Accepted is consent, not confirmation; the user can always continue.
       if(choice&&choice.outcome==='accepted'){report('accepted');if(!confirmed)pending=true;render(h);return}
       report('dismissed');
     }catch{report('prompt_failed')}
     if(h===prompt)render(h);
     return;
   }
   if(activation&&continueAccount){proceed();return}
   if(!activation&&path!=='/'+role+'/'){
     const qs=new URLSearchParams();qs.set('install','1');if(params.get('dairy_code'))qs.set('dairy_code',params.get('dairy_code'));
     location.assign('/'+role+'/?'+qs.toString());return;
   }
   report('manual_help');codeHelp(h,manualHelp());
 }
 function show({validated=false,force=false}={}){
   if(!role||installed()||shown||!document.body||activation&&!validated)return;
   if(role==='collector'&&window.DairyAIActivation&&window.DairyAIActivation.collectorInstallSuppressed&&window.DairyAIActivation.collectorInstallSuppressed()&&!force)return;
   if(!force&&!activation&&!params.has('install')&&read())return;
   prompt=ui.open({kind:'install',role,title:ui.names[role],detail:'',
     action:'होम स्क्रीनवर कसे जोडावे?',secondary:'इन्स्टॉल होत नाही?',later:'ब्राउझरमध्ये सुरू ठेवा',onAction:tryInstall,
     onSecondary:h=>bridgeValue()?copyCode(h):(report('manual_help'),h.showHelp(manualHelp())),
     onDismiss:()=>{
       // When no native prompt exists, "मागे" returns to the verified card.
       // The primary account button remains available there.
       if(activation&&continueAccount&&!installEvent&&!pending&&!confirmed){write('later');closePrompt();return}
       proceed();
     }});
   if(prompt){shown=true;render(prompt)}
 }
 window.DairyAIInstall=Object.freeze({
   installed,diagnostics,copyText,
   suppress(){write('later');closePrompt();shown=true},
   activationReady(nextRole,data,onContinue){if(!ui.names[nextRole])return;role=nextRole;bridge=data||null;continueAccount=typeof onContinue==='function'?onContinue:null;roleManifest();show({validated:true,force:true})},
   show(){if(prompt||installed())return;pending=false;shown=false;show({validated:!activation||!!bridge,force:true})}
 });
 window.addEventListener('beforeinstallprompt',event=>{if(!role||installed()||confirmed)return;event.preventDefault();nativeSeen=true;installEvent=event;pending=false;if(prompt)render(prompt)});
 window.addEventListener('appinstalled',success);
 if(!role||installed())return;
 if('serviceWorker' in navigator&&window.isSecureContext){
   swStatus='registering';
   try{navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(()=>{swStatus='registered'},()=>{swStatus='failed'})}catch{swStatus='failed'}
 }
 if(!activation){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>show(),{once:true});else show();}
})();
