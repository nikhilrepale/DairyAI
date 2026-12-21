/* Role-aware first-run invitation. Installation always requires browser consent. */
(()=>{
 'use strict';
 const ui=window.DairyAIPrompt;if(!ui)return;
 let role=ui.roleFor(),installEvent=null,prompt=null,accepted=false,shown=false;
 const path=location.pathname,params=new URLSearchParams(location.search);
 const activation=/\/activate$/.test(path)||path==='/onboarding/join.html'||path==='/onboarding/staff.html';
 const originalLink=activation?location.href: '';
 // The private page uses the same role manifest (not a token-bearing start URL).
 if(activation&&role&&document.head){
   const manifest=document.createElement('link');manifest.rel='manifest';manifest.href='/'+role+'/manifest.webmanifest';document.head.append(manifest);
   const icon=document.createElement('link');icon.rel='apple-touch-icon';icon.href='/icons/'+role+'-192.png';document.head.append(icon);
 }
 const read=key=>{try{return sessionStorage.getItem(key)||''}catch{return ''}};
 const write=(key,value)=>{try{sessionStorage.setItem(key,value)}catch{}};
 const installed=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||
   window.matchMedia?.('(display-mode: fullscreen)').matches||navigator.standalone===true);
 const apple=()=>/iPhone|iPad|iPod/i.test(navigator.userAgent)||(/Macintosh/i.test(navigator.userAgent)&&navigator.maxTouchPoints>1);
 const mobile=()=>apple()||/Android/i.test(navigator.userAgent);
 const key=()=> 'dairyai-install-session-'+role;
 function manualHelp(){
   if(!window.isSecureContext)return 'ॲप इन्स्टॉल करण्यासाठी सुरक्षित HTTPS लिंक वापरा. ब्राउझरमध्येही काम सुरू ठेवता येईल.';
   if(apple())return 'Safari मध्ये उघडा.\n1. Share (↑) दाबा.\n2. Add to Home Screen निवडा.\n3. दिसल्यास Open as Web App सुरू करा आणि Add दाबा.';
   if(/Android/i.test(navigator.userAgent))return 'Chrome किंवा समर्थित ब्राउझरमध्ये लिंक उघडा.\n⋮ मेनू → Install app / Add to Home screen. WhatsApp मध्ये असल्यास बाहेरील ब्राउझरमध्ये उघडा.';
   return 'Chrome / Edge मध्ये पत्त्याजवळील Install चिन्ह किंवा ⋮ मेनू → Install app वापरा. उपलब्ध नसेल तर ब्राउझरमध्ये सुरू ठेवा.';
 }
 function target(){
   const url=new URL('/'+role+'/',location.origin);url.searchParams.set('install','1');
   const dairy=params.get('dairy_code');if(dairy)url.searchParams.set('dairy_code',dairy);
   if(String(location.hash||'').startsWith('#dairyai_account='))url.hash=location.hash;
   return url.pathname+url.search+url.hash;
 }
 async function copyInvite(h){
   // The private link is copied only on explicit user action; never saved in storage.
   if(!originalLink)return;
   try{await navigator.clipboard.writeText(originalLink);h.showHelp('वैयक्तिक लिंक कॉपी झाली. '+(role==='farmer'?'ॲप उघडून “वैयक्तिक लिंक टाका” मध्ये पेस्ट करा.':'PIN तयार करण्यासाठी हीच लिंक पुन्हा उघडा.')+'\n'+manualHelp());}
   catch{h.showHelp('WhatsApp मधील मूळ वैयक्तिक लिंक जतन करा.\n'+manualHelp());}
 }
 async function tryInstall(h){
   if(!activation&&path!=='/'+role+'/'){location.assign(target());return;}
   if(installEvent){
     const event=installEvent;installEvent=null;h.button.disabled=true;
     try{
       await event.prompt();const choice=await event.userChoice;
       if(choice?.outcome==='accepted'){
         accepted=true;write(key(),'accepted');
         if(activation){h.close();prompt=null;return;}
         h.close();prompt=null;return;
       }
     }catch{/* browser rejected / prompt no longer available */}
     finally{h.button.disabled=false;}
   }
   h.showHelp(manualHelp()+(activation?'\n'+(role==='farmer'?'खाते सुरू करण्यापूर्वी मूळ वैयक्तिक लिंक जतन करा. ॲपमधील लिंक टाका पर्याय वापरता येईल.':'PIN तयार करण्यासाठी मूळ लिंक पुन्हा उघडा.'):''));
 }
 function show({validated=false,force=false}={}){
   if(!role||installed()||shown||accepted||!document.body)return;
   // Do not obstruct a private activation until the server validates the invitation.
   if(activation&&!validated)return;
   if(!force&&!params.has('install')&&read(key()))return;
   prompt=ui.open({kind:'install',role,title:ui.names[role],
     detail:mobile()?'मुख्य स्क्रीनवरून थेट ॲप उघडा.':'संगणकावरून थेट ॲप उघडा.',
     action:apple()?'इन्स्टॉल कसे करायचे?':'↓ ॲप डाउनलोड करा',
     secondary:activation?'वैयक्तिक लिंक कॉपी करा':'इन्स्टॉल होत नाही?',
     later:activation?'खाते सुरू करा / ब्राउझरमध्ये सुरू ठेवा':'ब्राउझरमध्ये सुरू ठेवा',
     onAction:tryInstall,onSecondary:h=>activation?copyInvite(h):h.showHelp(manualHelp()),onDismiss:()=>write(key(),'later')});
   if(prompt){shown=true;if(apple())prompt.showHelp(manualHelp()+(activation?(role==='farmer'?'\nआधी वैयक्तिक लिंक कॉपी करा. मुख्य स्क्रीनवरील ॲप उघडून “वैयक्तिक लिंक टाका” निवडा.':'\nPIN तयार करण्यासाठी मूळ वैयक्तिक लिंक पुन्हा उघडा.') :''));}
 }
 window.DairyAIInstall=Object.freeze({
   activationReady(nextRole){if(!ui.names[nextRole])return;role=nextRole;show({validated:true});},
   show(){shown=false;show({validated:activation,force:true});}
 });
 window.addEventListener('beforeinstallprompt',event=>{
   if(!role||installed())return;event.preventDefault();installEvent=event;
   if(prompt)prompt.button.textContent='↓ ॲप डाउनलोड करा';
 });
 window.addEventListener('appinstalled',()=>{
   if(!role)return;accepted=true;write(key(),'accepted');
   if(role==='farmer'){try{localStorage.setItem('dairyai-farmer-installed','1')}catch{}}
   if(prompt&&!activation){prompt.close();prompt=null;}
 });
 if(!role)return;
 if(installed()){if(role==='farmer'){try{localStorage.setItem('dairyai-farmer-installed','1')}catch{}}return;}
 if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).catch(()=>{});
 if(!activation){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>show(),{once:true});else show();}
})();
