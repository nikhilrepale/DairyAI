/* v459 install first, activate from the installed app. Browser consent is required. */
(()=>{
 'use strict';
 const ui=window.DairyAIPrompt;if(!ui)return;
 let role=ui.roleFor(),installEvent=null,prompt=null,confirmed=false,shown=false,bridge=null;
 const path=location.pathname,params=new URLSearchParams(location.search);
 const activation=/\/activate$/.test(path)||path==='/onboarding/join.html'||path==='/onboarding/staff.html';
 const installed=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||window.matchMedia?.('(display-mode: fullscreen)').matches||window.matchMedia?.('(display-mode: minimal-ui)').matches||navigator.standalone===true);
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
 const linkBridge=()=>role==='farmer'||(role==='collector'&&!!bridge?.link);
 const bridgeValue=()=>linkBridge()?bridge?.link:bridge?.code;
 function codeHelp(h,text){
   const value=bridgeValue();
   h.showHelp(text+(value?(linkBridge()?'\nखाते उघडले नाही तर वैयक्तिक लिंक कॉपी करून ॲपमध्ये उघडा.':'\nॲपमध्ये कोड विचारल्यास हा कोड टाका: '+value):''));
   if(value){h.secondary.hidden=false;h.secondary.textContent=linkBridge()?'वैयक्तिक लिंक कॉपी करा':'ॲप सुरू करण्याचा कोड कॉपी करा';}
 }
 async function copyCode(h){
   const value=bridgeValue();
   if(!value){h.showHelp(manualHelp());return}
   try{await navigator.clipboard.writeText(value);codeHelp(h,(linkBridge()?'लिंक':'कोड')+' कॉपी झाला. होम स्क्रीनवरून ॲप उघडा.')}
   catch{codeHelp(h,linkBridge()?'WhatsApp मधील मूळ लिंक कॉपी करा.':'कोड लक्षात ठेवा आणि आवश्यक असल्यास ॲपमध्ये टाका.')}
 }
 function success(){
   if(!role)return;
   if(installed()){if(role==='collector'&&activation){prompt?.close();location.replace('/collector/')}return;}
   confirmed=true;write('installed');
   if(!prompt){shown=false;show({force:true,validated:true});}
   if(!prompt)return;
   prompt.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';
   prompt.detail.textContent='मोबाईलच्या होम स्क्रीनवर जा आणि '+ui.names[role]+' चिन्हावर दाबा.';
   prompt.button.hidden=role!=='collector';prompt.later.hidden=true;
   if(role==='collector')prompt.button.textContent='ॲप उघडा';
   prompt.secondary.hidden=!bridgeValue();
   codeHelp(prompt,'होम स्क्रीनवरून ॲप उघडा. '+(activation?(role==='farmer'?'तुमचे खाते उघडा.':'पहिल्यांदा PIN तयार करा.'):''));
 }
 async function tryInstall(h){
   if(installed()){h.close();if(role==='collector'&&activation)location.replace('/collector/');return}
   if(confirmed){if(role==='collector'){location.replace('/collector/');return}success();return}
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
   if(role==='collector'&&window.DairyAIActivation?.collectorInstallSuppressed?.()&&!force)return;
   if(!force&&!activation&&!params.has('install')&&read())return;
   prompt=ui.open({kind:'install',role,title:ui.names[role],detail:'ॲप होम स्क्रीनवर जोडा आणि तिथून उघडा. आधीच जोडले असल्यास तेच चिन्ह उघडा.',
     action:apple()?'इन्स्टॉल कसे करायचे?':'↓ ॲप इन्स्टॉल करा',secondary:bridgeValue()?(linkBridge()?'वैयक्तिक लिंक कॉपी करा':'ॲप सुरू करण्याचा कोड कॉपी करा'):'इन्स्टॉल होत नाही?',
     later:activation?(role==='collector'?(apple()?'होम स्क्रीनवरून ॲप उघडा':'आधीच इन्स्टॉल केले आहे? ॲप उघडा'):''): 'ब्राउझरमध्ये सुरू ठेवा',onAction:tryInstall,
     onSecondary:h=>bridgeValue()?copyCode(h):h.showHelp(manualHelp()),
     onDismiss:()=>{write('later');shown=false;prompt=null;if(activation&&role==='collector'&&!apple())location.replace('/collector/')}});
   if(prompt){shown=true;if(activation&&role!=='collector'){prompt.later.hidden=true;prompt.dialog.addEventListener('cancel',e=>e.preventDefault());}
     if(apple()||bridgeValue())codeHelp(prompt,apple()?manualHelp():'इन्स्टॉल झाल्यावर होम स्क्रीनवरून ॲप उघडा.');
     if(confirmed){prompt.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';prompt.detail.textContent='होम स्क्रीनवरून ॲप उघडा.';prompt.button.hidden=role!=='collector';if(role==='collector')prompt.button.textContent='ॲप उघडा';prompt.later.hidden=true;}}
 }
 window.DairyAIInstall=Object.freeze({installed,suppress(){shown=true;prompt?.close();prompt=null},activationReady(nextRole,data){if(!ui.names[nextRole])return;role=nextRole;bridge=data||null;roleManifest();show({validated:true,force:true})},show(){if(prompt)return;shown=false;show({validated:!activation||!!bridge,force:true})}});
 window.addEventListener('beforeinstallprompt',event=>{if(!role||installed())return;event.preventDefault();installEvent=event;if(prompt&&!confirmed){prompt.button.hidden=false;prompt.button.textContent='↓ ॲप इन्स्टॉल करा'}});
 window.addEventListener('appinstalled',success);
 if(!role||installed())return;
 if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).catch(()=>{});
 if(!activation){if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',()=>show(),{once:true});else show();}
})();
