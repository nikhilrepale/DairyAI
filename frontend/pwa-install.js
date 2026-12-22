/* v459 install first, activate from the installed app. Browser consent is required. */
(()=>{
 'use strict';
 const ui=window.DairyAIPrompt;if(!ui)return;
 let role=ui.roleFor(),installEvent=null,prompt=null,confirmed=false,shown=false,bridge=null;
 const path=location.pathname,params=new URLSearchParams(location.search);
 const activation=/\/activate$/.test(path)||path==='/onboarding/join.html'||path==='/onboarding/staff.html';
 const installed=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||window.matchMedia?.('(display-mode: fullscreen)').matches||navigator.standalone===true);
 const apple=()=>/iPhone|iPad|iPod/i.test(navigator.userAgent)||(/Macintosh/i.test(navigator.userAgent)&&navigator.maxTouchPoints>1);
 const mobile=()=>apple()||/Android/i.test(navigator.userAgent);
 const key=()=> 'dairyai-install-session-'+role;
 const read=()=>{try{return sessionStorage.getItem(key())||''}catch{return ''}};
 const write=v=>{try{sessionStorage.setItem(key(),v)}catch{}};
 const manualHelp=()=>!window.isSecureContext?'सुरक्षित HTTPS लिंक Chrome किंवा Safari मध्ये उघडा.':
   apple()?'Safari मध्ये Share (↑) → Add to Home Screen → Open as Web App (दिसल्यास) → Add. मग होम स्क्रीनवरून ॲप उघडा.':
   mobile()?'Chrome मध्ये उघडा. ⋮ मेनू → Install app / Add to Home screen. WhatsApp मधील ब्राउझरऐवजी Chrome वापरा.':
   'Chrome / Edge मध्ये Install app निवडा.';
 function roleManifest(){
   if(!role||!activation)return;
   let m=document.head.querySelector('link[rel=manifest]');if(!m){m=document.createElement('link');m.rel='manifest';document.head.append(m)}m.href='/'+role+'/manifest.webmanifest';
   let icon=document.head.querySelector('link[rel=apple-touch-icon]');if(!icon){icon=document.createElement('link');icon.rel='apple-touch-icon';document.head.append(icon)}icon.href='/icons/'+role+'-192.png';
 }
 roleManifest();
 function codeHelp(h,text){
   h.showHelp(text+(bridge?.code?'\nॲपमध्ये कोड विचारल्यास हा कोड टाका: '+bridge.code:''));
   if(bridge?.code){h.secondary.hidden=false;h.secondary.textContent='ॲप सुरू करण्याचा कोड कॉपी करा';}
 }
 async function copyCode(h){
   if(!bridge?.code){h.showHelp(manualHelp());return}
   try{await navigator.clipboard.writeText(bridge.code);codeHelp(h,'कोड कॉपी झाला. होम स्क्रीनवरून ॲप उघडा.')}
   catch{codeHelp(h,'कोड लक्षात ठेवा आणि आवश्यक असल्यास ॲपमध्ये टाका.')}
 }
 function success(){
   if(!role||installed())return;
   confirmed=true;write('installed');
   if(!prompt){shown=false;show({force:true,validated:true});}
   if(!prompt)return;
   prompt.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';
   prompt.detail.textContent='मोबाईलच्या होम स्क्रीनवर जा आणि '+ui.names[role]+' चिन्हावर दाबा.';
   prompt.button.hidden=true;prompt.later.hidden=true;
   prompt.secondary.hidden=!bridge?.code;
   codeHelp(prompt,'होम स्क्रीनवरून ॲप उघडा. '+(activation?'पहिल्यांदा PIN तयार करा.':''));
 }
 async function tryInstall(h){
   if(installed()){h.close();return}
   if(confirmed){success();return}
   if(installEvent){
     const event=installEvent;installEvent=null;h.button.disabled=true;
     try{
       await event.prompt();const choice=await event.userChoice;
       // accepted is browser consent, not proof that the shortcut exists yet.
       if(choice?.outcome==='accepted'){
         if(!confirmed){h.title.textContent='ॲप जोडले जात आहे…';h.detail.textContent='इन्स्टॉलेशन पूर्ण झाल्यावर होम स्क्रीनवरून ॲप उघडा.';h.button.hidden=true;h.later.hidden=true;codeHelp(h,'ॲप चिन्ह दिसल्यावर त्यावर दाबा.');}
         return;
       }
     }catch{}finally{h.button.disabled=false}
   }
   if(!activation&&path!=='/'+role+'/'){
     const target=new URLSearchParams(location.search);target.set('install','1');
     // Keep the same account selector, never an invitation or secret.
     const qs=new URLSearchParams();qs.set('install','1');if(target.get('dairy_code'))qs.set('dairy_code',target.get('dairy_code'));
     location.assign('/'+role+'/?'+qs.toString());return;
   }
   codeHelp(h,manualHelp());
 }
 function show({validated=false,force=false}={}){
   if(!role||installed()||shown||!document.body||activation&&!validated)return;
   if(!force&&!activation&&!params.has('install')&&read())return;
   prompt=ui.open({kind:'install',role,title:ui.names[role],detail:'ॲप होम स्क्रीनवर जोडा आणि तिथून उघडा. आधीच जोडले असल्यास तेच चिन्ह उघडा.',
     action:apple()?'इन्स्टॉल कसे करायचे?':'↓ ॲप इन्स्टॉल करा',secondary:bridge?.code?'ॲप सुरू करण्याचा कोड कॉपी करा':'इन्स्टॉल होत नाही?',
     later:activation?'': 'ब्राउझरमध्ये सुरू ठेवा',onAction:tryInstall,
     onSecondary:h=>bridge?.code?copyCode(h):h.showHelp(manualHelp()),
     onDismiss:()=>{write('later');shown=false;prompt=null}});
   if(prompt){shown=true;if(activation){prompt.later.hidden=true;prompt.dialog.addEventListener('cancel',e=>e.preventDefault());}
     if(apple()||bridge?.code)codeHelp(prompt,apple()?manualHelp():'इन्स्टॉल झाल्यावर होम स्क्रीनवरून ॲप उघडा.');
     if(confirmed){prompt.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';prompt.detail.textContent='होम स्क्रीनवरून ॲप उघडा.';prompt.button.hidden=true;prompt.later.hidden=true;}}
 }
 window.DairyAIInstall=Object.freeze({installed,activationReady(nextRole,data){if(!ui.names[nextRole])return;role=nextRole;bridge=data||null;roleManifest();show({validated:true,force:true})},show(){if(prompt)return;shown=false;show({validated:!activation||!!bridge,force:true})}});
 window.addEventListener('beforeinstallprompt',event=>{if(!role||installed())return;event.preventDefault();installEvent=event;if(prompt&&!confirmed){prompt.button.hidden=false;prompt.button.textContent='↓ ॲप इन्स्टॉल करा'}});
 window.addEventListener('appinstalled',success);
 if(!role||installed())return;
 if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).catch(()=>{});
 if(!activation){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>show(),{once:true});else show();}
})();
