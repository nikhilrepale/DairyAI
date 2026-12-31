/* v543: installation is offered independently of activation and login. */
(()=>{
 'use strict';
 const ui=window.DairyAIPrompt;if(!ui)return;
 let role=ui.roleFor(),installEvent=null,prompt=null,confirmed=false,shown=false,bridge=null,continueAccount=null,swStatus='unavailable',pending=false,nativeSeen=false;
 const path=location.pathname,params=new URLSearchParams(location.search);
 const activation=/\/activate$/.test(path)||path==='/onboarding/join.html'||path==='/onboarding/staff.html';
 const ua=navigator.userAgent||'';
 let paused=!!(role==='collector'&&window.DairyAIActivation?.collectorInstallSuppressed?.()),accountReady=false,askedThisPage=false;
 const installed=()=>confirmed||!!((window.matchMedia&&['standalone','fullscreen','minimal-ui'].some(mode=>window.matchMedia('(display-mode: '+mode+')').matches))||navigator.standalone===true);
 const apple=()=>/iPhone|iPad|iPod/i.test(ua)||(/Macintosh/i.test(ua)&&navigator.maxTouchPoints>1);
 const android=()=>/Android/i.test(ua);
 const mobile=()=>apple()||android();
 const browser=()=>/SamsungBrowser/i.test(ua)?'samsung':/WhatsApp|FBAN|FBAV|Instagram|; wv\)|Version\/4\.0.*Chrome/i.test(ua)?'embedded':/EdgA?\/|EdgiOS\//i.test(ua)?'edge':/Firefox\/|FxiOS\//i.test(ua)?'firefox':/Chrome\/|CriOS\//i.test(ua)?'chrome':/Safari\//i.test(ua)?'safari':'other';
 const major=regex=>{const m=ua.match(regex);return m?Math.min(999,Number(m[1])):null};
 // v542 used "later" for internal PIN/setup suppression too. Ask once again
 // after upgrade; only an actual user's choice is persisted with this key.
 const key=()=> 'dairyai-install-choice-v543-'+role;
 const read=()=>{try{const value=localStorage.getItem(key());if(value)return value}catch{}try{return sessionStorage.getItem(key())||''}catch{return ''}};
 const write=v=>{try{localStorage.setItem(key(),v)}catch{}try{sessionStorage.setItem(key(),v)}catch{}};
 const manualHelp=()=>!window.isSecureContext?'सुरक्षित HTTPS लिंक Chrome किंवा Safari मध्ये उघडा.':
   apple()?'Safari मध्ये Share (↑) → Add to Home Screen → Open as Web App (दिसल्यास) → Add. मग होम स्क्रीनवरून ॲप उघडा.':
   browser()==='embedded'?'WhatsApp / इतर ॲपमधील मेनू → Open in browser. Chrome किंवा फोनच्या ब्राउझरमध्ये ⋮ → Install app / Add to Home screen.':
   browser()==='samsung'?'Samsung Internet मेनू (☰) → Add page to → Home screen (दिसल्यास). किंवा Chrome मध्ये लिंक उघडा.':
   browser()==='firefox'&&android()?'Firefox मेनू (⋮) → Install / Add to Home screen (दिसल्यास).':
   mobile()?'Chrome किंवा फोनच्या ब्राउझरमध्ये ⋮ → Install app / Add to Home screen (दिसल्यास). हा पर्याय नसल्यास ब्राउझरमध्येच खाते वापरा.':
   browser()==='safari'?'Mac Safari मध्ये File → Add to Dock निवडा. नंतर Dock मधील ॲप उघडा.':
   'Chrome / Edge मध्ये address bar मधील Install चिन्ह किंवा ⋮ / … मेनूमधील Install app / Install this site as an app निवडा. नंतर Start / Applications मधून ॲप उघडा.';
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
   if(!confirmed)write('later');report('browser_continue');closePrompt();
   if(continueAccount)void continueAccount();
 }
 function render(h){
   if(!h)return;
   h.button.disabled=false;h.button.hidden=false;h.later.hidden=false;
   h.title.textContent=ui.names[role];
   h.secondary.hidden=false;h.secondary.textContent=bridgeValue()?(linkBridge()?'वैयक्तिक लिंक कॉपी करा':'ॲप सुरू करण्याचा कोड कॉपी करा'):'इन्स्टॉल होत नाही?';
   h.later.textContent=confirmed?'बंद करा':'ब्राउझरमध्ये सुरू ठेवा';
   if(confirmed){
     h.title.textContent='ॲप यशस्वीपणे इन्स्टॉल झाले!';
     h.detail.textContent=mobile()?'होम स्क्रीनवर '+ui.names[role]+' चिन्हावर दाबा.':'Start मेनू / Applications मधून '+ui.names[role]+' उघडा.';
     h.button.hidden=true;h.later.textContent=activation?'ब्राउझरमध्ये खाते सुरू करा':'बंद करा';
     h.secondary.hidden=!bridgeValue();if(bridgeValue())codeHelp(h,mobile()?'होम स्क्रीनवरून ॲप उघडा.':'इन्स्टॉल केलेले ॲप उघडा.');else if(h.help&&typeof h.help==='object')h.help.hidden=true;return;
   }
   if(pending){
     h.title.textContent='ॲप जोडले जात आहे…';h.detail.textContent=mobile()?'होम स्क्रीनवर चिन्ह दिसल्यावर ते उघडा.':'इन्स्टॉलेशन पूर्ण झाल्यावर Start / Applications मधून ॲप उघडा.';
     h.button.hidden=true;codeHelp(h,manualHelp());return;
   }
   if(installEvent){
     h.button.textContent='↓ ॲप इन्स्टॉल करा';
     h.detail.textContent=mobile()?'ॲप होम स्क्रीनवर जोडा आणि तिथून उघडा.':'DairyAI स्वतंत्र ॲप म्हणून संगणकावर इन्स्टॉल करा.';
     if(bridgeValue())codeHelp(h,'इन्स्टॉल झाल्यावर होम स्क्रीनवरून ॲप उघडा.');
     else if(h.help&&typeof h.help==='object')h.help.hidden=true;
   }else{
     h.button.textContent='↓ ॲप इन्स्टॉल करा';
     h.detail.textContent=mobile()?'होम स्क्रीनवर ॲप जोडा. इन्स्टॉल न करताही खाते वापरता येईल.':'संगणकावर स्वतंत्र ॲप म्हणून जोडा. इन्स्टॉल न करताही खाते वापरता येईल.';
     // The secondary action preserves the private handoff for isolated apps.
     h.later.textContent='ब्राउझरमध्ये सुरू ठेवा';
     codeHelp(h,manualHelp());
   }
 }
 function success(){
   if(!role)return;
   confirmed=true;pending=false;installEvent=null;write('installed');report('installed');
   for(const el of document.querySelectorAll?.('[data-dai-install-entry]')||[])el.hidden=true;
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
   if(!activation&&path!=='/'+role+'/'){
     const qs=new URLSearchParams();qs.set('install','1');if(params.get('dairy_code'))qs.set('dairy_code',params.get('dairy_code'));
     location.assign('/'+role+'/?'+qs.toString());return;
   }
   report('manual_help');codeHelp(h,manualHelp());
 }
 function show({validated=false,force=false}={}){
   if(!role||installed()||shown||!document.body||activation&&!validated||paused&&!force)return;
   if(!force&&!activation&&read()&&(!params.has('install')||askedThisPage))return;
   prompt=ui.open({kind:'install',role,title:ui.names[role],detail:'',
     action:'↓ ॲप इन्स्टॉल करा',secondary:'इन्स्टॉल होत नाही?',later:'ब्राउझरमध्ये सुरू ठेवा',onAction:tryInstall,
     onSecondary:h=>bridgeValue()?copyCode(h):(report('manual_help'),h.showHelp(manualHelp())),
     onDismiss:()=>proceed()});
   if(prompt){shown=true;askedThisPage=true;render(prompt)}
 }
 window.DairyAIInstall=Object.freeze({
   installed,diagnostics,copyText,
   // PIN, account verification and the login screen may temporarily pause
   // the popup without recording a user's installation preference.
   suppress(){paused=true;closePrompt()},
   ready(){if(activation||!role)return;paused=false;accountReady=true;show()},
   entryMarkup(){return installed()||!role?'':'<button type="button" class="dai-install-entry" data-dai-install-entry><span aria-hidden="true">↓</span> ॲप इन्स्टॉल करा</button>'},
   activationReady(nextRole,data,onContinue){if(!ui.names[nextRole])return;role=nextRole;bridge=data||null;continueAccount=typeof onContinue==='function'?onContinue:null;roleManifest();show({validated:true,force:true})},
   show(){if(prompt||installed())return;pending=false;shown=false;show({validated:!activation||!!bridge,force:true})}
 });
 document.addEventListener?.('click',event=>{if(event.target?.closest?.('[data-dai-install-entry]'))window.DairyAIInstall.show()});
 window.addEventListener('beforeinstallprompt',event=>{if(!role||installed())return;event.preventDefault();nativeSeen=true;installEvent=event;pending=false;if(prompt)render(prompt)});
 window.addEventListener('appinstalled',success);
 if(!role||installed())return;
 if('serviceWorker' in navigator&&window.isSecureContext){
   swStatus='registering';
   try{navigator.serviceWorker.register('/service-worker.js',{scope:'/',updateViaCache:'none'}).then(()=>{swStatus='registered'},()=>{swStatus='failed'})}catch{swStatus='failed'}
 }
 if(!activation&&!params.has('demo')){
   const initial=()=>{if(!params.has('welcome')||accountReady)show()};
   if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',initial,{once:true});else initial();
 }
})();
