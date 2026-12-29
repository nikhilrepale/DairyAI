/* V3.12 Marathi collector: offline drafts and queued collections use IndexedDB.
   Server confirmation, never an optimistic checkmark, is authoritative. */
(()=>{'use strict';
 const $=q=>document.querySelector(q), root=$('#app');
 const demo=new URLSearchParams(location.search).get('demo')==='1';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const now=()=>window.DairyAIOfflinePricing?.today()||new Date().toISOString().slice(0,10);
 const currentShift=()=>window.DairyAIOfflinePricing?.shiftFor()||'morning';
 const uuid=()=>{if(globalThis.crypto&&typeof crypto.randomUUID==='function')return crypto.randomUUID();
    const bytes=new Uint8Array(16);if(globalThis.crypto&&typeof crypto.getRandomValues==='function')crypto.getRandomValues(bytes);else for(let i=0;i<bytes.length;i++)bytes[i]=Math.floor(Math.random()*256);
    const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;};
 const state={token:sessionStorage.getItem('dairyai-collector-token'),center:null,shift:currentShift(),date:now(),rows:[],cursor:null,offlineOffset:0,term:'',active:-1,col:1,loading:false,busy:new Set(),lastLatency:null,error:'',message:'',requestKeys:new Map(),requestAttempts:new Set(),searchAbort:null,requestSeq:0,voice:null,
     scope:null,device:null,directory:[],cacheAvailable:false,storageError:'',queueItems:[],queueMap:new Map(),draftMap:new Map(),writes:new Map(),syncing:false,server:'unknown',authRequired:false,reconnectWired:false,view:'home',lastBatchReceipt:null,todayProgress:null,todayKey:'',todayFilter:'milk',todayBusy:false,todayRefreshPending:false,todayError:'',localSearchSequence:0,localSearchSeq:0,feedTerm:'',feedSyncing:false,baselines:new Map(),todayExpanded:new Set(),todayExpansionInitialized:false};
 const collectorPricing=window.DairyAIOfflinePricing?.createClient({scope:()=>state.scope&&state.token&&!state.authRequired&&!demo?'collector:'+state.scope:'',get:()=>api('/api/v3/register/pricing-cache')});
 function collectorLocalQuote(args,basis){void collectorPricing?.refresh();return collectorPricing?.quote(args,basis);}
 const matches=(f,q)=>{const term=String(q||'').replace(/[०-९]/g,c=>String(c.charCodeAt(0)-0x966)).trim().toLowerCase();return /^\d+$/.test(term)?String(f.code)===term:(String(f.code)+' '+f.name).toLowerCase().includes(term);};
 const editable=row=>!!row&&row.editable!==false&&(!row.collection_id||row.status==='RECEIVED');
 const canEdit=row=>editable(row)&&!['syncing','review'].includes(row.localState)&&!pendingFor(row)?.sync_attempted;
 const qualityFmt=v=>v==null||v===''?'—':String(v).includes('.')?(String(v).replace(/0+$/,'').replace(/\.$/,'.0')):String(v)+'.0';
 const fmt=(v,places=3)=>v==null||v===''?'—':Number.isFinite(Number(v))?Number(v).toFixed(places).replace(/\.?0+$/,''):'—';
 const pageSize=7;
 const v527Icon=name=>'<svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><use href="/icons/ui.svg#'+name+'"/></svg>';
 function v527Task(view,icon,label,sub,count=''){return `<button type="button" class="v498-collector-card v527-task" data-collector-view="${view}"><span class="v498-task-icon">${v527Icon(icon)}</span><span><strong>${label}</strong>${count?'<b id="v498Count-'+count+'"></b>':''}<small>${sub}</small></span><span aria-hidden="true">›</span></button>`;}
 const sample=[{id:11,code:'101',name:'गणेश पाटील',milk_category:'COW1',litres:'8.500',collection_id:11,version:1,status:'RECEIVED'},{id:12,code:'102',name:'सुनिता शिंदे',milk_category:'COW2',litres:'7.000',collection_id:12,version:1,status:'RECEIVED'},{id:13,code:'103',name:'विठ्ठल जाधव',milk_category:'BUFFALO',litres:null,collection_id:null,version:null,status:'EMPTY'},{id:14,code:'104',name:'मंगला कदम',milk_category:'COW1',litres:'6.500',collection_id:14,version:1,status:'RECEIVED'},{id:15,code:'105',name:'राहुल मोरे',milk_category:'COW2',litres:null,collection_id:null,version:null,status:'EMPTY'}];
 async function api(path,method='GET',body,signal){
   if(navigator.onLine===false)throw Object.assign(Error('इंटरनेट उपलब्ध नाही. फोनवरील नोंदी सुरक्षित आहेत.'),{offline:true});
   const ctrl=new AbortController(), timeout=setTimeout(()=>ctrl.abort(),12000);
   const external=()=>ctrl.abort();if(signal)signal.addEventListener('abort',external,{once:true});
   const ts=performance.now();
   try{
     const r=await fetch(path,{method,...(path==='/api/v3/register/pricing-cache'?{cache:'no-store'}:{}),headers:{Authorization:'Bearer '+state.token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:ctrl.signal});
     let data;try{data=await r.json()}catch{data={detail:'HTTP '+r.status}}
     if(!r.ok){const rid=r.headers.get('x-request-id');const err=new Error((typeof data.detail==='string'?data.detail:'HTTP '+r.status)+(rid?' · Ref '+rid:''));err.status=r.status;err.requestId=rid;err.retryAfter=r.headers.get('Retry-After');throw err;}
     state.server='online';state.lastLatency=Math.round(performance.now()-ts);return data;
   }catch(error){if(transient(error)&&!(error.name==='AbortError'&&signal?.aborted)&&method==='GET')state.server='unreachable';throw error;
   }finally{clearTimeout(timeout);if(signal)signal.removeEventListener('abort',external);}
 }
 function notification(message,err=false){state.message=message;state.error=err?message:'';const box=$('#flash');if(box){box.textContent=message;box.className='flash '+(err?'bad':'ok');box.hidden=false;} }
 let collectorUseFullLogin=new URLSearchParams(location.search).get('login')==='1', collectorDeviceHintChecked=false,collectorLoginNotice='';
 function login(notice=''){
   if(typeof notice==='string'&&notice)collectorLoginNotice=notice;
   window.DairyAIRememberedLogin?.consumeHandoff('collector');
   const remembered=window.DairyAIRememberedLogin?.get('collector');
   if(!remembered&&!collectorUseFullLogin&&!collectorDeviceHintChecked){
     collectorDeviceHintChecked=true;
     root.innerHTML='<div class="loginShell"><h1>DairyAI · दूध संकलक</h1><p>या फोनवरचे संकलक खाते शोधत आहोत…</p></div>';
     Promise.resolve(window.DairyAIRememberedLogin?.restoreFromDevice?.('collector')).catch(()=>null).finally(()=>{
       if(!state.token||!state.scope)login();
     });
     return;
   }
   if(!remembered&&!collectorUseFullLogin&&!collectorLoginNotice&&window.DairyAIActivation){
     window.DairyAIActivation.codeForm(root,'collector',()=>{collectorUseFullLogin=true;login();});return;
   }
   const requestedDairy=(new URLSearchParams(location.search).get('dairy_code')||'').trim().toUpperCase();
   const quickLogin=!collectorUseFullLogin&&!!remembered;
   if(remembered)window.DairyAIActivation?.suppressCollectorInstall?.();
   const rememberedPhone=remembered?.identifier||sessionStorage.getItem('dairyai-collector-phone')||'';
   const dairyCode=requestedDairy||remembered?.dairy_code||sessionStorage.getItem('dairyai-collector-dairy')||'';
   root.innerHTML=`<div class="loginShell"><div class="collector-brand"><img class="dairy-brand dairy-login-logo" src="/icons/brand.svg" width="48" height="48" alt=""><h1>DairyAI <small>दूध संकलक</small></h1></div>
     <p>${quickLogin?'या फोनवर खाते ओळखले आहे. पुढे जाण्यासाठी PIN टाका.':'नोंदणीकृत मोबाइल, डेअरी कोड आणि तुमचा PIN वापरून लॉगिन करा.'}</p>
     ${quickLogin?`<div class="login-remembered"><strong>तुमचे संकलक खाते</strong><small>${esc(window.DairyAIRememberedLogin.hint(remembered.identifier))} · ${esc(remembered.dairy_name||remembered.dairy_code)}</small></div>`:''}
     <form id="collectorPassword" novalidate>
     ${quickLogin?'':`<label for="collectorPhone">मोबाईल नंबर<input id="collectorPhone" name="phone" type="tel" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" autocomplete="tel" value="${esc(rememberedPhone)}" aria-describedby="collectorPhoneError" required></label><span class="auth-field-error" id="collectorPhoneError" hidden></span>
     <label for="collectorDairy">डेअरी कोड<input id="collectorDairy" name="dairy_code" maxlength="40" autocomplete="organization" placeholder="उदा. PILOT01" value="${esc(dairyCode)}" aria-describedby="collectorDairyError" required></label><span class="auth-field-error" id="collectorDairyError" hidden></span>`}
     <label for="collectorPin">${quickLogin?'तुमचा PIN':'४/६ अंकी PIN किंवा जुना पासवर्ड'}<input id="collectorPin" name="password" type="password" inputmode="numeric" autocomplete="current-password" aria-describedby="collectorPinError" required></label><span class="auth-field-error" id="collectorPinError" hidden></span>
     <button type="submit" id="collectorLoginSubmit" class="saveBtn">लॉगिन करा</button>
     <p id="authError" class="auth-login-error" role="alert" aria-live="assertive" hidden></p>
     <p id="authReference" class="auth-request-ref" hidden></p></form>
     ${quickLogin?'<button type="button" id="collectorSwitchAccount" class="login-switch">दुसरे खाते / डेअरी वापरा</button>':''}
     <button type="button" id="openOffline" class="outline">फोनवरील जतन नोंदवही उघडा (ऑफलाइन)</button>
     <p class="smallWarn">PIN विसरलात तर डेअरीकडून नवीन वैयक्तिक लिंक मागवा. ऑफलाइन नोंदी हटवू नका.</p></div>`;
   $('#openOffline').onclick=()=>startOffline();
   $('#openOffline').hidden=!state.token;
   if(window.DairyAIActivation){const activate=document.createElement('button');activate.type='button';activate.className='login-switch';activate.textContent='वैयक्तिक लिंक वापरा';activate.onclick=()=>window.DairyAIActivation.codeForm(root,'collector',()=>{collectorUseFullLogin=true;login()});root.querySelector('.loginShell').append(activate);}
   if(collectorLoginNotice){$('#authError').hidden=false;$('#authError').textContent=collectorLoginNotice;collectorLoginNotice='';}
   if(quickLogin)$('#collectorSwitchAccount').onclick=()=>{
     window.DairyAIRememberedLogin?.forget('collector');
     sessionStorage.removeItem('dairyai-collector-phone');sessionStorage.removeItem('dairyai-collector-dairy');
     collectorUseFullLogin=true;login();$('#collectorPhone')?.focus();
   };
   const form=$('#collectorPassword'), button=$('#collectorLoginSubmit');
   const ids=quickLogin?{password:'collectorPin'}:{phone:'collectorPhone',dairy_code:'collectorDairy',password:'collectorPin'};
   function clearErrors(){
     $('#authError').hidden=true;$('#authError').textContent='';$('#authReference').hidden=true;
     Object.values(ids).forEach(id=>{const input=$('#'+id),hint=$('#'+id+'Error');input.removeAttribute('aria-invalid');hint.hidden=true;hint.textContent='';});
     form.classList.remove('auth-credential-rejected');
   }
   function fieldError(id,message){
     const input=$('#'+id),hint=$('#'+id+'Error');input.setAttribute('aria-invalid','true');
     hint.hidden=false;hint.textContent=message;
   }
   function displayError(message,ref=''){
     const node=$('#authError');node.hidden=false;node.textContent=message;
     if(ref){const reference=$('#authReference');reference.hidden=false;reference.textContent='त्रुटी संदर्भ क्रमांक: '+ref;}
   }
   Object.values(ids).forEach(id=>$('#'+id).addEventListener('input',clearErrors));
   form.addEventListener('submit',async event=>{
     event.preventDefault();if(button.disabled)return;
     clearErrors();
     const phone=quickLogin?remembered.identifier:$('#collectorPhone').value.trim();
     const dairy_code=quickLogin?remembered.dairy_code:$('#collectorDairy').value.trim().toUpperCase();
     const password=$('#collectorPin').value;
     if(!quickLogin){$('#collectorPhone').value=phone;$('#collectorDairy').value=dairy_code;}
     let focus=null;
     if(!quickLogin&&!/^[6-9]\d{9}$/.test(phone)){fieldError('collectorPhone','१० अंकी भारतीय मोबाईल नंबर टाका.');focus||=$('#collectorPhone');}
     if(!quickLogin&&!dairy_code){fieldError('collectorDairy','डेअरी कोड आवश्यक आहे (उदा. PILOT01).');focus||=$('#collectorDairy');}
     if(!password){fieldError('collectorPin','तुमचा PIN किंवा जुना पासवर्ड टाका.');focus||=$('#collectorPin');}
     else if(/^\d+$/.test(password)&&password.length<8&&![4,6].includes(password.length)){
       fieldError('collectorPin','नवीन PIN फक्त ४ किंवा ६ अंकी असतो.');focus||=$('#collectorPin');
     }
     if(focus){displayError('खाली लाल रंगात दाखवलेली माहिती दुरुस्त करा.');focus.focus();return;}
     button.disabled=true;button.textContent='लॉगिन तपासत आहे…';
     try{
       const controller=new AbortController(),timeout=setTimeout(()=>controller.abort(),15000);
       let response;
       try{
         if(quickLogin)response=await fetch('/api/auth/device-pin-login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({role:'collector',pin:password}),signal:controller.signal,cache:'no-store'});
         if(!quickLogin||response.status===404)response=await fetch('/api/auth/collector-otp/password-login',{
           method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({phone,dairy_code,password}),signal:controller.signal,cache:'no-store'
         });
       }finally{clearTimeout(timeout);}
       const out=await response.json().catch(()=>({detail:'HTTP '+response.status}));
       if(!response.ok){
         const ref=response.headers.get('x-request-id')||out.request_id||'';
         switch(response.status){
           case 401:
             form.classList.add('auth-credential-rejected');
             displayError('मोबाईल नंबर, डेअरी कोड किंवा PIN जुळत नाही. तुमचा PIN सक्रिय केला आहे का ते तपासा. सुरक्षिततेसाठी नेमके कोणते क्षेत्र चुकीचे आहे हे दर्शवता येत नाही.',ref);break;
           case 403:
             displayError('तुमचे संकलक खाते सक्रिय नाही किंवा संकलन केंद्र नेमलेले नाही. डेअरी प्रशासकाशी संपर्क साधा.',ref);break;
           case 429:
             displayError('खूप लॉगिन प्रयत्न झाले आहेत. १५ मिनिटांनी पुन्हा प्रयत्न करा किंवा प्रशासकाशी संपर्क साधा.',ref);break;
           case 404:
             displayError('सर्व्हरवर नवीन लॉगिन सुविधा उपलब्ध नाही. नवीन backend deploy झाला आहे का तपासा.',ref);break;
           case 422:
             displayError('मोबाईल नंबर किंवा डेअरी कोडचे स्वरूप चुकीचे आहे. माहिती तपासून पुन्हा प्रयत्न करा.',ref);break;
           default:
             displayError(response.status>=500?'सर्व्हरवर त्रुटी आली आहे. backend logs तपासा आणि PIN database migration लागू असल्याची खात्री करा.':'लॉगिन पूर्ण झाले नाही. पुन्हा प्रयत्न करा.',ref);
         }
         return;
       }
       if(!out.access_token)throw Error('सर्व्हरने लॉगिन टोकन पाठवले नाही.');
       sessionStorage.setItem('dairyai-collector-phone',phone);
       sessionStorage.setItem('dairyai-collector-dairy',dairy_code);
       window.DairyAIRememberedLogin?.remember('collector',{identifier:out.user?.phone||phone,dairy_code:out.dairy?.dairy_code||dairy_code,
         dairy_name:out.dairy?.name||remembered?.dairy_name||dairy_code,display_name:out.user?.name});
       collectorUseFullLogin=false;
       state.authRequired=false;state.token=out.access_token;window.DairyAISession?.markLogin(state.token);sessionStorage.setItem('dairyai-collector-token',state.token);
       await start();
     }catch(error){
       displayError(error.name==='AbortError'?'सर्व्हरकडून १५ सेकंदांत प्रतिसाद आला नाही. इंटरनेट आणि सर्व्हर तपासा.':
         error instanceof TypeError?'सर्व्हरशी संपर्क झाला नाही. इंटरनेट, HTTPS लिंक किंवा backend स्थिती तपासा.':
         'लॉगिन पूर्ण झाले नाही: '+String(error.message||'अज्ञात त्रुटी'));
     }finally{button.disabled=false;button.textContent='लॉगिन करा';}
   });
 }
 function changeCollectorPassword(){
   if(demo)return notification('नमुना मोडमध्ये PIN बदल होत नाही');
   if(!navigator.onLine)return notification('PIN बदलण्यासाठी इंटरनेट आवश्यक',true);
   overlay(`<header><strong>PIN बदला</strong><button data-close>✕</button></header>
     <form id="changePwForm"><label>सध्याचा PIN<input type="password" name="current_password" inputmode="numeric" autocomplete="current-password" required></label>
     <label>नवीन PIN (४ किंवा ६ अंक)<input type="password" name="new_password" inputmode="numeric" pattern="[0-9]{4}|[0-9]{6}" minlength="4" maxlength="6" autocomplete="new-password" required></label>
     <button class="saveBtn">नवीन PIN जतन करा</button></form>`);
   $('#changePwForm').onsubmit=async e=>{
     e.preventDefault();const btn=e.target.querySelector('button');btn.disabled=true;
     try{const out=await api('/api/auth/collector-otp/change-password','POST',Object.fromEntries(new FormData(e.target)));
       state.authRequired=false;state.token=out.access_token;window.DairyAISession?.markLogin(state.token);sessionStorage.setItem('dairyai-collector-token',state.token);
       closeOverlay();notification('PIN बदलला. तुमचे सत्र सुरक्षितपणे सुरू आहे.');
     }catch(ex){notification(ex.message,true)}finally{btn.disabled=false}
   };
 }
 function shell(){root.innerHTML=`<div class="collectorApp">
  <header class="mobileHead"><button type="button" id="collectorBack" aria-label="मागे">${v527Icon("back")}</button><div><strong id="collectorTitle">दूध नोंद</strong><div id="centerLabel" class="centerLabel">${esc(state.center?.name||'केंद्र')}</div></div><button type="button" id="advancedToggle" class="collectorMore" aria-label="अधिक पर्याय" aria-expanded="false">⋯</button></header>
  <main class="collectorMain">
    <section id="v498CollectorHome" class="v498-collector-home" hidden>
      <div class="v527-collector-day"><h2 id="v498CollectorDay"></h2><div class="v498-sync-summary" id="v498CollectorSync" role="status"></div></div>
      <div class="v527-collector-shifts">${['morning','evening'].map(sh=>`<div><span>${v527Icon(sh==='morning'?'sun':'moon')} ${sh==='morning'?'सकाळ':'संध्याकाळ'}</span><strong id="v527Shift-${sh}">—</strong><small id="v527ShiftCount-${sh}"></small></div>`).join('')}</div>
      <div class="v527-task-grid">${v527Task('milk-hub','milk-in','दूध खरेदी','दूध नोंदवही','milk')}${v527Task('sales-hub','milk-out','दूध विक्री','विक्री व सर्व नोंदी','sales')}${v527Task('feed','feed','पशुखाद्य विक्री','विक्री नोंदवही','feed')}${v527Task('today','register-table','सर्व नोंदी','दूध व पशुखाद्य')}${v527Task('farmers','users','शेतकरी यादी','शोधा व लिंक पाठवा')}</div>
      <small id="v498CollectorCountStatus" role="status"></small>
    </section>
    <section id="v527MilkHub" class="v527-hub" hidden><div class="v527-task-grid">${v527Task('milk','register-pen','दूध नोंदी','नोंदवही उघडा')}${v527Task('today','register-table','सर्व नोंदी','दिनांक / शेतकरी')}</div></section>
    <section id="v527SalesHub" class="v527-hub" hidden><div class="v527-task-grid">${v527Task('sales','register-pen','विक्री नोंदी','नोंदवही उघडा')}${v527Task('sales-history','register-table','सर्व नोंदी','टर्म / खरेदीदार')}</div></section>
    <div class="collectorTabs" role="tablist" aria-label="दैनिक काम"><button type="button" data-collector-view="milk" role="tab" class="active" aria-selected="true"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#milk"/></svg> <span>दूध नोंदी</span></button><button type="button" data-collector-view="feed" role="tab" aria-selected="false"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#feed"/></svg> <span>पशुखाद्य विक्री</span></button><button type="button" data-collector-view="today" role="tab" aria-selected="false"><svg class="dairy-icon" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#reports"/></svg> <span>सर्व नोंदी</span><span id="pendingTabCount" aria-label="फोनवर प्रलंबित नोंदी" hidden></span></button><button type="button" data-collector-view="farmers" role="tab" aria-selected="false">शेतकरी</button><button type="button" data-collector-view="sales" role="tab" aria-selected="false">दूध विक्री</button></div>
    <div class="controls"><div class="v492-day-control"><button type="button" id="collectorPrevDay" aria-label="मागील तारीख">‹</button><label aria-label="तारीख"><input id="collectDate" type="date" value="${state.date}"></label><button type="button" id="collectorNextDay" aria-label="पुढील तारीख">›</button></div><div class="segmented"><button type="button" aria-label="सकाळ" title="सकाळ" aria-pressed="${state.shift==='morning'}" data-shift="morning" class="${state.shift==='morning'?'active':''}"><svg class="dairy-icon" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#sun"/></svg></button><button type="button" aria-label="संध्याकाळ" title="संध्याकाळ" aria-pressed="${state.shift==='evening'}" data-shift="evening" class="${state.shift==='evening'?'active':''}"><svg class="dairy-icon" viewBox="0 0 24 24" width="17" height="17" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#moon"/></svg></button></div></div>
    <div id="flash" class="flash" role="status" aria-live="polite" hidden></div>
    <div id="syncBanner" class="syncBanner" role="status" aria-live="polite" hidden></div>
    <div id="saveSummary" class="saveSummary" aria-live="polite"></div>
    <section id="milkPanel"><div class="v492-register-back"><button type="button" id="collectorDayRegisterBack" class="outline">‹ सर्व नोंदी</button><strong>दूध नोंदवही</strong></div><div id="v486MilkProgress"></div><div id="recent" hidden></div><div class="searchbar"><svg class="dairy-icon" viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" focusable="false"><use href="/icons/ui.svg#search"/></svg><input id="farmerSearch" inputmode="numeric" enterkeyhint="next" placeholder="रोल नंबर किंवा नाव लिहा" autocomplete="off" aria-label="रोल नंबर शोधा"><output id="v525SelectedName" aria-live="polite" hidden></output><button type="button" id="clearSearch" aria-label="शोध साफ करा">✕</button></div>
      <section class="register"><div id="rows"></div></section>
      <div class="belowGrid"><button id="more" class="outline" type="button">अधिक शेतकरी ↓</button><span id="latency" hidden>—</span></div>

    </section>
    <section id="todayPanel" hidden><div class="todayHeader"><h2>सर्व नोंदी</h2><button type="button" id="todayRefresh" class="outline" aria-label="नोंदी पुन्हा लोड करा">↻</button></div>
      <div class="todayFilters"><button type="button" id="historyByDay" class="active"><svg class="v524-filter-icon" viewBox="0 0 24 24"><use href="/icons/ui.svg#calendar"/></svg>दिनांकानुसार</button><button type="button" id="historyByFarmer"><svg class="v524-filter-icon" viewBox="0 0 24 24"><use href="/icons/ui.svg#users"/></svg>शेतकऱ्यानुसार</button></div><div id="v471FarmerHistory" hidden><div class="v471-history-range"><input id="collectorHistoryStart" type="date" aria-label="पासून"><input id="collectorHistoryEnd" type="date" aria-label="पर्यंत"></div><div class="v504-collector-identity"><input id="collectorHistoryRoll" type="search" inputmode="numeric" autocomplete="off" placeholder="रोल" enterkeyhint="search" aria-label="रोल नंबर"><b id="v504CollectorName"></b></div><div id="collectorHistoryChoices"></div><div id="v486FarmerProgress"></div><button type="button" id="collectorFarmerRegisterBack" class="outline" hidden>‹ शेतकरी निवडा</button><div id="collectorFarmerHistoryRows"></div><div id="collectorFarmerHistoryPager" class="v471-pager"></div></div><div id="v471DayHistory"><div id="v486DayProgress"></div><button id="v487OpenMilkRegister" type="button" class="outline v487-open-register">${v527Icon("register-pen")} नोंदवही उघडा</button><div id="todayTotals" class="todayTotals" aria-live="polite"></div>
      <div class="todayFilters" aria-label="व्यवहार प्रकार"><button type="button" data-today-filter="all">सर्व</button><button type="button" data-today-filter="milk" class="active">दूध</button><button type="button" data-today-filter="feed">पशुखाद्य</button></div>
      <label class="todaySearch"><span>शोधा</span><input id="todaySearch" placeholder="रोल / नाव" inputmode="search" autocomplete="off"></label>
      <div id="todayRecords" class="todayRecords"></div><div id="historyPager" class="v471-pager"></div></div>
      <div id="syncProgress" class="syncProgress" role="status" aria-live="polite" hidden></div><div id="syncReceipt" class="syncReceipt" role="status" aria-live="polite" hidden></div>
    </section>
    <section id="collectorSalePanel" hidden>
      <div class="v492-subtabs"><button type="button" id="csQuickTab" aria-selected="true">विक्री नोंदी</button><button type="button" id="csAllTab" aria-selected="false">सर्व नोंदी</button></div>
      <div class="todayHeader"><h2>दूध विक्री / संकलन</h2><button type="button" id="collectorSaleBack" class="outline" aria-label="मागे">‹ मागे</button></div>
      <div class="v482-sale-grid v492-sale-filters" id="csDateFilters"><div class="v492-day-control"><button id="csPrevDay" type="button" aria-label="मागील तारीख">‹</button><label>तारीख<input type="date" id="csDay" form="collectorSaleForm" required value="${state.date}"></label><button id="csNextDay" type="button" aria-label="पुढील तारीख">›</button></div><label>पाळी<select id="csShift" form="collectorSaleForm"><option value="morning">सकाळ</option><option value="evening">संध्याकाळ</option></select></label><div class="v515-cs-shifts">${['morning','evening'].map(sh=>'<button type="button" data-cs-shift="'+sh+'" aria-label="'+(sh==='morning'?'सकाळ':'संध्याकाळ')+'" title="'+(sh==='morning'?'सकाळ':'संध्याकाळ')+'" aria-pressed="'+(state.shift===sh)+'"><svg viewBox="0 0 24 24" width="21" height="21" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><use href="/icons/ui.svg#'+(sh==='morning'?'sun':'moon')+'"/></svg></button>').join('')}</div></div>
      <div id="v512CollectorSaleTerm" hidden><div class="v512-collector-term-nav"><button type="button" id="csTermPrev">‹</button><b id="csTermLabel"></b><button type="button" id="csTermNext">›</button></div><div class="v512-collector-term-modes"><button type="button" id="csTermByBuyer">खरेदीदारानुसार</button><button type="button" id="csTermByDate"><svg class="v524-filter-icon" viewBox="0 0 24 24"><use href="/icons/ui.svg#calendar"/></svg>दिनांकानुसार</button></div><label id="csTermBuyerLabel"><input id="csTermBuyer" readonly placeholder="खरेदीदार निवडा"></label></div><div id="v486CollectorSaleCount" class="v486-simple-count"></div><div id="csRecent"></div><button id="csOpenRegister" class="outline v487-open-register" type="button" hidden>${v527Icon("register-pen")} नोंदवही उघडा</button><form id="collectorSaleForm" autocomplete="off" class="v482-collector-sale">
        <label>खरेदीदार<input id="csBuyer" readonly maxlength="160" autocomplete="off" placeholder="खरेदीदार निवडा"></label><datalist id="csBuyers"></datalist>
        <label>दूध प्रकार<select id="csType"><option value="cow">गाय</option><option value="buffalo">म्हैस</option></select></label>
        <div class="v482-sale-grid v482-quality-grid"><label>लिटर<input id="csLitres" required inputmode="decimal" autocomplete="off"></label><label>FAT<input id="csFat" required inputmode="decimal" autocomplete="off"></label><label>SNF<input id="csSnf" required inputmode="decimal" autocomplete="off"></label></div>
        <p id="v515SaleQuality" class="v515-quality-error" hidden role="alert"></p><p id="v486SalePrice" aria-live="polite"></p><p class="v482-sale-message" id="csMessage" role="status" aria-live="polite">इंटरनेट जोडून नोंद जतन करा. अंतिम मंजुरी मालकाकडून होईल.</p>
        <button id="csSave" type="submit">तपासणीसाठी जतन करा</button><button id="csCancelEdit" type="button" class="outline" hidden>दुरुस्ती रद्द करा</button><button id="csDeleteEdit" type="button" class="outline v512-cancel-sale" hidden>नोंद रद्द करा</button>
      </form><div id="v486SaleBatch"></div><div id="csRecords"></div>
    </section>
    <section id="farmerPanel" hidden><div class="v471-directory-head"><strong id="farmerCount"></strong><button id="addFarmer" type="button" class="collectorAddFarmer">＋ शेतकरी जोडा</button></div><input id="directorySearch" placeholder="रोल / नाव शोधा" autocomplete="off"><div id="directoryRows"></div><div id="directoryPager" class="v471-pager"></div></section>
    <div id="advancedTools" class="collectorAdvanced" hidden><h3>अधिक साधने</h3>
      <div class="collectorAdvancedActions"><button type="button" id="changeCollectorPassword" class="outline">PIN बदला</button>${!window.DairyAIInstall?.installed?.()?'<button type="button" id="collectorInstallApp" class="outline">↓ ॲप इन्स्टॉल करा</button>':''}<button type="button" id="collectorCheckUpdate" class="outline">↻ अ‍ॅप अपडेट तपासा</button><button id="backupCsv" class="outline" type="button">CSV बॅकअप</button><button id="backupAll" class="outline" type="button">सर्व प्रलंबित नोंदींचा बॅकअप</button><button id="restoreCsv" class="outline" type="button">बॅकअप परत</button><button id="reviewIssues" class="outline" type="button">संघर्ष तपासा</button><button id="machineHelp" class="outline" type="button">CSV आयात</button></div>
      <input id="restoreFile" type="file" accept=".csv,text/csv" hidden><input id="csvFile" type="file" accept=".csv,.tsv,text/csv,text/tab-separated-values" hidden>
    </div>
    <div id="feedPanel" hidden>
      <div id="v509CollectorFeedHome" class="v527-task-grid v528-feed-hub" hidden>${[['quick','register-pen','विक्री नोंदी','नोंदवही उघडा'],['history','register-table','विक्री इतिहास','टर्म व शेतकरी'],['stock','warehouse','साठा','उपलब्ध साठा व दर']].map(([id,icon,label,sub])=>`<button type="button" class="v498-collector-card v527-task" data-v487-feed-tab="${id}"><span class="v498-task-icon">${v527Icon(icon)}</span><span><strong>${label}</strong><small>${sub}</small></span><span aria-hidden="true">›</span></button>`).join('')}</div><div id="v509CollectorFeedStock" hidden></div><div class="v509-feed-header" id="v509CollectorFeedNav"><button type="button" data-v487-feed-tab="landing" class="outline">‹ पशुखाद्य</button><button type="button" data-v487-feed-tab="history" class="outline">सर्व नोंदी</button></div>
      <div id="v487FeedQuick"><div class="v518-summary"><div class="v487-fixed-day" id="v487CollectorFeedDay"></div><span id="v486CollectorFeedCount"></span><b id="v518CollectorFeedTotal">—</b></div><div id="v487CollectorFeedRecent" class="v487-feed-list v518-recent"></div><div id="v487CollectorFeedQuickForm"></div><button type="button" id="v525CollectorDayMore" class="outline" hidden>आणखी नोंदी ›</button></div>
      <div id="v487FeedHistory" hidden><div class="v487-feed-tabs" id="v509CollectorModes"><button type="button" data-v487-feed-mode="term" class="active"><svg class="v524-filter-icon" viewBox="0 0 24 24"><use href="/icons/ui.svg#calendar"/></svg>टर्मनुसार</button><button type="button" data-v487-feed-mode="farmer"><svg class="v524-filter-icon" viewBox="0 0 24 24"><use href="/icons/ui.svg#users"/></svg>शेतकऱ्यानुसार</button></div><div id="v487CollectorFeedFilters"></div><div id="v487CollectorFeedRows" class="v487-feed-list"></div><div id="v487CollectorFeedBatch"></div><button id="v487CollectorFeedMore" type="button" class="outline" hidden>आणखी नोंदी ›</button></div>
      <div id="feedReceipt" class="feedReceipt" role="status" aria-live="polite" hidden></div>
      <div hidden><input id="feedFarmerSearch" autocomplete="off"><div id="feedRows"></div><div id="feedPager"></div></div></div>
  </main>
  <footer class="keypadArea"><div class="saveInfo"><span id="selectedLabel">रोल निवडा</span><span id="total">—</span></div><div class="keypad" id="keypad"><button data-num="1">1</button><button data-num="2">2</button><button data-num="3">3</button><button id="saveNext" class="nextKey">जतन करा<br>आणि पुढे →</button><button data-num="4">4</button><button data-num="5">5</button><button data-num="6">6</button><button data-num="7">7</button><button data-num="8">8</button><button data-num="9">9</button><button data-num=".">.</button><button data-num="0">0</button><button data-num="back">⌫</button></div></footer>
  <nav class="v498-collector-nav" aria-label="संकलक मेनू"><button type="button" data-collector-view="home"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><use href="/icons/ui.svg#home"/></svg>मुख्यपृष्ठ</button><button type="button" data-collector-view="today"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><use href="/icons/ui.svg#receipt"/></svg>सर्व नोंदी</button><button type="button" id="v498CollectorProfile"><svg viewBox="0 0 24 24" width="22" height="22" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><use href="/icons/ui.svg#profile"/></svg>प्रोफाइल</button></nav>
  <div id="dialog" class="overlay" hidden><div id="dialogBody" class="sheet" role="dialog" aria-modal="true"></div></div></div>`;
 document.querySelectorAll('[data-collector-view]').forEach(b=>b.onclick=()=>setCollectorView(b.dataset.collectorView));
 $('#v498CollectorProfile').onclick=()=>{const host=$('#advancedTools');host.hidden=!host.hidden;$('#advancedToggle').setAttribute('aria-expanded',String(!host.hidden));if(!host.hidden)host.scrollIntoView({block:'nearest'});};
 $('#collectorBack').onclick=()=>{
  if(!$('#dialog')?.hidden){closeOverlay();return;}
  if(state.view==='milk'&&state.v492DayRegister){if(state.active>=0){if(!canDiscard())return;resetRoll();return;}closeDayRegister();return;}
  if(state.view==='today'&&state.historyMode&&state.historyFarmer){closeFarmerRegister();return;}
  if(state.view==='feed'&&v487Feed.tab!=='landing'&&!document.querySelector('.v487-feed-editor [data-save]:disabled')){if(v487Feed.tab==='quick'&&v487Feed.registerOpen){if(!v525CollectorDiscard())return;const c=v487Feed.context;v487Feed.registerOpen=false;v487Feed.context=null;if(c){v487Feed.tab=c.parent;v487Feed.mode=c.mode;v487Feed.day=c.day;v487Feed.detail=c.detail;}}else if(v487Feed.tab==='history'&&v487Feed.mode==='farmer'&&v487Feed.detail){v487Feed.detail=false;}else{v487Feed.tab='landing';v487Feed.detail=false;v487Feed.registerOpen=false;v487Feed.context=null;}void v487OpenCollectorFeed('back');return;}
  if(state.view==='sales'&&collectorSale.edit){cancelCollectorSaleEdit();return;}
  if(state.view==='sales'&&collectorSale.registerOpen){if(collectorSale.request&&!confirm('प्रलंबित विनंती तपासल्याशिवाय बाहेर पडायचे?'))return;collectorSale.registerOpen=false;paintSaleTab('back');return;}
  if(document.querySelector('.v486-batch [data-save]:disabled'))return;
  if(state.returnToHistory&&state.view==='milk'){state.returnToHistory=false;setCollectorView('today','back');return;}
  if(state.view==='milk'&&state.active>=0){if(!canDiscard())return;resetRoll();return;}
  if(state.view==='sales'&&collectorSale.request&&!confirm('प्रलंबित विनंती तपासल्याशिवाय बाहेर पडायचे?'))return;
  const parent=state.v527Parent;
  if((state.view==='milk'||state.view==='today')&&parent==='milk-hub'){setCollectorView('milk-hub','back');return;}
  if(state.view==='sales'&&parent==='sales-hub'){setCollectorView('sales-hub','back');return;}
  setCollectorView('home','back');
 };
 bindCollectorSales();v486BindCollectorSales();
 $('#directorySearch').oninput=()=>{state.directoryPage=0;renderDirectory();};
 $('#directoryRows').onclick=e=>{if(!navigator.onLine)return notification('WhatsApp लिंक तयार करण्यासाठी इंटरनेट आवश्यक आहे',true);const b=e.target.closest('[data-directory-share]');if(!b)return;const f=state.directory.find(x=>Number(x.id)===Number(b.dataset.directoryShare));if(!f||b.disabled)return;b.disabled=true;void collectorFarmerShare(f,true).finally(()=>{b.disabled=false;});};
 $('#farmerSearch').onkeydown=async e=>{if(e.key==='Enter'&&!e.isComposing){e.preventDefault();await pickRoll();}};
 $('#farmerSearch').setAttribute('inputmode','numeric');
 docCreateSearchToggle();
 function docCreateSearchToggle(){
   const field=$('#farmerSearch'),b=document.createElement('button');b.type='button';b.id='v518NameSearch';b.className='outline';b.textContent='नाव';b.setAttribute('aria-label','शेतकरी नावाने शोधा');field.after(b);
   b.onclick=()=>{const byName=b.dataset.byName!=='1';b.dataset.byName=byName?'1':'0';b.textContent=byName?'रोल':'नाव';b.setAttribute('aria-label',byName?'रोल नंबरने शोधा':'शेतकरी नावाने शोधा');if(window.DairyAIEntryKeys)window.DairyAIEntryKeys.setRollSearch(field,byName);else field.inputMode=byName?'search':'numeric';field.focus();};
   return b;
 }
 $('#changeCollectorPassword').onclick=changeCollectorPassword;
 if($('#collectorInstallApp'))$('#collectorInstallApp').onclick=()=>window.DairyAIInstall?.show();
 $('#collectorCheckUpdate').onclick=()=>window.DairyAIUpdate?.check(true);
 $('#advancedToggle').onclick=()=>{const el=$('#advancedTools');el.hidden=!el.hidden;$('#advancedToggle').setAttribute('aria-expanded',String(!el.hidden));};
 $('#feedPanel').addEventListener('click',e=>{
   const recent=e.target.closest('[data-v509-recent-feed]');if(recent){const row=(v487Feed.displayRows||[]).find(r=>(r.local?'local:'+r.request_id:'remote:'+r.id)===recent.dataset.v509RecentFeed);if(row)v509CollectorFeedDetails(row);return;}
   const tab=e.target.closest('[data-v487-feed-tab]'),mode=e.target.closest('[data-v487-feed-mode]');
   if(document.querySelector('.v487-feed-editor [data-save]:disabled'))return;
   if(tab){if(!v525CollectorDiscard())return;v487Feed.tab=tab.dataset.v487FeedTab;v487Feed.mode='term';v487Feed.detail=false;v487Feed.registerOpen=false;v487Feed.context=null;v487Feed.returnMode=null;v487Feed.termDay=v487FeedToday();void v487OpenCollectorFeed();}
   if(mode){v487Feed.mode=mode.dataset.v487FeedMode;v487Feed.detail=false;v487Feed.returnMode=null;v487Feed.offset=0;void v487OpenCollectorFeed();}
 });
 $('#v487CollectorFeedMore').onclick=()=>void v487RefreshCollectorFeed(true);$('#v525CollectorDayMore').onclick=()=>void v487RefreshCollectorFeed(true);
 $('#feedFarmerSearch').oninput=e=>{state.feedTerm=e.target.value.trim();state.feedPage=0;renderFeedFarmers();};
 $('#collectorPrevDay').onclick=()=>stepCollectorDay(-1);$('#collectorNextDay').onclick=()=>stepCollectorDay(1);
 $('#collectorFarmerRegisterBack').onclick=closeFarmerRegister;$('#collectorDayRegisterBack').onclick=closeDayRegister;updateCollectorDay();
 $('#collectDate').onchange=e=>{if(!canDiscard()){e.target.value=state.date;return;}if(!e.target.value||e.target.value>now()){e.target.value=state.date;return;}state.date=e.target.value;updateCollectorDay();state.active=-1;state.historyPage=0;state.todayProgress=null;state.todayKey='';state.todayExpanded.clear();state.todayExpansionInitialized=false;void load();void refreshToday();void loadBaselines();};
 document.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>{if(!canDiscard())return;state.shift=b.dataset.shift;state.active=-1;state.historyPage=0;state.todayProgress=null;state.todayKey='';state.todayExpanded.clear();state.todayExpansionInitialized=false;localStorage.setItem('dairyai-collector-shift',state.shift);document.querySelectorAll('[data-shift]').forEach(x=>{x.classList.toggle('active',x===b);x.setAttribute('aria-pressed',String(x===b));});void load();void refreshToday();void loadBaselines();});
 $('#farmerSearch').oninput=e=>{state.term=e.target.value.trim();state.active=-1;state.rowPage=0;void loadLocalSearch()};
 $('#clearSearch').onclick=()=>{if(!canDiscard())return;$('#farmerSearch').value='';state.term='';void loadLocalSearch()};
 $('#more').onclick=()=>{if((state.rowPage+1)*pageSize<state.rows.length){state.rowPage++;renderRows();}else{state.rowPage=(state.rowPage||0)+1;void loadLocalSearch(true);}};$('#saveNext').onclick=()=>void saveActive(true);
 $('#backupCsv').onclick=downloadBackup;$('#backupAll').onclick=async()=>{try{const scope=state.scope,snapshot=await store.recoverySnapshot(scope);if(scope!==state.scope)throw Error('Account changed');window.DairyAISyncPolicy.downloadRecovery(snapshot,'collector');}catch(e){notification(e.message,true);}};$('#reviewIssues').onclick=showConflicts;
 $('#restoreCsv').onclick=()=>$('#restoreFile').click();$('#restoreFile').onchange=e=>{if(e.target.files[0])recoverBackup(e.target.files[0]);e.target.value=''};
 $('#addFarmer').onclick=registerModal;$('#machineHelp').onclick=()=>$('#csvFile').click();$('#csvFile').onchange=e=>{if(e.target.files[0])importCsv(e.target.files[0]);e.target.value=''};
 $('#historyByDay').onclick=()=>historyMode(false);$('#historyByFarmer').onclick=()=>historyMode(true);
 $('#collectorHistoryRoll').oninput=historyChoices;
 $('#collectorHistoryRoll').onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();clearTimeout(historyRollTimer);const exact=DairyAIRegister486.rollMatches(state.directory,e.target.value);if(exact.length===1)void farmerHistory(exact[0].id);}};
 $('#collectorHistoryChoices').onclick=e=>{const b=e.target.closest('[data-history-farmer]');if(b)void farmerHistory(Number(b.dataset.historyFarmer));};
 for(const id of ['collectorHistoryStart','collectorHistoryEnd'])$('#'+id).onchange=()=>{if(state.historyFarmer)void farmerHistory(state.historyFarmer);};
 $('#collectorFarmerHistoryRows').onclick=e=>{const b=e.target.closest('[data-edit-today]'),row=b&&state.farmerHistoryRows?.[Number(b.dataset.historyIndex)];if(row){state.date=row.collection_date;state.shift=row.shift;$('#collectDate').value=state.date;document.querySelectorAll('[data-shift]').forEach(x=>x.classList.toggle('active',x.dataset.shift===state.shift));state.todayKey='';state.todayProgress=null;void editFromToday(state.historyFarmer,row.milk_type);}};
 $('#v487OpenMilkRegister').hidden=true;$('#v487OpenMilkRegister').onclick=()=>{state.returnToHistory=false;state.v492DayRegister=true;setCollectorView('milk');resetRoll();};
 $('#todayRefresh').onclick=()=>state.historyMode&&state.historyFarmer?void farmerHistory(state.historyFarmer):void refreshToday(true);$('#todaySearch').oninput=()=>{state.historyPage=0;renderToday();};
 document.querySelectorAll('[data-today-filter]').forEach(b=>b.onclick=()=>{state.todayFilter=b.dataset.todayFilter;state.historyPage=0;document.querySelectorAll('[data-today-filter]').forEach(x=>x.classList.toggle('active',x===b));renderToday();});
 $('#todayRecords').onclick=e=>{
   const edit=e.target.closest('[data-edit-today]');if(edit){void editFromToday(Number(edit.dataset.editToday),edit.dataset.editMilkType);return;}
   const toggle=e.target.closest('[data-toggle-today]');if(toggle){const id=Number(toggle.dataset.toggleToday);if(state.todayExpanded.has(id))state.todayExpanded.delete(id);else state.todayExpanded.add(id);renderToday();}
 };
 $('#keypad').onclick=e=>{const n=e.target.closest('[data-num]');if(n)keypad(n.dataset.num)};
 if(!state.reconnectWired){wireReconnect();state.reconnectWired=true;
   const keepVisible=()=>{const app=$('.collectorApp'),input=document.activeElement;if(!app)return;const h=window.visualViewport?.height||window.innerHeight;const typing=!!input?.matches('#rows input,#farmerSearch')&&h<560;app.classList.toggle('v471-typing',typing);if(typing){requestAnimationFrame(()=>{if(input!==document.activeElement)return;const rect=input.getBoundingClientRect(),top=window.visualViewport?.offsetTop||0,bar=app.querySelector('.mobileHead'),contentTop=Math.max(top,bar?.getBoundingClientRect().bottom||top);if(rect.bottom>top+h-12||rect.top<contentTop+5)input.scrollIntoView({block:'nearest',inline:'nearest',behavior:'instant'});});}};
   window.visualViewport?.addEventListener('resize',keepVisible);window.addEventListener('resize',keepVisible);document.addEventListener('focusin',keepVisible);document.addEventListener('focusout',()=>requestAnimationFrame(keepVisible));
 }updateOnline();
 $('#rows').addEventListener('focusout',e=>{const input=e.target.closest('[data-litre]');if(input)showVagueFeedback(Number(input.dataset.index));});$('#rows').addEventListener('keydown',gridKeys);$('#rows').addEventListener('focusin',e=>{const x=e.target.closest('[data-cell]');if(x)selectCell(x.dataset.index,x.dataset.col)});$('#rows').addEventListener('input',e=>{if(e.target.matches('[data-litre],[data-fat],[data-snf]')){const row=state.rows[Number(e.target.dataset.index)];if(row){if(row.localState==='syncing'||row.localState==='review'||pendingFor(row)?.sync_attempted||!editable(row)){e.target.value=e.target.matches('[data-fat]')?(row.draftFat??''):e.target.matches('[data-snf]')?(row.draftSnf??''):(row.draft??'');return;}if(e.target.matches('[data-fat]'))row.draftFat=e.target.value;else if(e.target.matches('[data-snf]'))row.draftSnf=e.target.value;else row.draft=e.target.value;row.dirty=true;row.error='';trackDraftWrite(row);paintStatus(Number(e.target.dataset.index));updateTotal();updateStats();paintCollectorQuickRate(Number(e.target.dataset.index));showVagueFeedback(Number(e.target.dataset.index));}}});$('#rows').addEventListener('click',e=>{
   const choice=e.target.closest('[data-pickfarmer]');if(choice){
     const i=Number(choice.dataset.pickfarmer);void pickRoll(state.rows[i]?.id);return;
   }
   if(e.target.closest('[data-close-farmer]')){$('.collectorApp')?.classList.remove('show-keypad');if(state.returnToHistory){state.returnToHistory=false;document.activeElement?.blur();setCollectorView('today');requestAnimationFrame(()=>window.scrollTo(0,state.historyReturnScroll||0));}else resetRoll();return;}
   const share=e.target.closest('[data-share-farmer]');if(share){
     const id=Number(share.dataset.shareFarmer);
     const farmer=state.directory.find(f=>Number(f.id)===id)||state.rows.find(f=>Number(f.id)===id);
     if(!farmer)return notification('शेतकरी सापडला नाही. यादी रिफ्रेश करा.',true);
     if(!navigator.onLine)return notification('WhatsApp लिंक तयार करण्यासाठी मोबाइल डेटा सुरू करा. दूध नोंदी फोनमध्ये सुरक्षित आहेत.',true);
     if(share.disabled)return;
     share.disabled=true;share.textContent='लिंक तयार करत आहोत…';
     void collectorFarmerShare(farmer).finally(()=>{if(share.isConnected){share.disabled=false;share.textContent='◉ WhatsApp लिंक पाठवा';}});
     return;
   }
   if(e.target.closest('[data-toggle-keypad]')){$('.collectorApp')?.classList.toggle('show-keypad');return;}
   if(e.target.closest('[data-save-farmer]')){saveActive(true);return;}
   const feedChoice=e.target.closest('[data-pickfeed]');if(feedChoice){void feedModal(state.rows[Number(feedChoice.dataset.pickfeed)]);return;}
   const x=e.target.closest('[data-feed]');if(x)void feedModal(state.rows[Number(x.dataset.index)]);
 });$('#feedRows').addEventListener('click',e=>{const b=e.target.closest('[data-feed-farmer]');if(!b)return;const id=Number(b.dataset.feedFarmer);const farmer=(state.directory.length?state.directory:state.rows).find(f=>Number(f.id)===id);void feedModal(farmer);});}
 async function start(){
   if(demo){state.center={id:1,name:'लोणी केंद्र'};state.directory=structuredClone(sample);shell();setCollectorView('home');state.rowsKey=state.date+'|'+state.shift;state.rows=overlaySaved(structuredClone(sample));renderRows();void refreshToday();return;}
   root.innerHTML='<div class="loginShell"><h1>दूध संकलक</h1><p role="status">खाते उघडत आहोत…</p></div>';
   // No offline database work is required for first-time PIN setup.
   if(!state.token&&!collectorUseFullLogin){
     if(await window.DairyAIActivation?.check(root,'collector',()=>login()))return;
   }
   if(window.DairyAISession)state.token=await window.DairyAISession.resume()||null;
   if(!state.token){login();return;}
   window.DairyAIActivation?.suppressCollectorInstall?.();
   try{await initializeCache();state.cacheAvailable=true;}catch(e){state.cacheAvailable=false;state.storageError=e.message;}
   const cached=await cachedDevice();let verified=null;
   if(navigator.onLine===false){
     const approved=cached&&store.scopeId(cached)===sessionStorage.getItem('dairyai-v312-approved-scope');
     if(approved&&state.cacheAvailable){loadDevice(cached);state.server='unreachable';shell();setCollectorView('home');await load();notification('फोनवरील शेतकरी यादी उघडली. इंटरनेट आल्यावर नोंदी आपोआप पाठवल्या जातील.');}
     else{login('ऑफलाइन वापरासाठी या फोनवरील मंजूर सत्र उपलब्ध नाही. इंटरनेट जोडून पुन्हा उघडा.');}
     return;
   }
   try{
     verified=await api('/api/v3/me');
     if(verified.role!=='COLLECTOR')throw Object.assign(Error('हा स्क्रीन फक्त दूध संकलकासाठी आहे'),{status:403});
     const device=await onlineBootstrap();
     loadDevice(device);sessionStorage.setItem('dairyai-v312-approved-scope',state.scope);
     shell();setCollectorView('home');await load();
     if(state.cacheAvailable)store.askForDurableStorage().catch(()=>{});
     void syncAllQueues();
   }catch(e){
     if(window.DairyAIActivation?.isPendingBilling(e)){window.DairyAIActivation.pendingBilling(root,'collector',start,async()=>{await window.DairyAISession?.logout();state.token=null;sessionStorage.removeItem('dairyai-collector-token');login();});return;}
     if(e.status===401||e.status===403){window.DairyAISession?.clear();state.token=null;sessionStorage.removeItem('dairyai-collector-token');sessionStorage.removeItem('dairyai-v312-approved-scope');login(e.status===401?'सत्र संपले. PIN टाकून पुन्हा लॉगिन करा.':e.message);return;}
     const approved=verified ? (cached && verified.user_id===cached.user_id && verified.dairy_id===cached.dairy_id)
       : (cached && store.scopeId(cached)===sessionStorage.getItem('dairyai-v312-approved-scope'));
     if(approved&&state.cacheAvailable){loadDevice(cached);state.server='unreachable';shell();setCollectorView('home');await load();notification('सर्व्हर बंद आहे. फोनवर ऑफलाइन काम सुरू ठेवता येईल.');}
     else {login('सर्व्हर उपलब्ध नाही; या फोनवर आधीची सुरक्षित सत्र-ओळख सापडली नाही.');}
     if(state.scope&&state.token)scheduleMilkSync(5000);
   }
 }
 async function load(append=false){
   ++state.localSearchSeq;
   const selectedFarmerId=state.rows[state.active]?.id;
   if(!append){state.cursor=null;state.offlineOffset=0;}
   const sequence=++state.requestSeq,contextKey=state.date+'|'+state.shift,query=state.term;
   if(state.searchAbort)state.searchAbort.abort();state.searchAbort=new AbortController();
   try{
     state.loading=true;let rows=[],retrieved=false;
     if(demo){rows=sample.filter(r=>matches(r,state.term));state.lastLatency=0;state.cursor=null;}
     else if(navigator.onLine&&state.token&&!state.authRequired&&state.server!=='unreachable'){
       const params=new URLSearchParams({collection_date:state.date,shift:state.shift,limit:'50'});
       if(state.term)params.set('q',state.term);
       if(append&&state.cursor&&!String(state.cursor).startsWith('offline:'))params.set('cursor',state.cursor);
       try{
         const response=await api('/api/v3/collector/register?'+params,'GET',undefined,state.searchAbort.signal);
         rows=response.rows;state.cursor=response.next_cursor;retrieved=true;
         if(state.cacheAvailable)try{await store.saveRows(state.scope,state.date,state.shift,rows)}catch(e){state.storageError=e.message;}
       }catch(e){if(e.name==='AbortError'&&sequence!==state.requestSeq)return;
         if(e.status===401)state.authRequired=true;
         else if(e.status===403){notification('केंद्र/परवानगी बदलली आहे. व्यवस्थापकाला सांगा.',true);}
         else state.server='unreachable';
         if(!state.cacheAvailable||!transient(e))notification('यादी मिळाली नाही. इंटरनेट किंवा परवानगी तपासा.',true);
       }
     }
     if(sequence!==state.requestSeq||contextKey!==state.date+'|'+state.shift||query!==state.term)return;
     if(!retrieved&&!demo){
       const cached=state.cacheAvailable?await store.snapshots(state.scope,state.date,state.shift):[];
       state.historySnapshots=cached;state.historySnapshotKey=state.date+'|'+state.shift;const byId=new Map(cached.map(r=>[r.id,r]));
       const term=state.term.toLocaleLowerCase();
       const filtered=state.directory.filter(r=>matches(r,term));
       const offset=append?state.offlineOffset:0;
       rows=filtered.slice(offset,offset+50).map(r=>({...r,...byId.get(r.id)}));
       state.offlineOffset=offset+rows.length;
       state.cursor=state.offlineOffset<filtered.length?'offline:'+state.offlineOffset:null;
       state.lastLatency=null;
     }
     if(sequence!==state.requestSeq||contextKey!==state.date+'|'+state.shift||query!==state.term)return;
     if(state.cacheAvailable&&state.scope){await Promise.allSettled([...state.writes.values()]);await refreshLocal();}
     const merged=overlaySaved(rows);
     state.rowsKey=state.date+'|'+state.shift;state.rows=append?[...state.rows,...merged.filter(r=>!state.rows.some(x=>x.id===r.id))]:merged;
   if(!append)state.active=state.rows.findIndex(x=>x.id===selectedFarmerId);
   renderRows();updateOnline();
   }catch(e){if(e.name!=='AbortError')notification('यादी दाखवता आली नाही: '+e.message,true);}
   finally{if(sequence===state.requestSeq)state.loading=false;}
 }
 // Use the centre directory on every keystroke; no network search or history fetch.
 async function loadLocalSearch(append=false){
   if(!state.directory.length)return;
   const sequence=++state.localSearchSeq,scope=state.scope,key=state.date+'|'+state.shift;
   const selected=state.rows[state.active]?.id;
   if(!append)state.offlineOffset=0;
   const term=state.term.toLocaleLowerCase(),filtered=state.directory.filter(f=>matches(f,term));
   const offset=state.offlineOffset;
   const candidates=filtered.slice(offset,offset+50);
   state.offlineOffset+=candidates.length;state.cursor=state.offlineOffset<filtered.length?'local:'+state.offlineOffset:null;
   let snapshot=[],cacheRead=!state.cacheAvailable;
   if(state.cacheAvailable&&state.scope){try{snapshot=await store.snapshots(state.scope,state.date,state.shift);await refreshLocal();cacheRead=true;}catch(error){state.storageError=error.message;}}
   if(sequence!==state.localSearchSeq||scope!==state.scope||key!==state.date+'|'+state.shift)return;
   state.historySnapshots=snapshot;state.historySnapshotKey=state.date+'|'+state.shift;const byId=new Map(snapshot.map(r=>[r.id,r]));
   const progress=new Map((state.todayKey===state.date+'|'+state.shift?state.todayProgress?.farmers||[]:[]).map(f=>[f.farmer_id,f]));
   const rows=candidates.map(f=>{
     const day=progress.get(f.id),remote=day?.entries?.find(e=>e.milk_type===(f.milk_category==='BUFFALO'?'buffalo':'cow'))||day?.entries?.[0],cached=byId.get(f.id);
     const entry=remote&&!(cached?.collection_id===remote.id&&(Number(cached.version)>Number(remote.version)||(Number(cached.version)===Number(remote.version)&&cached.editable===false&&remote.editable!==false)))?remote:null;
     return {...f,...byId.get(f.id),...(entry?{
       collection_id:entry.id,version:entry.version,status:entry.status,litres:entry.litres,
       collector_fat:entry.collector_fat??byId.get(f.id)?.collector_fat,
       collector_snf:entry.collector_snf??byId.get(f.id)?.collector_snf,editable:entry.editable,fat:entry.fat,snf:entry.snf,rate:entry.rate,amount:entry.amount,milk_type:entry.milk_type
     }:{}),...(state.todayKey===state.date+'|'+state.shift&&state.todayProgress?.locked?{editable:false}:{})};
   });
   if(sequence!==state.localSearchSeq||scope!==state.scope||key!==state.date+'|'+state.shift)return;
   const merged=overlaySaved(rows);
   state.rowsKey=state.date+'|'+state.shift;state.rows=append?[...state.rows,...merged.filter(f=>!state.rows.some(r=>r.id===f.id))]:merged;
   if(!append)state.active=state.rows.findIndex(r=>r.id===selected);
   renderRows();return cacheRead;
 }
 async function refreshToday(force=false){
   if(!state.scope&&!demo)return;
   v486CollectorProgress();
   const key=state.date+'|'+state.shift,scope=state.scope;
   if(state.todayBusy){if(force)state.todayRefreshPending=true;return;}
   if(demo){state.todayProgress={farmers:state.directory.map(f=>({farmer_id:f.id,code:f.code,name:f.name,entries:sample.filter(r=>r.id===f.id&&r.collection_id).map(r=>({id:r.collection_id,litres:r.litres,status:r.status,version:r.version,milk_type:'cow',editable:true}))}))};state.todayKey=key;renderToday();return;}
   if(!navigator.onLine||!state.token||state.authRequired){renderToday();return;}
   if(!force&&state.todayKey===key&&state.todayProgress)return;
   state.todayBusy=true;
   try{
     const result=await api('/api/v3/collector/shift/progress?'+new URLSearchParams({collection_date:state.date,shift:state.shift}));
     if(scope!==state.scope||key!==state.date+'|'+state.shift)return;
     state.todayProgress=result;state.todayKey=key;state.v527ProgressScope=scope;state.todayError='';
     // Store center-scoped authoritative status and values for this date/shift.
     if(state.cacheAvailable){const directory=new Map(state.directory.map(f=>[f.id,f]));const cached=result.farmers.map(f=>{const known=directory.get(f.farmer_id)||{},e=f.entries.find(x=>x.milk_type===(known.milk_category==='BUFFALO'?'buffalo':'cow'))||f.entries[0];return {...known,id:f.farmer_id,code:f.code,name:f.name,collection_id:e?.id,version:e?.version,status:e?.status,litres:e?.litres,collector_fat:e?.collector_fat,collector_snf:e?.collector_snf,fat:e?.fat,snf:e?.snf,rate:e?.rate,amount:e?.amount,created_at:e?.created_at,milk_type:e?.milk_type,editable:!result.locked&&(!e||e.editable)};});try{await store.saveRows(state.scope,result.date,result.shift,cached);}catch(error){state.storageError=error.message;}}
     if(key===state.date+'|'+state.shift){renderToday();renderRecent();}
   }catch(error){state.todayError=state.cacheAvailable&&transient(error)?'': 'सध्याची स्थिती मिळाली नाही. पुन्हा प्रयत्न करा.';renderToday();}
   finally{state.todayBusy=false;if(state.todayRefreshPending){state.todayRefreshPending=false;void refreshToday(true);}}
 }
 function closeDayRegister(){state.v492DayRegister=false;state.returnToHistory=false;setCollectorView('today','back');}
 let historyRollTimer=0;
 function closeFarmerRegister(){clearTimeout(historyRollTimer);$('#v504CollectorName').textContent='';$('#v486FarmerProgress').replaceChildren();$('#v471FarmerHistory')?.classList.remove('v502-farmer-open');state.historyFarmer=null;++state.farmerHistorySeq;$('#collectorHistoryRoll').value='';$('#collectorFarmerHistoryRows').replaceChildren();$('#collectorFarmerHistoryRows').inert=false;$('#collectorFarmerHistoryRows').classList.remove('v504-roll-pending');$('#collectorFarmerHistoryRows')._v504HasDrafts=null;$('#collectorFarmerRegisterBack').hidden=true;$('#collectorHistoryRoll').focus();if(typeof v521CollectorMotion==='function')v521CollectorMotion('back');}
 function stepCollectorDay(delta){if(state.savingEntry)return;const input=$('#collectDate'),day=new Date(state.date+'T00:00:00Z');day.setUTCDate(day.getUTCDate()+delta);const next=day.toISOString().slice(0,10);if(next>now())return;input.value=next;input.dispatchEvent(new Event('change',{bubbles:true}));}
 function updateCollectorDay(){const b=$('#collectorNextDay');if(b)b.disabled=state.date>=now();}
 function historyMode(byFarmer){
   state.historyMode=byFarmer;$('#v471FarmerHistory').hidden=!byFarmer;$('#v471DayHistory').hidden=byFarmer;
   $('#historyByDay').classList.toggle('active',!byFarmer);$('#historyByFarmer').classList.toggle('active',byFarmer);
   $('.controls').hidden=byFarmer;
   if(byFarmer&&!$('#collectorHistoryStart').value){const n=Number(state.date.slice(8));$('#collectorHistoryStart').value=state.date.slice(0,8)+(n<=10?'01':n<=20?'11':'21');const [y,m]=state.date.split('-').map(Number),last=new Date(y,m,0).getDate();$('#collectorHistoryEnd').value=state.date.slice(0,8)+String(n<=10?10:n<=20?20:last).padStart(2,'0');}
   if(byFarmer)historyChoices();
   if(typeof v521CollectorMotion==='function'&&state.view==='today')v521CollectorMotion();
 }
 function historyChoices(){
   clearTimeout(historyRollTimer);
   const q=$('#collectorHistoryRoll').value,choices=$('#collectorHistoryChoices'),host=$('#collectorFarmerHistoryRows'),name=$('#v504CollectorName'),exact=DairyAIRegister486.rollMatches(state.directory,q);
   const current=state.directory.find(f=>f.id===state.historyFarmer),same=exact.length===1&&exact[0].id===state.historyFarmer;
   if(current){host.inert=!same;host.classList.toggle('v504-roll-pending',!same);}
   name.textContent=exact.length===1?exact[0].name:current?'रोल तपासा':'';
   if(!q){choices.innerHTML='';return;}
   choices.innerHTML=state.directory.filter(f=>matches(f,q)).slice(0,7).map(f=>`<button type="button" data-history-farmer="${f.id}" class="v471-history-choice">${esc(f.code)} · ${esc(f.name)}</button>`).join('');
   if(exact.length===1&&!same)historyRollTimer=setTimeout(()=>{if($('#collectorHistoryRoll').value===q)void farmerHistory(exact[0].id);},350);
   if(same)choices.innerHTML='';
 }
 async function farmerHistory(id){
   clearTimeout(historyRollTimer);const f=state.directory.find(x=>x.id===id);if(!f)return;
   const host=$('#collectorFarmerHistoryRows'),current=state.directory.find(x=>x.id===state.historyFarmer);
   if(current&&current.id!==id&&host._v504HasDrafts?.()){notification('आधी नोंदी जतन करा',true);$('#collectorHistoryRoll').value=current.code;$('#v504CollectorName').textContent=current.name;host.inert=false;host.classList.remove('v504-roll-pending');$('#collectorHistoryChoices').innerHTML='';return;}
   const start=$('#collectorHistoryStart').value,end=$('#collectorHistoryEnd').value;
   if(!start||!end||start>end||(Date.parse(end)-Date.parse(start))>34*86400000)return notification('१ ते ३५ दिवस निवडा',true);
   state.historyFarmer=id;$('#v471FarmerHistory').classList.add('v502-farmer-open');$('#collectorFarmerRegisterBack').hidden=true;state.farmerHistoryPage=0;$('#collectorHistoryRoll').value=f.code;$('#collectorHistoryChoices').innerHTML='';
   host._v504HasDrafts=null;host.inert=false;host.classList.remove('v504-roll-pending');$('#v504CollectorName').textContent=f.name;const seq=state.farmerHistorySeq=(state.farmerHistorySeq||0)+1;host.textContent='नोंदी येत आहेत…';
   if(typeof v521CollectorMotion==='function')v521CollectorMotion();
   try{
     if(demo){state.farmerHistoryRows=[];}
     else if(navigator.onLine){const data=await api('/api/v3/collections?'+new URLSearchParams({start,end,farmer_id:id,limit:'150'}));if(seq!==state.farmerHistorySeq)return;state.farmerHistoryRows=data.rows.filter(r=>Number(r.center_id)===Number(state.center.id));const locks=await api('/api/v3/register/locked?'+new URLSearchParams({start,end}));if(seq!==state.farmerHistorySeq)return;state.v486Locks=locks.periods;}
     else {host.textContent='संपूर्ण टर्म पाहण्यासाठी इंटरनेट जोडा. दिनांकानुसार फोनवरील नोंदी पाहू शकता.';return;}
     state.farmerHistoryRows.sort((a,b)=>b.collection_date.localeCompare(a.collection_date)||a.shift.localeCompare(b.shift));
     paintFarmerHistory();
   }catch(e){if(seq===state.farmerHistorySeq)host.textContent=e.message;}
 }
 function paintFarmerHistory(){
   const rows=state.farmerHistoryRows||[],page=state.farmerHistoryPage||0,host=$('#collectorFarmerHistoryRows');
   host.innerHTML=registerHead()+rows.filter(e=>e.state!=='CANCELLED'&&e.status!=='CANCELLED').map(e=>singleRow({id:state.historyFarmer,code:e.collection_date.slice(8)+'/'+e.collection_date.slice(5,7),name:e.shift==='morning'?'सकाळ':'संध्याकाळ'},{...e,fat:e.fat??e.collector_fat,snf:e.snf??e.collector_snf},false)).join('');
   $('#collectorFarmerHistoryPager').replaceChildren();$('#collectorFarmerHistoryPager').hidden=true;

 }
 async function editFromToday(farmerId,milkType){
   const progress=(state.todayProgress?.farmers||[]).find(f=>f.farmer_id===farmerId);
   const selected=progress?.entries?.find(e=>e.milk_type===milkType)||progress?.entries?.[0];
   if(selected&&!selected.editable)return notification('मालकाने अंतिम केलेली किंवा दुसऱ्या संकलकाची नोंद बदलता येत नाही.',true);
   const farmer=state.directory.find(f=>f.id===farmerId);
   if(!farmer)return notification('शेतकरी यादीमध्ये सापडला नाही. पुन्हा तपासा.',true);
   state.returnToHistory=true;state.historyReturnScroll=window.scrollY;state.term=String(farmer.code);setCollectorView('milk');$('#farmerSearch').value=state.term;
   await pickRoll(farmerId,milkType);
 }
 function buildTodayGroups(){
   const directory=new Map(state.directory.map(f=>[Number(f.id),f]));
   const fresh=state.todayKey===state.date+'|'+state.shift ? (state.todayProgress?.farmers||[]) : [];
   const groups=new Map();
   const ensure=(id,code,name)=>{
     id=Number(id);if(!Number.isSafeInteger(id)||id<=0)return null;
     if(!groups.has(id)){const known=directory.get(id)||{};groups.set(id,{id,code:code||known.code||'',name:name||known.name||'',milk:new Map(),feed:[],last:0});}
     return groups.get(id);
   };
   const milkKey=x=>String(x.milk_type||'cow');
   for(const farmer of fresh){const group=ensure(farmer.farmer_id,farmer.code,farmer.name);if(!group)continue;
     for(const e of farmer.entries||[]){const m={type:'milk',milk_type:milkKey(e),state:e.status==='RECEIVED'?'sent':'final',delivery_state:e.delivery_state,pending_review:e.pending_review,id:e.id,version:e.version,volume_baseline:e.volume_baseline,litres:e.litres,fat:e.fat??e.collector_fat,snf:e.snf??e.collector_snf,rate:e.rate,amount:e.amount,editable:!!e.editable,created_at:e.created_at};
       group.milk.set(milkKey(e),m);group.last=Math.max(group.last,Date.parse(e.created_at||'')||0);
     }
     for(const sale of farmer.feed_sales||[]){group.feed.push({type:'feed',...sale});group.last=Math.max(group.last,Date.parse(sale.created_at||'')||0);}
   }
   // Fallback if offline: show the cached server values without claiming they are newly synced.
   for(const row of [...(state.historySnapshotKey===state.date+'|'+state.shift?state.historySnapshots||[]:[]),...(state.rowsKey===state.date+'|'+state.shift?state.rows:[])]){if(!row.collection_id)continue;const g=ensure(row.id,row.code,row.name);if(!g)continue;
     const key=milkKey({milk_type:row.milk_type||((row.milk_category||'').startsWith('BUFFALO')?'buffalo':'cow')});
     if(!g.milk.has(key)||Number(row.version||0)>Number(g.milk.get(key).version||0))g.milk.set(key,{type:'milk',milk_type:key,state:!editable(row)?'final':'sent',delivery_state:row.delivery_state,id:row.collection_id,version:row.version,created_at:row.created_at,litres:row.litres,fat:row.fat??row.collector_fat,snf:row.snf??row.collector_snf,rate:row.rate,amount:row.amount,editable:editable(row)});g.last=Math.max(g.last,Date.parse(row.created_at||'')||0);
   }
   for(const p of state.queueItems.filter(x=>x.collection_date===state.date&&x.shift===state.shift)){
     const g=ensure(p.farmer_id,p.code,p.name);if(!g)continue;
     const key=milkKey(p);if(g.milk.has(key)&&!g.milk.get(key).editable)continue;g.milk.set(key,{type:'milk',milk_type:key,state:p.status==='REVIEW'?'review':'local',pendingKey:p.key,created_at:p.updated_at||p.created_at,canDelete:!p.sync_attempted&&!p.retry_count&&p.status==='QUEUED',litres:p.quantity_litres,fat:p.collector_fat,snf:p.collector_snf,editable:p.status!=='REVIEW'});
     g.last=Math.max(g.last,Date.parse(p.updated_at||'')||Date.now());
   }
   for(const [id,d] of state.draftMap){if(d.collection_date!==state.date||d.shift!==state.shift)continue;
     const g=ensure(id,d.code,d.name);if(!g)continue;
     const key=milkKey(d);if(g.milk.has(key)&&!g.milk.get(key).editable)continue;g.milk.set(key,{type:'milk',milk_type:key,state:'draft',draftKey:d.key,canDelete:true,litres:d.quantity_litres,fat:d.collector_fat,snf:d.collector_snf,editable:true});g.last=Math.max(g.last,Date.now());
   }
   return [...groups.values()].filter(g=>g.milk.size||g.feed.length).sort((a,b)=>b.last-a.last||String(a.code).localeCompare(String(b.code),'en',{numeric:true}));
 }
 function pager(id,page,total,change){
   const host=$(id);if(!host)return;const pages=Math.max(1,Math.ceil(total/pageSize));host.innerHTML=pages===1?'':`<button type="button" data-step="-1" ${page===0?'disabled':''}>‹ मागे</button><span>${page+1} / ${pages}</span><button type="button" data-step="1" ${page>=pages-1?'disabled':''}>पुढे ›</button>`;
   host.onclick=e=>{const b=e.target.closest('[data-step]');if(b&&!b.disabled)change(page+Number(b.dataset.step));};
 }
 function singleRow(g,e,editing=false){
   const tag=editing?'button':'div',attrs=editing?` type="button" data-edit-today="${g.id}" data-edit-milk-type="${esc(e.milk_type)}" aria-label="${esc(g.name)} दूध नोंद बदला"`:'';
   return `<div class="v486-row-wrap"><${tag}${attrs} class="v471-single-row ${(e.volume_baseline!=null&&Math.abs(Number(e.litres)-Number(e.volume_baseline))>=10)||DairyAIRegister486.quality('fat',e.fat)||DairyAIRegister486.quality('snf',e.snf)?'v486-amber':''} ${editing?'v471-editable':''}"><strong>${esc(g.code)} · ${esc(g.name)}</strong><span>${qualityFmt(e.litres)}</span><span>${qualityFmt(e.fat)}</span><span>${qualityFmt(e.snf)}</span><span>${v511CollectorMoneyNumber(e.rate)}</span><b>${v511CollectorMoneyNumber(e.amount)}</b></${tag}>${state.view==='today'?'':v486CollectorDeleteButton(g,e)}</div>`;
 }
 const registerHead=()=>'<div class="v471-single-row v471-register-head"><strong>रोल · शेतकरी</strong><span>लिटर</span><span>FAT</span><span>SNF</span><span>दर</span><span>रक्कम</span></div>';
 function v510CollectorStatus(e,sale=false){
   if(sale)return ['APPROVED','LEGACY'].includes(e.approval_status)?'<span class="v510-tick sent" title="मंजूर">✓</span>':'<span class="v510-tick" title="तपासणी बाकी">◷</span>';
   if(e.state==='review')return '<span class="v510-tick" title="नोंद तपासा">!</span>';
   if(e.state==='local'||e.pendingKey)return '<span class="v510-tick" title="फोनवर जतन · पाठवणे बाकी">◷</span>';
   return e.delivery_state==='SENT'&&!e.pending_review?'<span class="v510-tick sent double" title="शेतकऱ्याला संदेश नोंदवला"><i>✓</i><i>✓</i></span>':'<span class="v510-tick" title="सर्व्हरवर जतन">✓</span>';
 }
 function v510CollectorShort(name){const x=String(name||'—').trim().split(/\s+/);return x.length>2?x[0]+' '+x.at(-1):x.join(' ');}
 function v512CollectorMoneyHead(){return '<span class="v512-money-head"><span>₹/लि.</span><span aria-hidden="true"></span><span>एकूण ₹</span></span>'; }
 function v519CollectorFeedMoney(rate,amount){const f=v=>v==null||v===''?'—':'₹'+Number(Number(v).toFixed(1)).toLocaleString('en-IN',{maximumFractionDigits:1});return '<span class="v511-money"><span>'+f(rate)+'</span><i aria-hidden="true"></i><b>'+f(amount)+'</b></span>';}
 function v512CollectorMoneyPair(rate,amount){const a=v511CollectorMoneyNumber(amount),r=rate==null||rate===''||!Number.isFinite(Number(rate))?'—':Number(rate).toFixed(1);return '<span class="v511-money"><span title="'+(r==='—'?r:'₹'+Number(rate).toFixed(2)+'/L')+'">'+(r==='—'?r:'₹'+r)+'</span><i aria-hidden="true"></i><b title="'+(a==='—'?a:'₹'+Number(amount).toFixed(2))+'">'+a+'</b></span>'; }
 function v511CollectorMoneyNumber(value){return value==null||value===''||!Number.isFinite(Number(value))?'—':'₹'+Number(value).toFixed(1);}
 function renderRecent(){
   const host=$('#recent');if(!host)return;
   const rows=buildTodayGroups().flatMap(g=>[...g.milk.values()].filter(e=>e.state!=='draft').map(e=>({g,e}))).sort((a,b)=>(Date.parse(b.e.created_at||'')||0)-(Date.parse(a.e.created_at||'')||0)||Number(b.e.id||0)-Number(a.e.id||0)).slice(0,4).reverse();
   host.hidden=false;
   host.innerHTML=(rows.length?'<div class="v510-collector-ledger v511-collector-safe v518-recent">'+rows.map(({g,e},i)=>{
     const quote=e.rate==null?collectorPricing?.quote({farmer_id:g.id,collection_date:state.date,milk_type:e.milk_type,quantity:e.litres,fat:e.fat,snf:e.snf}):null;
     const deletable=e.delivery_state!=='SENT'?v486CollectorDeleteButton(g,e):'';
     return '<div class="v510-collector-row v512-age-'+(rows.length-1-i)+'" data-v510-milk="'+i+'" title="'+esc(g.name)+'"><span class="v511-recent-delete">'+deletable+'</span><button type="button" class="v511-collector-person" data-v510-milk="'+i+'" aria-label="'+esc(g.name)+'">'+esc(g.code)+' · '+esc(v510CollectorShort(g.name))+'</button><span>'+qualityFmt(e.litres)+'</span><span>'+qualityFmt(e.fat)+'</span><span>'+qualityFmt(e.snf)+'</span>'+v512CollectorMoneyPair(e.rate??quote?.rate_per_litre,e.amount??quote?.amount)+v510CollectorStatus(e)+'</div>';
   }).join('')+'</div>':'<small class="v487-empty-recent">अद्याप नोंदी नाहीत</small>');
   const scope=state.scope,day=state.date,shift=state.shift;
   host.onclick=event=>{if(event.target.closest('.v486-delete'))return;const b=event.target.closest('[data-v510-milk]'),item=b&&rows[Number(b.dataset.v510Milk)];if(!item||scope!==state.scope||day!==state.date||shift!==state.shift)return;const {g,e}=item;
    overlay('<header><strong>'+esc(g.code)+' · '+esc(g.name)+'</strong><button type="button" data-close>×</button></header><p>'+esc(qualityFmt(e.litres))+' लि. · FAT '+esc(qualityFmt(e.fat))+' · SNF '+esc(qualityFmt(e.snf))+'</p><p>दर '+(e.rate==null?'—':'₹'+Number(e.rate).toFixed(2))+' · रक्कम '+(e.amount==null?'—':'₹'+Number(e.amount).toFixed(2))+'</p>'+(e.editable&&e.state!=='review'?'<button type="button" class="saveBtn" id="v510CollectorEdit">दुरुस्ती</button>':'')+v486CollectorDeleteButton(g,e));
    $('#v510CollectorEdit')?.addEventListener('click',()=>{closeOverlay();void editFromToday(g.id,e.milk_type);});
   };
 }
 function renderToday(){
   const list=$('#todayRecords');if(!list)return;
   const groups=buildTodayGroups(),term=$('#todaySearch')?.value||'';
   const milk=groups.flatMap(g=>[...g.milk.values()].map(e=>({g,e}))),feed=groups.flatMap(g=>g.feed.map(e=>({g,e})));
   const rows=[...(state.todayFilter==='feed'?[]:milk),...(state.todayFilter==='milk'?[]:feed)].filter(({g})=>matches(g,term));
   state.historyPage=Math.min(state.historyPage||0,Math.max(0,Math.ceil(rows.length/pageSize)-1));
   const page=rows;
   $('#todayTotals').innerHTML=`<strong>${milk.length} दूध नोंदी · ${feed.length} पशुखाद्य विक्री</strong>`;
   list.innerHTML=(page.some(({e})=>e.type==='milk')?registerHead():'')+(page.map(({g,e})=>e.type==='milk'?singleRow(g,e,false):`<div class="v471-feed-row"><strong>${esc(g.code)} · ${esc(g.name)}</strong><span>${(e.items||[]).map(i=>esc(i.product_name)+' · '+esc(i.quantity)+' '+esc(i.unit||'')).join(', ')}</span><b>₹${fmt(e.total_amount,2)}${e.voided?' · रद्द':''}</b></div>`).join('')||'<p class="empty">या तारखेला नोंदी नाहीत.</p>');
   $('#historyPager').innerHTML='';$('#historyPager').hidden=true;
   if(!navigator.onLine&&!state.todayProgress)list.insertAdjacentHTML('afterbegin','<p class="feedNetworkTip">फोनवर जतन केलेल्या नोंदी दिसत आहेत.</p>');
   if(state.todayProgress?.feed_truncated)list.insertAdjacentHTML('afterbegin','<p class="todayError">संपूर्ण पशुखाद्य अहवाल मालकाकडे उपलब्ध आहे.</p>');
   if(state.todayError&&navigator.onLine)list.insertAdjacentHTML('afterbegin','<p class="todayError">'+esc(state.todayError)+'</p>');
   renderRecent();
 }
 function renderDirectory(){
   const host=$('#directoryRows');if(!host)return;
   const rows=state.directory.filter(f=>matches(f,$('#directorySearch')?.value)).sort((a,b)=>String(a.code).localeCompare(String(b.code),undefined,{numeric:true}));
   state.directoryPage=Math.min(state.directoryPage||0,Math.max(0,Math.ceil(rows.length/pageSize)-1));
   $('#farmerCount').textContent=rows.length+' शेतकरी';
   host.innerHTML=rows.map(f=>`<div class="v471-directory-row"><b>${esc(f.code)}</b><span><strong>${esc(f.name)}</strong><small>${esc(f.village||state.center?.name||'')}</small></span><button type="button" data-directory-share="${f.id}" aria-label="WhatsApp लिंक · ${esc(f.name)}">➤</button></div>`).join('')||'<p class="empty">शेतकरी सापडला नाही.</p>';
   $('#directoryPager').innerHTML='';$('#directoryPager').hidden=true;
 }
 async function pickRoll(id=null,milkType=null){
   const matchesNow=state.directory.filter(f=>matches(f,state.term));
   const chosen=id!=null?state.directory.find(f=>f.id===id):matchesNow.length===1?matchesNow[0]:null;
   if(!chosen)return notification('योग्य रोल नंबर किंवा नाव निवडा',true);
   state.term=String(chosen.code);$('#farmerSearch').value=state.term;
   const scope=state.scope,key=state.date+'|'+state.shift,query=state.term;
   const progress=state.v527ProgressScope===scope&&(state.todayKey===key||(state.todayProgress?.date===state.date&&state.todayProgress?.shift===state.shift&&Number(state.todayProgress?.center_id)===Number(state.center?.id)))?state.todayProgress:null;
   const known=progress?.farmers?.find(f=>Number(f.farmer_id)===Number(chosen.id));
   // Only a complete centre/shift snapshot may bypass a server read. Specific
   // milk types and ambiguous entries retain the original authoritative lookup.
   const trusted=state.cacheAvailable&&!!scope&&!state.authRequired&&known&&Array.isArray(known.entries)&&known.entries.length<=1&&!milkType;
   if(trusted||!navigator.onLine||demo){++state.requestSeq;state.searchAbort?.abort();state.loading=false;const read=await loadLocalSearch();if(trusted&&!read&&navigator.onLine&&state.token&&scope===state.scope&&key===state.date+'|'+state.shift&&query===state.term)await load();}
   else if(state.token)await load();else await loadLocalSearch();
   if(scope!==state.scope||key!==state.date+'|'+state.shift||query!==state.term||state.view!=='milk')return;
   const found=state.rows.filter(f=>f.id===chosen.id);
   if(!milkType&&(found.length>1||known?.entries?.length>1))return notification('दूध प्रकार निवडण्यासाठी सर्व नोंदी उघडा',true);
   const i=state.rows.findIndex(f=>f.id===chosen.id&&(!milkType||(f.milk_type||(f.milk_category==='BUFFALO'?'buffalo':'cow'))===milkType));
   if(i<0)return notification('शेतकरी उपलब्ध नाही',true);
   state.active=i;state.col=1;const row=state.rows[i],pending=pendingFor(row)||state.draftMap.get(row.id);if(pending&&pending.milk_type&&row.milk_type&&pending.milk_type!==row.milk_type){row.localState='review';}renderRows();if(canEdit(row))focusGrid(i,1);
 }
 function resetRoll(){
   state.active=-1;state.term='';state.rowPage=0;$('#farmerSearch').value='';if($('#v518NameSearch')){const b=$('#v518NameSearch');b.dataset.byName='0';b.textContent='नाव';b.setAttribute('aria-label','शेतकरी नावाने शोधा');}window.DairyAIEntryKeys?.setRollSearch($('#farmerSearch'),false);renderRows();$('#farmerSearch').focus();void loadLocalSearch();
 }
 function feedFarmers(){
   const term=state.feedTerm.toLocaleLowerCase();
   return (state.directory.length?state.directory:state.rows).filter(f=>matches(f,term));
 }
 function renderFeedFarmers(){
   const list=$('#feedRows');if(!list)return;
   const rows=feedFarmers();state.feedPage=Math.min(state.feedPage||0,Math.max(0,Math.ceil(rows.length/pageSize)-1));
   list.innerHTML=rows.slice(state.feedPage*pageSize,(state.feedPage+1)*pageSize).map(f=>`<button type="button" class="farmerPick feedFarmerItem" data-feed-farmer="${Number(f.id)}"><b class="farmer-number">${esc(f.code)}</b><span class="farmer-identity"><strong>${esc(f.name)}</strong><small>पशुखाद्य विक्री नोंदवा</small></span><span class="pick-arrow">›</span></button>`).join('')||'<div class="empty">या केंद्रात शेतकरी सापडला नाही</div>';
   pager('#feedPager',state.feedPage,rows.length,p=>{state.feedPage=p;renderFeedFarmers()});
 }
 function baselineKey(f){return f.id+':'+(f.milk_category==='BUFFALO'?'buffalo':'cow');}
 function vagueFor(row,quantity){
   const avg=state.baselines.get(baselineKey(row)), value=Number(quantity);
   if(!Number.isFinite(value)||value<=0)return null;
   const difference=Math.abs(value-avg);
   return Number.isFinite(avg)&&difference>=10?{average:avg,difference}:value>200?{large:true}:null;
 }
 function showVagueFeedback(index){
   const row=state.rows[index];if(!row)return;
   const warning=vagueFor(row,row.draft??row.litres);
   const field=$(`[data-row="${index}"] [data-litre]`),note=$(`[data-row="${index}"] .vagueHint`);
   field?.classList.toggle('vague-volume',!!warning);
   if(note){note.hidden=!warning;note.textContent=warning?(warning.large?'⚠ मोठे दूध प्रमाण · तपासा; तरीही जतन करता येईल.':`⚠ असामान्य दूध प्रमाण: मागील ३ समान पाळींची सरासरी ${warning.average.toFixed(2)} लि.; फरक ${warning.difference.toFixed(2)} लि. नोंद तपासा; तरीही जतन करता येईल.`):'';}
 }
 async function loadBaselines(){
   if(!state.scope)return;
   const cacheKey='dairyai-quantity-v1:'+state.scope+':'+state.date+':'+state.shift;
   const requestedDay=state.date,requestedShift=state.shift;
   try{const prior=JSON.parse(localStorage.getItem(cacheKey)||'[]');state.baselines=new Map(prior.map(x=>[x.farmer_id+':'+x.milk_type,Number(x.average_litres)]));}
   catch{state.baselines=new Map()}
   renderToday();if(state.active>=0)showVagueFeedback(state.active);
   if(demo||!navigator.onLine||!state.token)return;
   try{
     const params=new URLSearchParams({collection_date:requestedDay,shift:requestedShift});
     const response=await api('/api/v3/collector/collections/quantity-baselines?'+params);
     if(state.date!==requestedDay||state.shift!==requestedShift)return;
     state.baselines=new Map((response.baselines||[]).map(x=>[x.farmer_id+':'+x.milk_type,Number(x.average_litres)]));
     try{localStorage.setItem(cacheKey,JSON.stringify(response.baselines||[]));}catch{}
     renderToday();if(state.active>=0)showVagueFeedback(state.active);
   }catch(_ignored){/* advisory warning is optional and never blocks the entry */}
 }
 function collectorQualityIssues(args,basis){const issues=window.DairyAIOfflinePricing?.qualityIssues(args.purpose==='SALE'?collectorPricing?.current():null,args,basis)||{};
   if(args.purpose!=='SALE')for(const key of ['fat','snf'])if(args[key]==null||String(args[key]).trim()==='')delete issues[key];
   return issues;}
 function collectorQualityGuard(args,basis){const issues=collectorQualityIssues(args,basis);if(Object.keys(issues).length)throw Error(window.DairyAIOfflinePricing.qualityMessage(issues));}
 function rowQualityArgs(row,fat=row.draftFat??row.collector_fat,snf=row.draftSnf??row.collector_snf){return {collection_date:state.date,milk_type:row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'),fat,snf};}
 function paintCollectorQuickRate(index){
   const row=state.rows[index],host=$(`[data-row="${index}"] [data-quick-rate]`);if(!row||!host)return;
   const args={farmer_id:row.id,collection_date:state.date,milk_type:row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'),quantity:row.draft??row.litres,fat:row.draftFat??row.collector_fat,snf:row.draftSnf??row.collector_snf};
   const issues=collectorQualityIssues(args),invalid=Object.keys(issues).filter(k=>args[k]!=null&&String(args[k])!=='');
   const active=$('[data-row="'+index+'"]');window.DairyAIOfflinePricing?.markQuality({fat:active?.querySelector('[data-fat]'),snf:active?.querySelector('[data-snf]')},issues);
   const save=active?.querySelector('[data-save-farmer]');if(save)save.disabled=!editable(row)||state.savingEntry||Object.keys(issues).length>0;
   host.classList.toggle('v515-quality-error',invalid.length>0);
   if(invalid.length){host.hidden=false;host.textContent=window.DairyAIOfflinePricing.qualityMessage(Object.fromEntries(invalid.map(k=>[k,issues[k]])));return;}
   if(![args.quantity,args.fat,args.snf].every(v=>Number(v)>0)){host.hidden=!(Number(args.quantity)>0);host.textContent='FAT / SNF पडताळणी बाकी';return;}
   const cached=collectorLocalQuote(args);host.hidden=false;
   host.textContent=cached?'अंदाज · दर ₹'+Number(cached.rate_per_litre).toFixed(2)+'/लि. · ₹'+Number(cached.amount).toFixed(2):'दर पडताळणी बाकी';
 }
 function renderRows(){
   const list=state.view==='feed'?$('#feedRows'):$('#rows');if(!list)return;
   if(['home','milk-hub','sales-hub'].includes(state.view)){updateStats();return;}
   if(state.view==='today'){renderToday();return;}
   if(state.view==='farmers'){renderDirectory();return;}
   if(state.view==='feed')return;
   if(state.view==='sales')return;
   // Keep all farmers in the register but never expose/edit their litres until selected.
   list.innerHTML=state.rows.map((r,i)=>{
     if(state.active>=0?i!==state.active:!state.term||i<(state.rowPage||0)*pageSize||i>=((state.rowPage||0)+1)*pageSize)return '';
     const [label,kind]=localLabel(r),selected=i===state.active;
     const status=`<span class="rstatus ${kind}" id="rs-${i}" title="${esc(r.error||label)}" aria-live="polite">${esc(r.error?'⚠ '+r.error:label)}</span>`;
     if(!selected)return `<div class="rrow farmer-choice" data-row="${i}">
       <button type="button" class="farmerPick" data-pickfarmer="${i}" aria-label="रोल ${esc(r.code)} · ${esc(r.name)} निवडा">
        <span class="farmer-number">${esc(r.code)}</span><span class="farmer-identity"><strong>${esc(r.name)}</strong><small>${r.milk_category==='BUFFALO'?'म्हैस':'गाय'}</small></span>
        ${status}<span class="pick-arrow">›</span></button></div>`;
     if(!canEdit(r))return `<div class="v471-readonly"><button type="button" data-close-farmer>‹ मागे</button>${registerHead()}${singleRow(r,{litres:r.litres,fat:r.fat??r.collector_fat,snf:r.snf??r.collector_snf,rate:r.rate,amount:r.amount})}<p>${editable(r)?'स्थानिक नोंद तपासा':'ही नोंद येथे बदलता येत नाही.'}</p></div>`;
     const verified=!!(r.collection_id&&!['queued','draft','syncing','review'].includes(r.localState));
     return `<div class="rrow farmer-selected" data-row="${i}">
      <div class="selectedFarmerHeader"><button type="button" data-close-farmer class="backToFarmers">← यादी</button>
        <div class="farmer-identity"><strong>रोल ${esc(r.code)} · ${esc(r.name)}</strong><small></small></div>${status}</div>
      <div class="entryEditor qualityEditor"><label>लिटर<input id="activeLitres" class="litres ${r.scanReview?'uncertain':''} ${r.dirty?'changed':''} ${vagueFor(r,r.draft??r.litres)?'vague-volume':''}"
         autocomplete="off" data-marathi-phonetic="off" data-cell data-litre data-index="${i}" data-col="1" inputmode="decimal" enterkeyhint="next" value="${esc((r.draft??r.litres)==null||String(r.draft??r.litres)===''?'':qualityFmt(r.draft??r.litres))}"
         ${(!editable(r)||r.localState==='syncing'||r.localState==='review'||pendingFor(r)?.sync_attempted)?'readonly title="तपासणी/समक्रमण सुरू"':''} aria-label="रोल ${esc(r.code)} लिटर"></label>
       <label>FAT %<input class="litres" autocomplete="off" data-marathi-phonetic="off" data-cell data-fat data-index="${i}" data-col="2" inputmode="decimal" enterkeyhint="next" type="number" min="0.001" max="15" step="0.001" value="${esc((r.draftFat??r.collector_fat)==null||String(r.draftFat??r.collector_fat)===''?'':qualityFmt(r.draftFat??r.collector_fat))}" ${(!editable(r)||r.localState==='syncing'||r.localState==='review'||pendingFor(r)?.sync_attempted)?'readonly':''}></label>
       <label>SNF %<input class="litres" autocomplete="off" data-marathi-phonetic="off" data-cell data-snf data-index="${i}" data-col="3" inputmode="decimal" enterkeyhint="next" type="number" min="0.001" max="20" step="0.001" value="${esc((r.draftSnf??r.collector_snf)==null||String(r.draftSnf??r.collector_snf)===''?'':qualityFmt(r.draftSnf??r.collector_snf))}" ${(!editable(r)||r.localState==='syncing'||r.localState==='review'||pendingFor(r)?.sync_attempted)?'readonly':''}></label>
       <button type="button" class="saveFarmer" data-save-farmer ${!editable(r)?'disabled':''}>✓ ${verified&&!r.dirty?'पुढे':'नोंद जतन'}</button>
       <button type="button" class="outline v513-legacy-keypad" data-toggle-keypad title="अंक कीपॅड">⌨</button></div>
       <p class="v506-quick-rate" data-quick-rate hidden aria-live="polite"></p><p class="vagueHint" role="status" ${vagueFor(r,r.draft??r.litres)?'':'hidden'}>${vagueFor(r,r.draft??r.litres)?(vagueFor(r,r.draft??r.litres).large?'⚠ मोठे दूध प्रमाण · तपासा':`⚠ असामान्य दूध प्रमाण: मागील ३ दिवसांची सरासरी ${vagueFor(r,r.draft??r.litres).average.toFixed(2)} लि.; फरक ${vagueFor(r,r.draft??r.litres).difference.toFixed(2)} लि. तपासूनही जतन करता येईल.`):''}</p>

      </div>`;
   }).join('')||(state.term?'<div class="empty">शेतकरी सापडला नाही.</div>':'');
   const editor=list.querySelector('.entryEditor');if(editor)window.DairyAIEntryKeys?.bind(editor,{fields:()=>[...editor.querySelectorAll('[data-cell]')],validate:el=>el.matches('[data-litre]')?Number(el.value)>0:true,save:()=>void saveActive(true)});
   $('#more').hidden=!state.term||state.active>=0||(!state.cursor&&((state.rowPage||0)+1)*pageSize>=state.rows.length);
   $('#latency').textContent=state.lastLatency===null?'ऑफलाइन यादी':`API ${state.lastLatency} ms`;
   updateTotal();updateSelected();updateStats();renderToday();if(state.active>=0)paintCollectorQuickRate(state.active);
 }
 function paintStatus(i){const node=$('#rs-'+i),row=state.rows[i];if(node&&row){const [label,kind]=localLabel(row);node.textContent=row.error?'⚠ '+row.error:label;node.title=row.error||label;node.className='rstatus '+(row.error?'err':kind);}}
 function updateSelected(){const r=state.rows[state.active];$('#selectedLabel').textContent=r?`रोल ${r.code} · ${r.name}`:'रोल निवडा';const name=$('#v525SelectedName');if(name){const exact=state.directory.filter(f=>state.term&&matches(f,state.term));const chosen=r||(exact.length===1?exact[0]:null);name.hidden=!chosen;name.textContent=chosen?.name||'';name.title=chosen?.name||'';}$('.collectorApp')?.classList.toggle('has-selection',!!r);document.querySelectorAll('.rrow').forEach((n,i)=>n.classList.toggle('on',Number(n.dataset.row)===state.active))}
 function canDiscard(){return state.cacheAvailable || !state.rows.some(r=>r.dirty) || window.confirm('फोनवर जतन न झालेल्या नोंदी रद्द करायच्या?')}
 function updateOnline(){const el=$('.online');if(el&&!demo){el.textContent='DairyAI';el.classList.remove('offline');}updateStats();}
 function updateTotal(){const num=state.rows.reduce((s,r)=>s+Number(r.draft??r.litres??0),0);$('#total').textContent=`दाखवलेले: ${qualityFmt(num.toFixed(3))} L`}
 function selectCell(i,col){const changed=state.active!==Number(i);state.active=Number(i);state.col=Number(col);if(changed)renderRows();else updateSelected();}
 function focusGrid(row,col){if(!state.rows.length)return;row=Math.max(0,Math.min(state.rows.length-1,row));if(state.active!==row){state.active=row;renderRows();}const next=$(`[data-row="${row}"] [data-col="${col}"]`)||$(`[data-row="${row}"] [data-col="1"]`);if(next){next.focus({preventScroll:true});next.scrollIntoView({block:'nearest'});if(next.tagName==='INPUT')next.select()}}
 function gridKeys(e){const c=e.target.closest('[data-cell]');if(!c)return;const i=Number(c.dataset.index),col=Number(c.dataset.col);if(e.key==='F2'){c.dataset.editMode='1';return;}if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)&&c.dataset.editMode!=='1'){e.preventDefault();focusGrid(i+(e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0),Math.max(1,Math.min(3,col+(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0))));}else if(e.key==='Escape'){delete c.dataset.editMode;c.blur();}else if(e.key==='Enter'){e.preventDefault();if(col===3)saveActive(true);else focusGrid(i,col+1)}else if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();saveAll();}else if(e.key==='Tab'&&!e.shiftKey&&col===3){e.preventDefault();focusGrid(i+1,1)}}
 function keypad(k){if(state.active<0){return notification('प्रथम यादीतून शेतकरी निवडा',true);}const input=$(`[data-row="${state.active}"] input[data-litre]`);if(!input)return;let v=input.value;if(k==='back')v=v.slice(0,-1);else if(k!=='.'||!v.includes('.'))v+=k;input.value=v;input.dispatchEvent(new Event('input',{bubbles:true}));}
 async function saveActive(advance){
   const i=state.active;if(i<0||state.savingEntry)return;
   if(demo)return notification('नमुना स्क्रीन: नोंदी जतन होत नाहीत.');
   const row=state.rows[i];if(!canEdit(row))return notification('ही नोंद सध्या पाठवत आहे किंवा अंतिम झाली आहे. कृपया स्थिती तपासा.',true);
   if(!row.dirty&&row.collection_id&&!pendingFor(row)){if(advance){if(state.returnToHistory){state.returnToHistory=false;setCollectorView('today');requestAnimationFrame(()=>window.scrollTo(0,state.historyReturnScroll||0));}else resetRoll();}return;}
   try{collectorQualityGuard(rowQualityArgs(row));}catch(e){paintCollectorQuickRate(i);notification(e.message,true);return;}
   state.savingEntry=true;state.busy.add('entry');const controls=[...document.querySelectorAll('#collectDate,#collectorPrevDay,#collectorNextDay,[data-shift],[data-collector-view],#farmerSearch,[data-save-farmer],#collectorBack')];controls.forEach(b=>b.disabled=true);
   try{await (state.writes.get(row.id)||Promise.resolve());
     if(!state.cacheAvailable){await saveDirectOnline(row);}
     else{await queueRow(row);if(navigator.onLine&&state.token)scheduleMilkSync(state.queueItems.length>=MILK_BATCH?0:1500);}
     if(advance){if(state.returnToHistory){state.returnToHistory=false;setCollectorView('today');requestAnimationFrame(()=>window.scrollTo(0,state.historyReturnScroll||0));}else resetRoll();}
   }catch(e){row.error=e.message;paintStatus(i);notification(e.message,true);}
   finally{state.savingEntry=false;state.busy.delete('entry');controls.forEach(b=>b.disabled=false);if(advance&&state.active<0)$('#farmerSearch')?.focus();}
 }

 // In-memory status is only a rendering cache; IndexedDB is the durable source.
 const store = window.DairyAICollectorOffline;
 function rowIdentity(row, day=state.date, shift=state.shift) {
   return store.rowKey(state.scope, day, shift, row.id);
 }
 function transient(error) {
   return !error.status || error.status >= 500 || error.status === 408 || error.status === 425 || error.status === 429;
 }
 function localLabel(row) {
   if (row.localState === 'review') return ['⚠ तपासा','err'];
   if (row.localState === 'draft') return ['मसुदा','draft'];
   if (!editable(row)) return ['','confirmed'];
   if (row.collection_id||['queued','syncing'].includes(row.localState)) {
     const litres=Number(row.draft??row.litres);
     return [Number.isFinite(litres)&&litres>0?qualityFmt(litres)+' लि.':'','recorded'];
   }
   return ['','empty'];
 }
 async function initializeCache() {
   await store.open();
   state.storageError = '';
 }
 async function cachedDevice() {
   try { return (await store.get('meta','device'))?.device || null; }
   catch { return null; }
 }
 async function onlineBootstrap() {
   let cursor=null, farmers=[], first;
   do {
     const qs = new URLSearchParams({limit:'500'});
     if (cursor) qs.set('cursor',cursor);
     const response=await api('/api/v3/collector/offline/bootstrap?'+qs);
     first ||= response;
     if (first.dairy_id !== response.dairy_id || first.user_id !== response.user_id || first.center.id !== response.center.id) throw Error('केंद्र बदलले आहे');
     farmers.push(...response.farmers);
     cursor=response.next_cursor;
     if (farmers.length>10000) throw Error('ऑफलाइन यादी खूप मोठी आहे');
   } while(cursor);
   const device={dairy_id:first.dairy_id,user_id:first.user_id,center:first.center,
     farmers,updated_at:new Date().toISOString()};
   if(state.cacheAvailable){
     const previous=await cachedDevice();
     if(previous&&store.scopeId(previous)!==store.scopeId(device)){
       const oldScope=store.scopeId(previous);
       const unsynced=(await store.pending(oldScope)).length+(await store.allDrafts(oldScope)).length+(await store.feedPending(oldScope)).length;
       if(unsynced)throw Error(`आधीच्या केंद्रात ${unsynced} नोंदी फोनमध्ये बाकी आहेत. केंद्र बदलण्यापूर्वी त्या सिंक/बॅकअप करा.`);
     }
     await store.put('meta',{key:'device',device});
   }
   return device;
 }
 function loadDevice(device) {
   state.device=device;
   state.scope=store.scopeId(device);void collectorPricing?.refresh().then(()=>{if(state.active>=0)paintCollectorQuickRate(state.active);});
   state.center=device.center;
   state.directory=device.farmers;
 }
 async function startOffline() {
   if(!state.token||!state.cacheAvailable) return login();
   const device=await cachedDevice();
   if(!device || !Array.isArray(device.farmers) || !device.farmers.length) return login();
   if(store.scopeId(device)!==sessionStorage.getItem('dairyai-v312-approved-scope')){
     login('ऑफलाइन वापरासाठी या फोनवरील मंजूर सत्र उपलब्ध नाही. इंटरनेट जोडून पुन्हा उघडा.');return;
   }
   loadDevice(device);
   state.server='unreachable';
   shell();
   setCollectorView('home');
   await load();
   notification('फोनवरील शेतकरी यादी उघडली. इंटरनेट आल्यावर नोंदी आपोआप पाठवल्या जातील.');
 }
 async function refreshLocal() {
   if(!state.cacheAvailable||!state.scope) return;
   state.queueItems=(await store.pending(state.scope)).map(row=>window.DairyAISyncPolicy.recover(row));
   state.feedQueue=await store.feedPending(state.scope);
   paintFeedSyncStatus();
   const drafts=await store.drafts(state.scope,state.date,state.shift);
   state.queueMap=new Map(state.queueItems.filter(x=>x.collection_date===state.date&&x.shift===state.shift).map(x=>[x.farmer_id,x]));
   state.draftMap=new Map(drafts.map(x=>[x.farmer_id,x]));
 }
 function overlaySaved(rows) {
   for (const row of rows) {
     const saved=state.queueMap.get(row.id), draft=state.draftMap.get(row.id);
     row.draft=row.litres||'';row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';
     row.dirty=false;
     row.localState='';
     row.error='';
     // A newer unsubmitted edit takes precedence over an older queued payload.
     // syncQueue holds the pending write while this draft exists.
     if(!editable(row)&&(draft||saved)){row.localState='review';row.error='स्थानिक नोंद तपासा';continue;}
     if(draft){row.draft=draft.quantity_litres;row.draftFat=draft.collector_fat??'';row.draftSnf=draft.collector_snf??'';row.dirty=true;row.localState='draft';}
     else if(saved){row.draft=saved.quantity_litres;row.draftFat=saved.collector_fat??'';row.draftSnf=saved.collector_snf??'';row.localState=saved.status==='REVIEW'?'review':'queued';row.error=saved.status==='REVIEW'?(saved.last_error||'नोंद तपासा'):'';}
   }
   return rows;
 }
 function trackDraftWrite(row){
   const day=state.date,shift=state.shift,scope=state.scope;
   const previous=state.writes.get(row.id)||Promise.resolve();
   const next=previous.catch(()=>{}).then(()=>scope===state.scope?draftOnDevice(row,day,shift):undefined);
   state.writes.set(row.id,next);
   // Only remove this write if a newer keystroke has not replaced it.
   const finished=()=>{if(state.writes.get(row.id)===next)state.writes.delete(row.id);};
   next.then(finished,finished);
   return next;
 }
 async function draftOnDevice(row,day=state.date,shift=state.shift) {
   if(!state.scope||!state.cacheAvailable||demo)return;
   const record={key:rowIdentity(row,day,shift),scope:state.scope,farmer_id:row.id,code:row.code,name:row.name,
     collection_date:day,shift:shift,milk_type:row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'),
     quantity_litres:row.draft,collector_fat:row.draftFat??row.collector_fat??null,collector_snf:row.draftSnf??row.collector_snf??null,client_request_id:pendingFor(row)?.client_request_id||'',
     collection_id:row.collection_id||null,expected_version:row.version||null,
     updated_at:new Date().toISOString(),status:'DRAFT'};
   try {
     await store.put('drafts',record);
     row.localState='draft';
     updateStats(); paintStatus(state.rows.indexOf(row));
   } catch(err) { state.storageError=err.message;row.error='फोनवर मसुदा जतन झाला नाही';paintStatus(state.rows.indexOf(row));updateStats(); }
 }
 function pendingFor(row){return state.queueMap.get(row.id);}
 async function queueRow(row) {
   if(!state.cacheAvailable) throw Error('डिव्हाइस स्टोरेज बंद आहे; CSV बॅकअप घ्या. जतन झालेले नाही.');
   if(!canEdit(row)) throw Error('तपासणी झालेल्या नोंदी येथे बदलू शकत नाही');
   await (state.writes.get(row.id)||Promise.resolve());
   const q=Number(String(row.draft).replace(/,/g,'.'));
   if(!Number.isFinite(q)||q<=0) throw Error('लिटर ० पेक्षा जास्त असावेत');
   const fat=readQuality(row.draftFat,'FAT',15),snf=readQuality(row.draftSnf,'SNF',20);collectorQualityGuard(rowQualityArgs(row,fat,snf));
   if(pendingFor(row)?.sync_attempted||pendingFor(row)?.status==='REVIEW') throw Error('संघर्ष असलेली नोंद आधी तपासा; आपोआप बदल करणार नाही');
   const prev=pendingFor(row);
   const next={key:rowIdentity(row),scope:state.scope,farmer_id:row.id,
     code:row.code,name:row.name,collection_date:state.date,shift:state.shift,
     milk_type:row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'),quantity_litres:q.toFixed(3),input_precision:1,quality_policy:515,
     collector_fat:fat,collector_snf:snf,
     operation:row.collection_id?'CORRECT':'CREATE',collection_id:row.collection_id||null,
     expected_version:row.collection_id?row.version:null,
     client_request_id:prev?.client_request_id||uuid(),sync_attempted:false,sync_protocol:429,payload_schema_version:1,created_at:prev?.created_at||new Date().toISOString(),retry_count:0,updated_at:new Date().toISOString(),
     status:'QUEUED',last_error:''};
   await store.enqueue(next); // Resolves only after IndexedDB commit.
   state.queueMap.set(row.id,next);
   state.draftMap.delete(row.id);
   state.queueItems=state.queueItems.filter(p=>p.key!==next.key).concat(next);
   renderToday();
   row.localState='queued';row.dirty=false;row.error='';row.scanReview=false;
   paintStatus(state.rows.indexOf(row));updateStats();renderToday();v486CollectorProgress();
   return next;
 }
 // Online-only fallback for browsers with an inaccessible IndexedDB database.
 // A server acknowledgement is required before showing any green confirmation.
 async function saveDirectOnline(row){
   if(!canEdit(row))throw Error('ही नोंद येथे बदलता येत नाही');
   if(!navigator.onLine||!state.token||state.authRequired)throw Error('फोन स्टोरेज उपलब्ध नाही. सर्व्हरशी संपर्क झाल्याशिवाय जतन करणार नाही.');
   const n=Number(String(row.draft).replace(/,/g,'.'));
   if(!Number.isFinite(n)||n<=0)throw Error('लिटर ० पेक्षा जास्त असावेत');
   const fat=readQuality(row.draftFat,'FAT',15),snf=readQuality(row.draftSnf,'SNF',20);collectorQualityGuard(rowQualityArgs(row,fat,snf));
   const identity=[state.date,state.shift,row.id,row.collection_id||0,row.version||0].join(':');
   const clientId=state.requestKeys.get(identity)||uuid();state.requestKeys.set(identity,clientId);
   const payload={client_request_id:clientId,farmer_id:row.id,collection_date:state.date,shift:state.shift,
     milk_type:row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'),quantity_litres:n.toFixed(3),input_precision:1,quality_policy:515,
     collector_fat:fat,collector_snf:snf,
     operation:row.collection_id?'CORRECT':'CREATE',
     ...(row.collection_id?{collection_id:row.collection_id,expected_version:row.version}:{})};
   let confirmed;
   if(state.requestAttempts.has(identity)){
     const reconciled=await api('/api/v3/collector/collections/reconcile','POST',{entries:[payload]});
     const first=reconciled.results?.[0];
     if(first?.state==='conflict')throw Error(first.error||'ही नोंद आधी सर्व्हरवर आहे; पुन्हा लोड करून तपासा');
     if(first?.state==='confirmed')confirmed=first;
   }
   if(!confirmed){
     state.requestAttempts.add(identity);
     const sent=await api('/api/v3/collector/collections/batch','POST',{entries:[payload]});
     confirmed=sent.results?.[0];
   }
   if(confirmed?.state!=='confirmed'||!confirmed.record)throw Error(confirmed?.error||'सर्व्हर जतनाची पुष्टी मिळाली नाही');
   const record=confirmed.record;
   row.collection_id=record.id;row.version=record.version;row.status=record.status;row.editable=record.status==='RECEIVED';
   row.litres=record.litres;row.draft=record.litres;row.collector_fat=record.collector_fat??fat;row.collector_snf=record.collector_snf??snf;row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';row.localState='';row.error='';row.dirty=false;
   row.created_at=record.created_at||new Date().toISOString();state.todayKey='';state.requestKeys.delete(identity);state.requestAttempts.delete(identity);renderRows();void refreshToday(true);
   return record;
 }
 function updateStats() {
   const el=$('#saveSummary');if(!el)return;
   const saved=(state.queueItems||[]).filter(x=>x.status!=='REVIEW').length;
   const conflicts=(state.queueItems||[]).filter(x=>x.status==='REVIEW').length+state.rows.filter(r=>r.localState==='review'&&state.draftMap.has(r.id)).length;
   const visible=state.rows.filter(x=>x.collection_id&&x.localState!=='queued'&&x.localState!=='review').length;
   const drafts=state.rows.filter(x=>x.localState==='draft').length;
   el.textContent='';if(conflicts){const b=document.createElement('button');b.type='button';b.className='outline';b.textContent=conflicts+' स्थानिक नोंदी तपासा';b.onclick=showConflicts;el.append(b);}
   const home=$('#v498CollectorSync');
   if(home){
     const pending=(state.queueItems||[]).length+(state.feedQueue||[]).length;
     const drafts=state.draftMap?.size||0;
     home.textContent=state.cacheAvailable?[(pending?pending+' बाकी':''),(drafts?drafts+' मसुदे':'')].filter(Boolean).join(' · '):
        demo?'नमुना · फोनवर जतन केलेल्या नोंदी':'फोनवर जतन सुविधा उपलब्ध नाही';
   }
   const banner=$('#syncBanner');
   if(banner){const down=!navigator.onLine||(!state.cacheAvailable&&state.server==='unreachable')||state.authRequired;banner.hidden=!down;banner.className='syncBanner offline';banner.textContent=state.authRequired?'नोंदी सुरक्षित आहेत. पाठवण्यासाठी पुन्हा लॉगिन करा किंवा परवानगी तपासा.':down?(state.cacheAvailable?'इंटरनेट जोडणी उपलब्ध नाही.':'फोनवर जतन उपलब्ध नाही. इंटरनेट जोडून नोंद जतन करा.'):'';if(state.authRequired&&navigator.onLine){const loginButton=document.createElement('button');loginButton.type='button';loginButton.className='outline';loginButton.textContent='PIN टाका';loginButton.onclick=()=>{window.DairyAISession?.clear();state.token=null;sessionStorage.removeItem('dairyai-collector-token');login();};banner.append(loginButton);}}
 }
 async function saveAll() {
   if(state.syncing)return;
   if(demo)return notification('नमुना स्क्रीन: नोंदी फोनवर किंवा सर्व्हरवर जतन होत नाहीत.');
   if(!state.cacheAvailable){
     if(!navigator.onLine||!state.token)return notification('फोन स्टोरेज बंद आहे. ऑनलाइन लॉगिन आवश्यक.',true);
     let saved=0,failed=0;for(const row of state.rows.filter(x=>x.dirty)){try{await saveDirectOnline(row);saved++;}catch(e){row.error=e.message;failed++;}}
     if(failed)notification(failed+' नोंदी तपासा.',true);return;
   }
   let drafts=[];
   try{await Promise.all([...state.writes.values()]);drafts=await store.drafts(state.scope,state.date,state.shift);}
   catch(e){return notification('फोनवरील सर्व बदल जतन झाले नाहीत: '+e.message,true);}
   const visible=new Map(state.rows.map(r=>[r.id,r]));
   const known=await store.snapshots(state.scope,state.date,state.shift);
   const byId=new Map(known.map(r=>[r.id,r]));
   for(const draft of drafts){
     if(visible.has(draft.farmer_id))continue;
     const f=state.directory.find(x=>x.id===draft.farmer_id);if(!f)continue;
     visible.set(f.id,{...f,...byId.get(f.id),draft:draft.quantity_litres,draftFat:draft.collector_fat??'',draftSnf:draft.collector_snf??'',dirty:true});
   }
   const items=[...visible.values()].filter(r=>r.dirty && editable(r));
   if(!items.length){notification('नवीन बदल नाहीत.');await showReceipt();return;}
   let stored=0,invalid=0;
   for(const row of items){
     try{await queueRow(row);stored++;}catch(e){row.error=e.message;invalid++;paintStatus(state.rows.indexOf(row));}
   }
   if(invalid)notification(invalid+' नोंदी तपासा.',true);
   if(navigator.onLine&&state.token)scheduleMilkSync(0);
   await showReceipt();
 }

 function readQuality(value,label,max){
   const text=String(value??'').trim().replace(',','.');
   if(!text)return null;
   const num=Number(text);
   if(!Number.isFinite(num)||num<=0||num>max||!/^\d+(?:\.\d{1,3})?$/.test(text))throw Error(`${label}: 0 ते ${max} मध्ये ३ दशांशापर्यंत नोंदवा`);
   return num.toFixed(3);
 }
 const collectorSale={scope:null,tab:'quick',registerOpen:false,buyers:[],rows:[],seq:0,busy:false,edit:null,request:null};
 const salePath='/api/v3/collector/milk-sales';
 function csTerm(day){const d=new Date(day+'T12:00:00Z'),n=d.getUTCDate(),y=d.getUTCFullYear(),m=d.getUTCMonth(),first=n<=10?1:n<=20?11:21,last=n<=10?10:n<=20?20:new Date(Date.UTC(y,m+1,0)).getUTCDate();return {start:new Date(Date.UTC(y,m,first)).toISOString().slice(0,10),end:new Date(Date.UTC(y,m,last)).toISOString().slice(0,10)};}
 function csTermStep(delta){if(collectorSale.busy||collectorSale.edit)return;const range=csTerm($('#csDay').value),d=new Date((delta<0?range.start:range.end)+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);const next=d.toISOString().slice(0,10);if(next>now())return;$('#csDay').value=next;paintSaleTab();void loadCollectorSales();}
 function csTermMode(mode){if(collectorSale.busy||collectorSale.edit)return;collectorSale.termMode=mode;paintSaleTab();paintCollectorTermRows();}
 function paintCollectorTermRows(){const host=$('#csRecords');if(!host||collectorSale.tab!=='all')return;const byBuyer=collectorSale.termMode!=='date',field=$('#csTermBuyer'),names=[...new Set([...collectorSale.buyers,...collectorSale.rows.map(r=>r.buyer)].filter(Boolean))];if(!field.value&&names.length)field.value=names[0];field._v512BuyerPaint?.();const rows=collectorSale.rows.filter(r=>!byBuyer||String(r.buyer||'').trim().toLowerCase()===field.value.trim().toLowerCase()).sort((a,b)=>a.dispatch_date.localeCompare(b.dispatch_date)||a.id-b.id);host.innerHTML=rows.length?'<table class="v512-collector-sale-sheet"><thead><tr><th>दि.</th><th>पाळी</th>'+(byBuyer?'':'<th>खरेदीदार</th>')+'<th>लि.</th><th>FAT</th><th>SNF</th><th>'+v512CollectorMoneyHead()+'</th><th>✓</th></tr></thead><tbody>'+rows.map(r=>'<tr><td>'+esc(r.dispatch_date.slice(8)+'/'+r.dispatch_date.slice(5,7))+'</td><td>'+ (r.shift==='morning'?'सका.':r.shift==='evening'?'संध्या.':'—')+'<small>'+(r.milk_type==='cow'?'गाय':r.milk_type==='buffalo'?'म्हैस':'—')+'</small></td>'+(byBuyer?'':'<td>'+esc(v510CollectorShort(r.buyer))+'</td>')+'<td>'+qualityFmt(r.litres)+'</td><td>'+qualityFmt(r.fat)+'</td><td>'+qualityFmt(r.snf)+'</td><td>'+v512CollectorMoneyPair(r.rate_per_litre,r.amount)+'</td><td>'+v510CollectorStatus(r,true)+'</td></tr>').join('')+'</tbody></table>':'<small>या टर्ममध्ये विक्री नाही</small>';}

 const saleStateLabel=r=>r.approval_status==='APPROVED'?'मंजूर':r.approval_status==='RETURNED'?'दुरुस्तीसाठी परत':'तपासणी बाकी';
 function csBody(){
   return {quality_policy:515,dispatch_date:$('#csDay').value,shift:$('#csShift').value,milk_type:$('#csType').value,buyer:$('#csBuyer').value.trim(),
     litres:$('#csLitres').value.trim(),fat:$('#csFat').value.trim(),snf:$('#csSnf').value.trim()};
 }
 function csMessage(message,error=false){const host=$('#csMessage');if(host){host.textContent=message;host.classList.toggle('error',error);}}
 function bindCollectorSales(){
   Object.assign(collectorSale,{scope:state.scope,tab:'quick',registerOpen:false,buyers:[],rows:[],edit:null,request:null,busy:false});++collectorSale.seq;
   $('#csShift').value=state.shift;
   DairyAIRegister486.buyerPicker($('#csBuyer'),{names:()=>[...collectorSale.buyers,...collectorSale.rows.map(r=>r.buyer)],busy:()=>collectorSale.busy,disabled:()=>demo||navigator.onLine===false,add:async name=>{const scope=state.scope,r=await api(salePath+'/buyers','POST',{name});if(scope!==state.scope)throw Error('खाते बदलले');collectorSale.buyers=[r.name,...collectorSale.buyers.filter(x=>x!==r.name)];return r.name;}});
   collectorSale.termMode='buyer';
   DairyAIRegister486.buyerPicker($('#csTermBuyer'),{names:()=>[...collectorSale.buyers,...collectorSale.rows.map(r=>r.buyer)],busy:()=>collectorSale.busy||!!collectorSale.edit});$('#csTermBuyer').oninput=paintCollectorTermRows;$('#csTermPrev').onclick=()=>csTermStep(-1);$('#csTermNext').onclick=()=>csTermStep(1);$('#csTermByBuyer').onclick=()=>csTermMode('buyer');$('#csTermByDate').onclick=()=>csTermMode('date');
   $('#csQuickTab').onclick=()=>setSaleTab('quick');$('#csAllTab').onclick=()=>setSaleTab('all');
   $('#csOpenRegister').onclick=()=>{collectorSale.registerOpen=true;paintSaleTab('forward');$('#csBuyer').focus();};
   $('#csPrevDay').onclick=()=>stepSaleDay(-1);$('#csNextDay').onclick=()=>stepSaleDay(1);
   paintSaleTab();
   $('#collectorSaleBack').onclick=()=>{if(collectorSale.edit)cancelCollectorSaleEdit();else if(collectorSale.registerOpen){collectorSale.registerOpen=false;paintSaleTab();}else setCollectorView('home');};
   $('#csCancelEdit').onclick=cancelCollectorSaleEdit;$('#csDeleteEdit').onclick=()=>{if(collectorSale.edit&&confirm('ही विक्री रद्द करायची?'))void deleteCollectorSale(collectorSale.edit);};
   $('#csDay').max=now();$('#csDay').onchange=()=>{if(!$('#csDay').value||$('#csDay').value>now())$('#csDay').value=now();const opened=!$('#collectorSaleForm').hidden;paintSaleTab();if(opened)$('#collectorSaleForm').hidden=false;void loadCollectorSales();};
   $('#csShift').onchange=()=>{paintCollectorSaleShift();void loadCollectorSales();};document.querySelectorAll('[data-cs-shift]').forEach(b=>b.onclick=()=>{if(collectorSale.busy||collectorSale.edit)return;$('#csShift').value=b.dataset.csShift;$('#csShift').dispatchEvent(new Event('change',{bubbles:true}));});
   $('#collectorSaleForm').onsubmit=e=>{e.preventDefault();void submitCollectorSale();};
   window.DairyAIEntryKeys?.bind($('#collectorSaleForm'),{fields:()=>['#csBuyer','#csType','#csLitres','#csFat','#csSnf'].map($),validate:el=>el.id==='csBuyer'?!!el.value.trim():el.reportValidity(),save:()=>$('#collectorSaleForm').requestSubmit()});
   for(const [id,max,next] of [['csFat',15,'csSnf'],['csSnf',20,null]]){
     const el=$('#'+id);
     el.addEventListener('blur',()=>window.DairyAIMilkDecimal?.finalize(el));
     el.addEventListener('keydown',e=>{if(next&&e.key==='Enter'){e.preventDefault();window.DairyAIMilkDecimal?.finalize(el);$('#'+next).focus();}});
   }
   $('#csRecent').onclick=$('#csRecords').onclick=e=>{
     const recent=e.target.closest('[data-v509-recent-sale]');if(recent){const row=collectorSale.rows.find(r=>Number(r.id)===Number(recent.dataset.v509RecentSale));if(!row)return;overlay('<header><strong>'+esc(row.buyer)+'</strong><button type="button" data-close>×</button></header><p>'+esc(qualityFmt(row.litres))+' लि. · ₹'+esc(fmt(row.amount,2))+'</p>'+(['PENDING','RETURNED'].includes(row.approval_status)?'<button type="button" class="saveBtn" id="v509MilkEdit">दुरुस्ती</button><button type="button" class="outline" id="v509MilkDelete">रद्द करा</button>':''));$('#v509MilkEdit')?.addEventListener('click',()=>{closeOverlay();editCollectorSale(row);});$('#v509MilkDelete')?.addEventListener('click',()=>{closeOverlay();void deleteCollectorSale(row);});return;}
     const edit=e.target.closest('[data-cs-edit]'),del=e.target.closest('[data-cs-delete]');
     const row=collectorSale.rows.find(r=>Number(r.id)===Number((edit||del)?.dataset[edit?'csEdit':'csDelete']));if(!row||collectorSale.busy)return;
     if(edit)editCollectorSale(row);else if(del&&confirm('ही विक्री रद्द करायची?'))void deleteCollectorSale(row);
   };
 }
 function paintCollectorSaleQuality(){const form=$('#collectorSaleForm');if(!form||form.hidden)return;const body=csBody(),issues=collectorQualityIssues({...body,purpose:'SALE'},collectorSale.edit?{chart_id:collectorSale.edit.rate_chart_id??collectorSale.edit.chart_id}:undefined);
   window.DairyAIOfflinePricing?.markQuality({fat:$('#csFat'),snf:$('#csSnf')},issues);
   $('#csSave').disabled=collectorSale.busy||Object.keys(issues).length>0;
   const msg=$('#v515SaleQuality');const invalid=Object.keys(issues).filter(k=>body[k]);if(msg){msg.hidden=!invalid.length;msg.textContent=invalid.length?window.DairyAIOfflinePricing.qualityMessage(Object.fromEntries(invalid.map(k=>[k,issues[k]]))):'';}}
 function paintCollectorSaleShift(){document.querySelectorAll('[data-cs-shift]').forEach(b=>{b.setAttribute('aria-pressed',String(b.dataset.csShift===$('#csShift')?.value));b.disabled=collectorSale.busy||!!collectorSale.edit;});}
 function paintSaleTab(){
   const direction=arguments[0];
   paintCollectorSaleShift();paintCollectorSaleQuality();
   const quick=collectorSale.tab==='quick',edit=!!collectorSale.edit,register=quick||edit||collectorSale.registerOpen;
   for(const [id,active] of [['csQuickTab',quick],['csAllTab',!quick]])$('#'+id).setAttribute('aria-selected',String(active));
   $('#csRecent').hidden=!register;$('#csRecords').hidden=register;$('#v486SaleBatch').hidden=true;
   $('#v512CollectorSaleTerm').hidden=register;const range=csTerm($('#csDay').value);$('#csTermLabel').textContent=range.start.slice(8)+'–'+range.end.slice(8)+'/'+range.end.slice(5,7)+'/'+range.end.slice(0,4);$('#csTermNext').disabled=edit||range.end>=now();$('#csTermPrev').disabled=edit;$('#csTermByBuyer').classList.toggle('active',collectorSale.termMode!=='date');$('#csTermByDate').classList.toggle('active',collectorSale.termMode==='date');$('#csTermBuyerLabel').hidden=collectorSale.termMode==='date';$('#csTermBuyer').disabled=edit;$('#csTermBuyer')._v512BuyerPaint?.();
   const form=$('#collectorSaleForm'),filters=$('#csDateFilters');if(!quick){$('#csRecords').after(form);$('#csRecords').before($('#csOpenRegister'));form.prepend?.(filters);form.before($('#csRecent'));}else{$('#v512CollectorSaleTerm').before(filters);$('#v486SaleBatch').before(form);}filters.hidden=!quick&&!edit&&!collectorSale.registerOpen;$('#v486CollectorSaleCount').hidden=!register;
   $('#csOpenRegister').hidden=true;$('#collectorSaleForm').hidden=!quick&&!edit&&!collectorSale.registerOpen;
   $('#csDay').readOnly=quick||edit;$('#csPrevDay').hidden=quick||edit;$('#csNextDay').hidden=quick||edit;
   $('#csPrevDay').disabled=edit;$('#csNextDay').disabled=edit||$('#csDay').value>=now();
   if(typeof v521CollectorMotion==='function'&&state.view==='sales')v521CollectorMotion(direction);
 }
 function setSaleTab(tab){
   if(collectorSale.busy||collectorSale.edit||document.querySelector('.v486-batch [data-save]:disabled'))return;
   collectorSale.tab=tab;collectorSale.registerOpen=false;if(tab==='quick')$('#csDay').value=now();paintSaleTab();void loadCollectorSales();
 }
 function stepSaleDay(delta){
   if(collectorSale.busy||collectorSale.edit)return;
   const input=$('#csDay'),d=new Date(input.value+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+delta);const v=d.toISOString().slice(0,10);
   if(v>now())return;input.value=v;input.dispatchEvent(new Event('change',{bubbles:true}));
 }
 async function collectorSaleBuyers(){
   if(demo||navigator.onLine===false)return;const scope=state.scope;
   try{const r=await api(salePath+'/buyers');if(scope===state.scope&&$('#csBuyers')){collectorSale.buyers=r.buyers||[];const field=$('#csBuyer');if(!field.value&&collectorSale.buyers.length)field.value=collectorSale.buyers[0];field._v512BuyerPaint?.();if(collectorSale.tab==='all')paintCollectorTermRows();}}catch{}
 }
 async function loadCollectorSales(){
   void v486CollectorCount('#v486CollectorSaleCount','sales');
   const host=$('#csRecords');if(!host)return;
   const scope=state.scope,day=$('#csDay').value,shift=$('#csShift').value,seq=++collectorSale.seq;
   const current=()=>host.isConnected&&state.scope===scope&&seq===collectorSale.seq;
   host.textContent='नोंदी येत आहेत…';$('#csRecent').textContent='नोंदी येत आहेत…';collectorSale.rows=[];
   if(demo||navigator.onLine===false){host.textContent='नोंदी पाहण्यासाठी इंटरनेट आवश्यक.';$('#csRecent').textContent=host.textContent;return;}
   try{
     const out=await api(salePath+'?'+new URLSearchParams({day,...(collectorSale.tab==='all'?csTerm(day):{})}));if(!current())return;
     collectorSale.rows=(out.rows||[]).filter(r=>collectorSale.tab==='all'||r.shift===shift);if(!$('#csBuyer').value&&collectorSale.rows.length)$('#csBuyer').value=collectorSale.rows[0].buyer||'';$('#csBuyer')._v512BuyerPaint?.();
     const render=r=>`<div class="v486-row-wrap"><${['PENDING','RETURNED'].includes(r.approval_status)?'button type="button" data-cs-edit="'+Number(r.id)+'"':'div'} class="v471-single-row ${DairyAIRegister486.quality('fat',r.fat)||DairyAIRegister486.quality('snf',r.snf)?'v486-amber':''}"><strong>${esc(r.buyer)}<small class="v492-sale-state">${saleStateLabel(r)}</small></strong><span>${qualityFmt(r.litres)}</span><span>${qualityFmt(r.fat)}</span><span>${qualityFmt(r.snf)}</span><span>${fmt(r.rate_per_litre,2)}</span><b>₹${fmt(r.amount,2)}</b></${['PENDING','RETURNED'].includes(r.approval_status)?'button':'div'}>${['PENDING','RETURNED'].includes(r.approval_status)?`<button type="button" class="v486-delete" data-cs-delete="${Number(r.id)}" aria-label="नोंद रद्द करा">${DairyAIRegister486.icon('trash')}</button>`:''}</div>`;
     const heading=registerHead().replace('रोल · शेतकरी','खरेदीदार');
     if(collectorSale.tab==='all')paintCollectorTermRows();else host.innerHTML=collectorSale.rows.length?heading+collectorSale.rows.map(render).join(''):'<p>नोंदी नाहीत</p>';
     const recentRows=collectorSale.rows.filter(r=>r.shift===shift&&String(r.dispatch_date||day)===day);$('#csRecent').innerHTML=(recentRows.length?'<div class="v510-collector-ledger v511-collector-safe v518-recent">'+[...recentRows].sort((a,b)=>Number(b.id)-Number(a.id)).slice(0,4).reverse().map((r,i,a)=>'<div class="v509-collector-recent v509-milk-recent v510-collector-row '+'v512-age-'+(a.length-1-i)+'"><span class="v511-recent-delete">'+(['PENDING','RETURNED'].includes(r.approval_status)&&!r.term_locked&&navigator.onLine!==false?'<button type="button" class="v486-delete" data-cs-delete="'+Number(r.id)+'" aria-label="नोंद रद्द करा">'+DairyAIRegister486.icon('trash')+'</button>':'')+'</span><button type="button" class="v511-collector-person" data-v509-recent-sale="'+Number(r.id)+'" title="'+esc(r.buyer)+'">'+esc(r.buyer)+'</button><span>'+esc(qualityFmt(r.litres))+'</span><span>'+esc(qualityFmt(r.fat))+'</span><span>'+esc(qualityFmt(r.snf))+'</span>'+v512CollectorMoneyPair(r.rate_per_litre,r.amount)+v510CollectorStatus(r,true)+'</div>').join('')+'</div>':'<small>नोंदी नाहीत</small>');

   }catch(e){if(current()){host.textContent=e.message||'नोंदी उपलब्ध नाहीत';$('#csRecent').textContent=host.textContent;}}
 }
 function editCollectorSale(row){
   if(collectorSale.request&&!confirm('प्रलंबित विनंतीऐवजी ही नोंद उघडायची?'))return;
   collectorSale.edit=row;collectorSale.request=null;paintSaleTab();
   for(const [id,key] of [['csDay','dispatch_date'],['csShift','shift'],['csBuyer','buyer'],['csType','milk_type'],['csLitres','litres'],['csFat','fat'],['csSnf','snf']])$('#'+id).value=String(row[key]??'');
   $('#csDay').readOnly=true;$('#csCancelEdit').hidden=false;$('#csDeleteEdit').hidden=false;$('#csSave').textContent='दुरुस्ती तपासणीसाठी जतन करा';$('#csBuyer')._v512BuyerPaint?.();paintSaleTab();void loadCollectorSales();$('#csLitres').focus();
 }
 function cancelCollectorSaleEdit(){
   if(collectorSale.busy)return;
   collectorSale.edit=null;collectorSale.request=null;$('#csDay').readOnly=false;$('#csCancelEdit').hidden=true;$('#csDeleteEdit').hidden=true;
   $('#csSave').textContent='तपासणीसाठी जतन करा';paintSaleTab();for(const id of ['csLitres','csFat','csSnf'])$('#'+id).value='';
 }
 async function submitCollectorSale(){
   if(collectorSale.busy)return;
   if(demo||navigator.onLine===false){csMessage('जतन करण्यासाठी इंटरनेट आवश्यक आहे.',true);return;}
   for(const id of ['csFat','csSnf'])window.DairyAIMilkDecimal?.finalize($('#'+id));
   const body=csBody(),scope=state.scope,editing=collectorSale.edit;
   try{collectorQualityGuard({...body,purpose:'SALE'},editing?{chart_id:editing.rate_chart_id??editing.chart_id}:undefined);}catch(e){csMessage(e.message,true);return;}
   const signature=JSON.stringify(body);
   if(!editing&&collectorSale.request&&collectorSale.request.signature!==signature&&!confirm('मागील विनंतीचा प्रतिसाद मिळाला नाही. तपासून नवीन नोंद करायची?'))return;
   if(!editing&&collectorSale.request?.signature!==signature)collectorSale.request={signature,id:uuid()};
   const request=collectorSale.request;
   const form=$('#collectorSaleForm'),controls=[...form.querySelectorAll('input,select,button'),$('#csDay'),$('#csShift'),$('#csPrevDay'),$('#csNextDay'),$('#csQuickTab'),$('#csAllTab')];collectorSale.busy=true;controls.forEach(b=>b.disabled=true);let saved=false;
   try{
     const preview=await api(salePath+'/preview'+(editing?'?sale_id='+editing.id:''),'POST',body);
     if(scope!==state.scope||!form.isConnected)return;
     const result=await api(salePath+(editing?'/'+editing.id:''),editing?'PUT':'POST',{...body,expected_chart_id:preview.chart_id,...(editing?{expected_version:editing.version}:{request_id:request.id})});
     if(scope!==state.scope||!form.isConnected)return;
     csMessage('नोंद जतन झाली · '+saleStateLabel(result));collectorSale.request=null;collectorSale.edit=null;$('#csDay').readOnly=false;$('#csCancelEdit').hidden=true;$('#csDeleteEdit').hidden=true;$('#csSave').textContent='तपासणीसाठी जतन करा';
     for(const id of ['csLitres','csFat','csSnf'])$('#'+id).value='';
     saved=true;paintSaleTab();void loadCollectorSales();void collectorSaleBuyers();
   }catch(e){if(form.isConnected&&scope===state.scope)csMessage(e.message||'जतन झाले नाही. पुन्हा तपासा.',true);}
   finally{collectorSale.busy=false;if(form.isConnected){controls.forEach(b=>b.disabled=false);paintSaleTab();if(saved&&!form.hidden)$('#csBuyer').focus();}}
 }
 async function deleteCollectorSale(row){
   if(collectorSale.busy||row.term_locked||!['PENDING','RETURNED'].includes(row.approval_status))return;
   const scope=state.scope;collectorSale.busy=true;
   try{await api(salePath+'/'+row.id+'?expected_version='+row.version,'DELETE');if(scope===state.scope){if(collectorSale.edit?.id===row.id){collectorSale.busy=false;cancelCollectorSaleEdit();}csMessage('नोंद रद्द झाली');void loadCollectorSales();}}
   catch(e){if(scope===state.scope)csMessage(e.message,true);}finally{collectorSale.busy=false;}
 }
 async function v498CollectorHome(){
   const host=$('#v498CollectorHome'),status=$('#v498CollectorCountStatus'),scope=state.scope,day=now(),shift=state.shift;
   if(!host)return;$('#v498CollectorDay').textContent=day.split('-').reverse().join('/');
   updateStats();const seq=(host._v498Seq||0)+1;host._v498Seq=seq;
   const current=()=>host.isConnected&&scope===state.scope&&seq===host._v498Seq&&state.view==='home';
   function paint(data,cached=false){
     if(!current())return;
     const counts=data?.today_counts||{};
     for(const [view,key] of [['milk','milk'],['sales','sales'],['feed','feed']]){
       const node=$('#v498Count-'+view);node.textContent=counts[key]==null?'':('आज '+counts[key]+' नोंदी');
       if(view==='milk'&&data?.remaining!=null)node.textContent+=(node.textContent?' · ':'')+'बाकी '+data.remaining+(shift==='morning'?' (सकाळ)':' (संध्याकाळ)');
     }
     for(const sh of ['morning','evening']){const item=data?.shift_totals?.[sh];$('#v527Shift-'+sh).textContent=item?qualityFmt(item.litres)+' लि.':'—';$('#v527ShiftCount-'+sh).textContent=item?item.entries+' नोंदी':'';}
     status.textContent=cached?'फोनवर जतन केलेली मोजणी':data?'':'मोजणी उपलब्ध नाही';
   }
   if(demo){paint({today_counts:{milk:3,sales:2,feed:4},remaining:2,shift_totals:{morning:{entries:3,litres:22},evening:{entries:2,litres:16}}});return;}
   const key='v498-home:'+scope;
   paint(null);
   try{
     if(state.cacheAvailable){const saved=await store.get('meta',key);if(saved?.data&&saved.day===day&&saved.shift===shift)paint(saved.data,true);}
     if(!navigator.onLine||!state.token||state.authRequired)return;
     const data=await api('/api/v3/register/progress?'+new URLSearchParams({start:day,end:day,shift,limit:1,home_shifts:1}));
     paint(data);
     if(state.cacheAvailable&&scope===state.scope){
       // One reusable current-day record per scope; previous day is not claimed as today.
       await store.put('meta',{key:'v498-home:'+scope,data,day,shift,updated_at:new Date().toISOString()});
     }
   }catch(error){if(current()&&!$('#v498Count-milk').textContent)status.textContent='मोजणी उपलब्ध नाही';}
 }
 function v521CollectorMotion(direction){
   const view=state.view,host=$('.collectorApp'),target=$({home:'#v498CollectorHome','milk-hub':'#v527MilkHub','sales-hub':'#v527SalesHub',milk:'#milkPanel',today:'#todayPanel',feed:'#feedPanel',farmers:'#farmerPanel',sales:'#collectorSalePanel'}[view]||'#v498CollectorHome');
   let key=view;if(view==='feed')key+=':'+v487Feed.tab+(v487Feed.tab==='history'&&v487Feed.detail?':detail':'')+(v487Feed.registerOpen?':register':'');if(view==='sales')key+=':'+collectorSale.tab+(collectorSale.registerOpen?':register':'');if(view==='milk'&&state.v492DayRegister)key+=':register';if(view==='today'&&state.historyMode)key+=':farmer'+(state.historyFarmer?':detail':'');
   window.DairyAINavigationMotion?.enter(host,key,direction,target);
 }
 function setCollectorView(view){
   const direction=arguments[1];
   window.DairyAIEntryKeys?.installBack(()=>$('#collectorBack')?.click(),()=>!!state.scope||demo,()=>state.view!=='home'||!$('#dialog')?.hidden);
   if(collectorSale.busy||document.querySelector('.v486-batch [data-save]:disabled,.v487-feed-editor [data-save]:disabled'))return;
   if(state.savingEntry||state.feedSaving||!canDiscard())return;
   const previous=state.view;
   if(view==='sales-history'){collectorSale.tab='all';collectorSale.registerOpen=false;view='sales';}
   else if(view==='sales'&&previous==='sales-hub'){collectorSale.tab='quick';collectorSale.registerOpen=false;}
   if(previous==='milk-hub'&&['milk','today'].includes(view))state.v527Parent='milk-hub';
   else if(previous==='sales-hub'&&view==='sales')state.v527Parent='sales-hub';
   else if(view==='home'||view.endsWith('-hub'))state.v527Parent=null;
   if((previous==='home'||previous==='milk-hub'||previous==='sales-hub')&&['milk','sales'].includes(view)&&state.date===now()){state.shift=currentShift();document.querySelectorAll('[data-shift]').forEach(b=>{b.classList.toggle('active',b.dataset.shift===state.shift);b.setAttribute('aria-pressed',String(b.dataset.shift===state.shift));});if($('#csShift'))$('#csShift').value=state.shift;}
   if(view==='feed'&&state.view!=='feed'){v487Feed.tab='landing';v487Feed.detail=false;v487Feed.registerOpen=false;v487Feed.context=null;v487Feed.day=v487FeedToday();}state.view=['home','milk-hub','sales-hub','milk','today','feed','farmers','sales'].includes(view)?view:'home';state.active=-1;
   $('#v498CollectorHome').hidden=state.view!=='home';$('#v527MilkHub').hidden=state.view!=='milk-hub';$('#v527SalesHub').hidden=state.view!=='sales-hub';$('#collectorBack').hidden=state.view==='home';
   $('.collectorTabs').hidden=!!state.v527Parent||!['milk','today','farmers'].includes(state.view);
   $('.collectorApp')?.classList.toggle('v498-home-view',state.view==='home');
   $('.collectorApp')?.classList.remove('has-selection');
   if(state.view==='home'){state.returnToHistory=false;state.v492DayRegister=false;void v498CollectorHome();}
   document.querySelectorAll('[data-collector-view]').forEach(b=>{const active=b.dataset.collectorView===state.view;b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active));});
   $('#milkPanel').hidden=state.view!=='milk';$('#todayPanel').hidden=state.view!=='today';$('#feedPanel').hidden=state.view!=='feed';$('#farmerPanel').hidden=state.view!=='farmers';$('#collectorSalePanel').hidden=state.view!=='sales';$('.controls').hidden=['home','milk-hub','sales-hub','farmers','sales','feed'].includes(state.view)||(state.view==='today'&&state.historyMode);$('#collectorTitle').textContent={home:'मुख्यपृष्ठ','milk-hub':'दूध खरेदी','sales-hub':'दूध विक्री',milk:'दूध खरेदी',feed:'पशुखाद्य विक्री',today:'दूध खरेदी',farmers:'शेतकरी',sales:'दूध विक्री'}[state.view];
   if(state.view!=='milk')state.v492DayRegister=false;
   $('.collectorApp')?.classList.toggle('v492-day-register',state.view==='milk'&&!!state.v492DayRegister);updateCollectorDay();
   $('.collectorApp')?.classList.toggle('feed-view',state.view==='feed');$('.collectorApp')?.classList.toggle('today-view',state.view==='today');
   $('.collectorApp')?.classList.remove('show-keypad');$('.collectorApp')?.classList.toggle('sales-view',state.view==='sales');renderRows();
   if(state.view==='sales'){if(collectorSale.tab==='quick'&&!collectorSale.edit)$('#csDay').value=now();paintSaleTab(direction);void loadCollectorSales();void collectorSaleBuyers();}
   if(state.view==='feed'){void v487OpenCollectorFeed(direction);}
   if(state.view==='milk'||state.view==='today'){v486CollectorProgress();if(state.view==='milk')void refreshToday();}
   if(state.view==='today'){historyMode(!!state.historyMode);renderToday();void refreshToday(true)}
   if(typeof v521CollectorMotion==='function')v521CollectorMotion(direction);
 }
 async function showReceipt(){
   if(!state.scope||demo)return;
   try{
     const pending=state.cacheAvailable?(await store.pending(state.scope)).map(row=>window.DairyAISyncPolicy.recover(row)):[];
     const drafts=state.cacheAvailable?await store.allDrafts(state.scope):[];
     const date=state.date,shift=state.shift;
     const relevant=arr=>arr.filter(x=>x.collection_date===date&&x.shift===shift);
     const queued=relevant(pending).filter(x=>x.status!=='REVIEW');
     const review=relevant(pending).filter(x=>x.status==='REVIEW');
     const staged=relevant(drafts).filter(x=>!pending.some(p=>p.key===x.key));
     const confirmedRows=state.rows.filter(x=>x.collection_id&&!pending.some(p=>p.farmer_id===x.id&&p.collection_date===date&&p.shift===shift));
     const confirmed=confirmedRows.length;
     const el=$('#syncReceipt');if(!el)return;
     const line=(x,status)=>`<div class="receiptLine"><b>${esc(x.code||x.farmer_id)} · ${esc(x.name||'')}</b><span>${esc(status)}</span></div>`;
     el.innerHTML=staged.length||review.length?`<div class="receiptCounts"><span>मसुदे: ${staged.length}</span><span>⚠ तपासा: ${review.length}</span></div><details><summary>तपासायच्या नोंदी (${staged.length+review.length})</summary>${staged.map(x=>line(x,'मसुदा')).join('')}${review.map(x=>line(x,x.last_error||'⚠ तपासा')).join('')}</details>`:'';
     state.lastBatchReceipt={confirmed,pending:queued.length,drafts:staged.length,failed:review.length};
   }catch(error){const el=$('#syncReceipt');if(el)el.textContent='नोंदींची स्थिती मिळाली नाही: '+error.message;}
 }
 function wireReconnect() {
   window.addEventListener('online',()=>{void collectorPricing?.refresh(true);state.server='unknown';updateOnline();void syncAllQueues();});
   window.addEventListener('offline',()=>{state.server='unreachable';updateOnline();});
   document.addEventListener('visibilitychange',()=>{if(!document.hidden&&state.token&&navigator.onLine){void collectorPricing?.refresh();void syncAllQueues();if(['today','milk'].includes(state.view))refreshToday(true);if(state.view==='feed')v487OpenCollectorFeed()}});
   window.addEventListener('pageshow',()=>{if(state.token&&navigator.onLine)void syncAllQueues();});
   window.addEventListener('focus',()=>{if(state.token&&navigator.onLine)void syncAllQueues();});
 }
 let reconnectPromise=null;
 async function syncAllQueues(){
   if(reconnectPromise)return reconnectPromise;
   const scope=state.scope,token=state.token;
   reconnectPromise=(async()=>{
     await new Promise(resolve=>setTimeout(resolve,window.DairyAISyncPolicy?.reconnectDelay?.()??1500));
     if(scope!==state.scope||token!==state.token||!navigator.onLine)return;
     await syncQueue();
     if(scope===state.scope&&token===state.token)await syncFeedQueue();
   })().finally(()=>{reconnectPromise=null});
   return reconnectPromise;
 }
 let feedTimer=null,feedTimerAt=0;
 function scheduleFeedSync(delay=0){
   if(!state.token||state.authRequired||!navigator.onLine)return;
   const due=Date.now()+Math.max(0,delay);
   if(feedTimer&&feedTimerAt<=due)return;
   clearTimeout(feedTimer);feedTimerAt=due;
   feedTimer=setTimeout(()=>{feedTimer=null;void syncFeedQueue()},Math.max(0,due-Date.now()));
 }
 async function syncFeedQueue(){
   if(state.feedSyncing||demo||!state.scope||!state.token||state.authRequired||!navigator.onLine||!state.cacheAvailable)return;
   state.feedSyncing=true;
   let acknowledged=0;
   const scope=state.scope,token=state.token,policy=window.DairyAISyncPolicy;
   const same=()=>state.scope===scope&&state.token===token&&navigator.onLine&&!state.authRequired;
   try {
     const ran=await store.withSyncLock(scope,async renew=>{
       while(same()){
         const records=await store.feedPending(scope);
         for(const row of records.filter(x=>x.status==='QUEUED'&&!policy.supported(x))){
           row.status='REVIEW';row.last_error='Unsupported offline payload; preserve original';await store.enqueueFeed(row);
         }
         const queue=records.filter(x=>x.status==='QUEUED')
           .sort((a,b)=>String(a.created_at).localeCompare(String(b.created_at)));
         if(!queue.length)break;
         const wait=Math.max(0,(queue[0].next_attempt_at||0)-Date.now());
         if(wait){scheduleFeedSync(wait);break;}
         if(!await renew()){scheduleFeedSync(3000);break;}
         const chunk=queue.slice(0,policy.batchSize).filter(x=>(x.next_attempt_at||0)<=Date.now())
           .map(x=>({...x,retry_count:(x.retry_count||0)+1,last_attempt_at:new Date().toISOString()}));
         for(const row of chunk)await store.enqueueFeed(row);
         let response,error;
         try{response=await policy.isolate422(sales=>api('/api/v3/collector/feed-sales/batch','POST',{sales}),chunk.map(x=>policy.wire(x,x.payload)),'idempotency_key');}
         catch(e){error=e;}
         // Never remove a row without a matching positive acknowledgement.
         let deferred=false;
         for(const row of chunk){
           const result=response?.results?.find(x=>x.idempotency_key===row.payload.idempotency_key);
           if(result?.state==='confirmed'&&Number(result.sale_id)>0){await store.removeFeed(row.key);acknowledged++;continue;}
           const failure=error||(result?{status:result.status_code||(['conflict','invalid'].includes(result.state)?409:0)}:Error('Missing acknowledgement'));
           // Per-item forbidden/conflict responses require review, not a global auth pause.
           const kind=error?policy.classify(failure):(result&&[403,404,409].includes(result.status_code)?'review':policy.classify(failure));
           if(kind==='auth'){if(state.scope===scope&&state.token===token)state.authRequired=true;break;}
           if(kind==='review'){await store.enqueueFeed({...row,status:'REVIEW',last_error:result?.error||'पशुखाद्य नोंद तपासा'});continue;}
           const next=policy.deferred(row,failure);await store.enqueueFeed(next);
           scheduleFeedSync(next.next_attempt_at-Date.now());deferred=true;
         }
         if(deferred||state.authRequired)break;
         await new Promise(resolve=>setTimeout(resolve,policy.batchDelay()));
       }
       return true;
     });
     if(ran===false)scheduleFeedSync(3000);
   }catch(e){scheduleFeedSync(5000);}
   finally{
     state.feedSyncing=false;
     if(scope===state.scope){
       try{
         state.feedQueue=await store.feedPending(scope);
         const outstanding=state.feedQueue.filter(x=>x.status==='QUEUED');
         if(outstanding.length&&!feedTimer)scheduleFeedSync(Math.max(1500,Math.min(...outstanding.map(x=>x.next_attempt_at||0))-Date.now()));
         updateStats();renderToday();paintFeedSyncStatus();
         if(acknowledged&&state.view==='today')void refreshToday(true);if(state.view==='feed'){void v487RefreshCollectorFeed();if(acknowledged)void v518RefreshCollectorProducts(scope);}
       }catch(e){scheduleFeedSync(5000);}
     }
   }
 }
 function paintFeedSyncStatus(){
   const el=$('#feedReceipt');if(!el)return;
   const pending=(state.feedQueue||[]).filter(x=>x.status==='QUEUED').length;
   const review=(state.feedQueue||[]).filter(x=>x.status==='REVIEW').length;
   el.hidden=!review&&!pending;
   el.textContent=review?review+' पशुखाद्य नोंदी तपासा':pending?pending+' पशुखाद्य नोंदी जतन बाकी':'';
   for(const row of (state.feedQueue||[]).filter(x=>state.view!=='feed'&&x.status==='QUEUED'&&!x.retry_count&&!x.last_attempt_at)){const p=document.createElement('div');p.textContent=[row.farmer_name,row.product_name,row.quantity].filter(Boolean).join(' · ');const b=document.createElement('button');b.type='button';b.className='v486-delete';b.dataset.v486FeedLocal=row.key;b.textContent='×';p.append(b);el.append(p);}
   if(review){
     const details=document.createElement('details'),summary=document.createElement('summary');summary.textContent='तपासायच्या विक्री';details.append(summary);
     for(const row of (state.feedQueue||[]).filter(x=>x.status==='REVIEW')){
       const p=document.createElement('p');p.textContent=[row.farmer_code,row.farmer_name,row.product_name,row.quantity,row.last_error].filter(Boolean).join(' · ');details.append(p);
     }
     el.append(details);
   }
 }
 function syncPayload(p) {
   return {payload_schema_version:1,client_request_id:p.client_request_id,farmer_id:p.farmer_id,
     collection_date:p.collection_date,shift:p.shift,milk_type:p.milk_type,
     collector_fat:p.collector_fat??null,collector_snf:p.collector_snf??null,
     quantity_litres:p.quantity_litres,operation:p.operation,...(p.quality_policy===515?{quality_policy:515}:{}),...(p.input_precision===1?{input_precision:1}:{}),
     ...(p.operation==='CORRECT'?{collection_id:p.collection_id,expected_version:p.expected_version}:{})};
 }
 async function confirmLocal(p,record) {
   const farmer=state.directory.find(x=>x.id===p.farmer_id)||{};
   const removed=await store.acknowledge(p.scope,p,{
     id:p.farmer_id,code:p.code||farmer.code||'',name:p.name||farmer.name||'',
     collector_fat:record.collector_fat??p.collector_fat??null,collector_snf:record.collector_snf??p.collector_snf??null,
     milk_category:p.milk_type==='buffalo'?'BUFFALO':farmer.milk_category||'COW1',
     collection_id:record.id,version:record.version,litres:record.litres,
     status:record.status||'RECEIVED',editable:record.status==='RECEIVED',fat:record.fat,snf:record.snf,rate:record.rate,amount:record.amount,created_at:record.created_at
   });
   if(!removed||state.scope!==p.scope)return;
   state.queueItems=state.queueItems.filter(x=>x.key!==p.key);
   if(p.collection_date===state.date&&p.shift===state.shift)state.queueMap.delete(p.farmer_id);
   if(p.collection_date===state.date&&p.shift===state.shift){state.historySnapshots=await store.snapshots(state.scope,state.date,state.shift).catch(()=>state.historySnapshots||[]);state.historySnapshotKey=state.date+'|'+state.shift;}
   if(p.collection_date===state.date&&p.shift===state.shift){
     const row=state.rows.find(x=>x.id===p.farmer_id);
     if(row&&Number(row.version||0)<=Number(record.version||0)){row.collection_id=record.id;row.version=record.version;row.status=record.status;row.editable=record.status==='RECEIVED';
       row.litres=record.litres;row.draft=record.litres;row.collector_fat=record.collector_fat??p.collector_fat??null;row.collector_snf=record.collector_snf??p.collector_snf??null;row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';row.localState='';row.error='';row.dirty=false;
       paintStatus(state.rows.indexOf(row));if(state.active===state.rows.indexOf(row))renderRows();}
   }
   updateStats();renderToday();
 }
 async function flagReview(p,why) {
   const changed={...p,status:'REVIEW',last_error:String(why||'सर्व्हरवरील नोंदीशी फरक आहे').slice(0,200)};
   await store.put('pending',changed);
   if(state.scope!==p.scope)return;
   state.queueItems=state.queueItems.map(x=>x.key===p.key?changed:x);
   if(p.collection_date===state.date&&p.shift===state.shift){
     state.queueMap.set(p.farmer_id,changed);
     const row=state.rows.find(x=>x.id===p.farmer_id);
     if(row){row.localState='review';row.error=changed.last_error;paintStatus(state.rows.indexOf(row));}
   }
   updateStats();renderToday();
 }
 const MILK_BATCH=window.DairyAISyncPolicy?.batchSize||15;
 let milkTimer=null, timerAt=0;
 function scheduleMilkSync(delay=0) {
   if(!state.token||state.authRequired||!navigator.onLine)return;
   const due=Date.now()+Math.max(0,delay);
   if(milkTimer&&timerAt<=due)return;
   clearTimeout(milkTimer);timerAt=due;
   milkTimer=setTimeout(()=>{milkTimer=null;void syncQueue()},Math.max(0,due-Date.now()));
 }
 function retryDelay(error, attempts) {
   if(window.DairyAISyncPolicy?.retryDelay)return window.DairyAISyncPolicy.retryDelay(error?.retryAfter,attempts);
   const header=error?.retryAfter, seconds=Number(header);
   const retryAfter=header?(Number.isFinite(seconds)?seconds*1000:Math.max(0,Date.parse(header)-Date.now())):0;
   return Math.max(Number.isFinite(retryAfter)?retryAfter:0,
      Math.min(300000,2000*2**Math.min(8,Math.max(0,attempts-1)))*(0.75+Math.random()*0.5));
 }
 async function syncQueue() {
   if(state.syncing||demo||!state.scope||!state.token||state.authRequired||!navigator.onLine||!state.cacheAvailable)return;
   state.syncing=true; // Set before first await: focus, online, save and timer can coincide.
   const scope=state.scope, token=state.token;
   let confirmed=0, review=0, touched=false;const drainStarted=Date.now();
   try {
     const ran=await store.withSyncLock(scope,async renew=>{
       // Backoff is persisted per row. Sort by creation, never send acknowledged rows.
       while(state.scope===scope&&state.token===token&&navigator.onLine&&!state.authRequired){
         const allQueue=await store.pending(scope);
         for(let i=0;i<allQueue.length;i++){
           if(allQueue[i].retry_exhausted){
             allQueue[i]=window.DairyAISyncPolicy.recover(allQueue[i]);
             await store.put('pending',allQueue[i]);
           }
         }
         for(const row of allQueue.filter(x=>x.status==='QUEUED'&&!window.DairyAISyncPolicy.supported(x))){
           row.status='REVIEW';row.last_error='Unsupported offline payload; preserve original';row.retry_exhausted=false;await store.put('pending',row);
         }
         const archived=new Set();
         for(const p of allQueue.filter(x=>x.status==='REVIEW'&&!x.retry_exhausted&&window.DairyAISyncPolicy.definitiveQualityRejection({state:'invalid',status_code:422,error:x.last_error}))){
           if(await store.archiveRejected(p,p.last_error)){archived.add(p.key);touched=true;if(state.scope===scope&&state.date===p.collection_date&&state.shift===p.shift){const row=state.rows.find(r=>r.id===p.farmer_id);if(row&&row.localState==='review'){row.localState='';row.error='';row.dirty=false;row.draft=row.litres??'';row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';}}}
         }
         const queue=allQueue.filter(x=>x.status==='QUEUED'&&!archived.has(x.key))
           .sort((a,b)=>String(a.created_at||a.updated_at).localeCompare(String(b.created_at||b.updated_at)));
         const held=new Set((await store.allDrafts(scope)).map(x=>x.key));
         const eligible=queue.filter(x=>!held.has(x.key)||x.sync_attempted);
         if(!eligible.length)break;
         const wait=Math.max(0,(eligible[0].next_attempt_at||0)-Date.now());
         if(wait){scheduleMilkSync(wait);break;}
         if(!await renew()){scheduleMilkSync(3000);break;}
         // Legacy attempted corrections predate receipts; reconcile once without guessing on new operations.
         let chunk=eligible.slice(0,MILK_BATCH).filter(x=>(x.next_attempt_at||0)<=Date.now());
         const legacy=chunk.filter(x=>x.operation==='CORRECT'&&x.sync_attempted&&!x.sync_protocol);
         if(legacy.length){
           const prior=await api('/api/v3/collector/collections/reconcile','POST',{entries:legacy.map(syncPayload)});
           for(const p of legacy){
             const out=prior.results?.find(x=>x.client_request_id===p.client_request_id);
             if(out?.state==='confirmed'&&out.record?.id){await confirmLocal(p,out.record);confirmed++;}
             else if(out?.state==='conflict'){await flagReview(p,out.error);review++;}
           }
           const resolved=new Set((prior.results||[]).filter(x=>['confirmed','conflict'].includes(x.state)).map(x=>x.client_request_id));
           chunk=chunk.filter(p=>!resolved.has(p.client_request_id));
         }
         const attempted=await store.markAttempt(scope,chunk);
         if(!attempted.length){if(chunk.length)scheduleMilkSync(1500);else continue;break;}
         touched=true;
         for(const p of attempted){
           if(p.collection_date===state.date&&p.shift===state.shift)state.queueMap.set(p.farmer_id,p);
           const row=state.rows.find(r=>r.id===p.farmer_id);
           if(row&&p.collection_date===state.date&&p.shift===state.shift){row.localState='syncing';paintStatus(state.rows.indexOf(row));}
         }
         try{
           const response=await window.DairyAISyncPolicy.isolate422(entries=>api('/api/v3/collector/collections/batch','POST',{entries,queue_metrics:window.DairyAISyncPolicy?.summarize(allQueue,drainStarted)}),attempted.map(syncPayload),'client_request_id');
           let missing=false;
           for(const p of attempted){
             const out=response.results?.find(x=>x.client_request_id===p.client_request_id);
             if(out?.state==='confirmed'&&Number(out.record?.id)>0){await confirmLocal(p,out.record);confirmed++;}
             else if(out&&['conflict','invalid'].includes(out.state)&&window.DairyAISyncPolicy.classify({status:out.status_code||409})!=='retry'){
               if(window.DairyAISyncPolicy.definitiveQualityRejection(out)&&await store.archiveRejected(p,out.error)){
                 if(state.scope===p.scope){state.queueItems=state.queueItems.filter(x=>x.key!==p.key);if(state.date===p.collection_date&&state.shift===p.shift&&state.queueMap.get(p.farmer_id)?.key===p.key)state.queueMap.delete(p.farmer_id);const row=state.rows.find(r=>r.id===p.farmer_id);if(row&&state.date===p.collection_date&&state.shift===p.shift){row.localState='';row.error='';row.dirty=false;row.draft=row.litres??'';row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';}notification('चुकीची दूध नोंद Sync मधून काढली · बॅकअपमध्ये जतन',true);}
               }else{await flagReview(p,out.error);review++;}
             }
             else missing=true;
           }
           if(missing)throw Error('Missing server acknowledgement');
         }catch(error){
           // Some rows may already have been acknowledged; never recreate them.
           const remaining=new Map((await store.pending(scope)).map(p=>[p.key,p]));
           for(const p of attempted){
             const current=remaining.get(p.key);
             if(current?.client_request_id!==p.client_request_id||current.status!=='QUEUED')continue;
             const policy=window.DairyAISyncPolicy;
             const kind=policy?.classify(error)??([401,403].includes(error.status)?'auth':(!error.status||error.status>=500||[408,425,429].includes(error.status)?'retry':'review'));
             if(kind==='auth'){if(state.scope===scope&&state.token===token)state.authRequired=true;break;}
             if(kind==='review'){await flagReview(current,'नोंद तपासा; माहिती किंवा परवानगी बदलली असू शकते.');review++;continue;}
             const next=policy?.deferred(current,error)??{...current,next_attempt_at:Date.now()+retryDelay(error,current.retry_count||1),last_error:'',retry_exhausted:false};
             await store.put('pending',next);
             scheduleMilkSync(Math.max(0,next.next_attempt_at-Date.now()));
           }
           throw error;
         }
         await new Promise(resolve=>setTimeout(resolve,window.DairyAISyncPolicy?.batchDelay?.()??1500));
       }
       return true;
     });
     if(ran===false)scheduleMilkSync(3000);
     if(confirmed||review){console.info('DairyAI sync', {confirmed,review,drain_seconds:Math.round((Date.now()-drainStarted)/1000)});state.server='online';state.todayKey='';if(review)notification(review+' नोंदी तपासा.',true);}
   }catch(error){
     if(error.status===401||error.status===403){if(state.scope===scope&&state.token===token)state.authRequired=true;}
     else if(window.DairyAISyncPolicy?.classify(error)!=='review')scheduleMilkSync(retryDelay(error,1));
   }finally{
     state.syncing=false;
     if(scope===state.scope){await refreshLocal().catch(()=>{});for(const row of state.rows){
       if(row.localState==='syncing'||row.localState==='queued'){const pending=pendingFor(row);row.localState=pending?.status==='REVIEW'?'review':pending?'queued':'';row.error=pending?.status==='REVIEW'?(pending.last_error||'नोंद तपासा'):'';}
       paintStatus(state.rows.indexOf(row));
     }}
     updateOnline();renderToday();if(touched)await showReceipt();
     // The receipt already updates local milk rows. Only refresh the visible progress counters.
     if(confirmed&&state.view==='today')void refreshToday(true);
     else if(confirmed&&state.view==='milk')v486CollectorProgress();
     if(!milkTimer&&state.queueItems.some(p=>(p.status==='QUEUED'||p.retry_exhausted)&&(!state.draftMap.has(p.farmer_id)||p.sync_attempted)))scheduleMilkSync(1500);
   }
 }
 async function recoverBackup(file) {
   if(!state.scope||!state.cacheAvailable)return notification('या फोनवरील ऑफलाइन यादी आधी उघडा.',true);
   try{
     if(file.size>2*1024*1024)throw Error('बॅकअप CSV 2 MB पेक्षा मोठा आहे');
     const lines=decodeCsv((await file.text()).replace(/^\ufeff/,''));
     const headers=(lines.shift()||[]).map(x=>x.trim());
     const required=['dairy_id','collector_user_id','center_id','sync_status','roll','name','farmer_id',
       'collection_date','shift','milk_type','litres','client_request_id','collection_id','expected_version'];
     if(required.some(x=>!headers.includes(x)))throw Error('हे V3.12 चे ऑफलाइन बॅकअप CSV नाही');
     const field=(line,key)=>line[headers.indexOf(key)]||'';
     const parts=state.scope.split(':');const prepared=[],found=new Set();
     for(const line of lines){
       if(!line.some(x=>x.trim()))continue;
       if(['dairy_id','collector_user_id','center_id'].some((col,i)=>field(line,col)!==parts[i]))
         throw Error('ही फाईल दुसऱ्या डेअरी / संकलक / केंद्राची आहे');
       const farmerId=Number(field(line,'farmer_id'));
       const farmer=state.directory.find(x=>x.id===farmerId&&x.code===field(line,'roll'));
       if(!farmer)throw Error('बॅकअपमधील शेतकरी या केंद्राच्या यादीत नाही');
       const date=field(line,'collection_date'),shift=field(line,'shift');
       const milkType=field(line,'milk_type'),litres=Number(field(line,'litres'));
       if(!/^\d{4}-\d{2}-\d{2}$/.test(date)||!['morning','evening'].includes(shift)||
          !['cow','buffalo'].includes(milkType)||!Number.isFinite(litres)||litres<=0)
         throw Error('बॅकअपमध्ये तारीख/लिटर/सत्र चुकीचे आहे');
       const key=store.rowKey(state.scope,date,shift,farmerId);
       if(found.has(key))throw Error('बॅकअपमध्ये एका शेतकऱ्याची दुहेरी नोंद आहे');
       found.add(key);
       const status=field(line,'sync_status');
       if(!['DRAFT','QUEUED','REVIEW'].includes(status))throw Error('बॅकअपची स्थिती चुकीची आहे');
       const requestId=field(line,'client_request_id'),collectionId=field(line,'collection_id');
       const version=field(line,'expected_version');
       if(status!=='DRAFT'&&!/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(requestId))
         throw Error('मूळ request ID बॅकअपमध्ये नाही; दुहेरी नोंद टाळण्यासाठी आयात थांबवली');
       if(collectionId && (!Number.isSafeInteger(Number(collectionId))||Number(collectionId)<1||!Number.isInteger(Number(version))||Number(version)<1))
         throw Error('दुरुस्तीचा collection ID / version अवैध आहे');
       const collectorFat=field(line,'collector_fat')||null,collectorSnf=field(line,'collector_snf')||null;
       readQuality(collectorFat,'FAT',15);readQuality(collectorSnf,'SNF',20);
       const item={key,scope:state.scope,farmer_id:farmerId,code:farmer.code,name:farmer.name,
         collection_date:date,shift,milk_type:milkType,quantity_litres:litres.toFixed(3),collector_fat:collectorFat,collector_snf:collectorSnf,
         client_request_id:requestId||uuid(),collection_id:collectionId?Number(collectionId):null,
         expected_version:version?Number(version):null,operation:collectionId?'CORRECT':'CREATE',
         status:status==='REVIEW'?'REVIEW':'QUEUED',sync_attempted:status!=='DRAFT',updated_at:new Date().toISOString(),last_error:''};
       prepared.push({item,status});
     }
     if(!prepared.length)throw Error('बॅकअपमध्ये नोंदी नाहीत');
     const existing=await store.pending(state.scope);
     if(prepared.some(({item})=>existing.some(x=>x.key===item.key&&(x.client_request_id!==item.client_request_id||x.quantity_litres!==item.quantity_litres))))
       throw Error('फोनवर दुसरी नोंद आधीच आहे. सुरक्षिततेसाठी आयात थांबवली.');
     if(!window.confirm(`${prepared.length} नोंदी या फोनवर परत आणायच्या? तारीख, लिटर, रोल तपासले आहेत का?`))return;
     for(const {item,status} of prepared){
       if(status==='DRAFT')await store.put('drafts',{...item,status:'DRAFT'});
       else if(!existing.some(x=>x.key===item.key))await store.enqueue(item);
     }
     await load();scheduleMilkSync(0);notification(`${prepared.length} नोंदी फोनवर परत आणल्या. इंटरनेट उपलब्ध झाल्यावर सर्व्हर पुष्टी आपोआप होईल.`);
   }catch(e){notification('बॅकअप आयात: '+e.message,true);}
 }
 async function downloadBackup() {
   try{const total=await store.exportBackup(state.scope);notification(`${total} प्रलंबित/मसुदा नोंदींचा CSV बॅकअप डाउनलोड झाला. फाईल सुरक्षित ठेवा.`);}
   catch(e){notification(e.message,true);}
 }
 async function showConflicts() {
   const conflicts=(await store.pending(state.scope)).filter(x=>x.status==='REVIEW'&&!x.retry_exhausted);
   const localDrafts=(await store.allDrafts(state.scope)).filter(d=>state.rows.some(r=>r.id===d.farmer_id&&!editable(r)&&d.collection_date===state.date&&d.shift===state.shift));
   if(!conflicts.length&&!localDrafts.length)return notification('तपासण्यासारख्या नोंदी नाहीत');
   overlay(`<header><strong>⚠ सर्व्हर/फोन फरक · ${conflicts.length+localDrafts.length}</strong><button data-close>✕</button></header><p class="sheet-note">या नोंदी आपोआप बदलल्या जाणार नाहीत. आधी CSV बॅकअप घ्या, मालकाशी पडताळा.</p><div class="scan-list">${conflicts.map((p,i)=>`<div class="conflictLine"><b>${esc(p.code||p.farmer_id)} · ${esc(p.collection_date)} · ${esc(p.shift)}</b><p>${esc(p.quantity_litres)} L · ${esc(p.last_error)}</p>${p.retry_exhausted?`<button data-retry-conflict="${i}">पुन्हा प्रयत्न करा</button>`:''}<button data-remove-conflict="${i}">पडताळल्यानंतर फोनवरील प्रलंबित नोंद काढा</button></div>`).join('')}${localDrafts.map(d=>`<div class="conflictLine"><b>${esc(d.code)} · ${esc(d.collection_date)} · ${esc(d.shift)}</b><p>${esc(d.quantity_litres)} L · FAT ${esc(d.collector_fat??'—')} · SNF ${esc(d.collector_snf??'—')} · स्थानिक मसुदा जतन आहे; मालकाशी तपासा.</p></div>`).join('')}</div><button class="outline" id="v471DraftBackup">CSV बॅकअप</button>`);
   $('#v471DraftBackup').onclick=downloadBackup;
   $('#dialogBody').querySelectorAll('[data-retry-conflict]').forEach(btn=>btn.onclick=async()=>{
     const p=conflicts[Number(btn.dataset.retryConflict)];
     await store.put('pending',{...p,status:'QUEUED',retry_count:0,retry_exhausted:false,next_attempt_at:0,last_error:''});
     closeOverlay();await load();scheduleMilkSync(0);
   });
   $('#dialogBody').querySelectorAll('[data-remove-conflict]').forEach(btn=>btn.onclick=async()=>{
     const p=conflicts[Number(btn.dataset.removeConflict)];
     if(!window.confirm('सर्व्हरवरील नोंद तपासली आहे आणि CSV बॅकअप घेतला आहे? फोनवरील प्रलंबित नोंदच काढली जाईल.'))return;
     await store.remove('pending',p.key);closeOverlay();await load();notification('फोनवरील प्रलंबित नोंद काढली. सर्व्हरवरील दूध नोंदी बदलल्या नाहीत.');
   });
 }

 // Import suggestions are never submitted without a human confirming row values.
 function reviewSuggestions(items,title){
   const seen={};items.forEach(i=>{seen[i.code]=(seen[i.code]||0)+1;i.needs_review=i.needs_review||
     !/^\d+(?:\.\d{1,3})?$/.test(String(i.litres))||Number(i.litres)<=0||seen[i.code]>1;});
   items.forEach(i=>{if(seen[i.code]>1)i.needs_review=true;});
   const directory=new Map(state.directory.map(f=>[String(f.code),f]));
   const unmatched=items.filter(i=>!directory.has(String(i.code))).length;
   overlay(`<header><strong>${esc(title)}</strong><button data-close>✕</button></header>
     <p class="sheet-note"><strong>${items.length-unmatched} नोंदी या केंद्रात सापडल्या.</strong> ${unmatched?unmatched+' अपरिचित रोल वगळले.':''}
     प्रत्येक नोंद तपासा. निवडलेल्या नोंदी फोनवर सुरक्षित जतन होतील; सर्व्हर पुष्टी नंतरच.</p>
     <div class="scan-list">${items.map((x,i)=>`<label class="scan-choice ${x.needs_review?'uncertain':''}">
     <input type="checkbox" data-pick="${i}" ${x.litres&&!x.needs_review&&directory.has(String(x.code))?'checked':''} ${x.litres&&directory.has(String(x.code))?'':'disabled'}>
     <span><b>${esc(x.code||'रोल नाही')}</b> · ${esc(directory.get(String(x.code))?.name||'अनोळखी')} · ${esc(x.litres||'अस्पष्ट')} L</span>
     <span>${x.needs_review?'⚠ तपासा':directory.has(String(x.code))?'✓':'—'}</span></label>`).join('')}</div>
     <button class="saveBtn" id="applySuggestions">✓ निवडलेल्या सर्व नोंदी फोनवर जतन करा</button>`);
   $('#applySuggestions').onclick=async()=>{
     if(demo)return notification('नमुना स्क्रीन; जतन नाही');
     const btn=$('#applySuggestions');btn.disabled=true;
     try{
       const selected=[...$('#dialogBody').querySelectorAll('[data-pick]:checked')].map(el=>items[Number(el.dataset.pick)]);
       if(!selected.length)return notification('किमान एक नोंद निवडा',true);
       if(new Set(selected.map(x=>x.code)).size!==selected.length)throw Error('एका रोलच्या दोन नोंदी निवडल्या आहेत.');
       if(!state.cacheAvailable)throw Error('फोनचा सुरक्षित स्टोरेज उपलब्ध नाही. जतन केलेले नाही.');
       const old=await store.snapshots(state.scope,state.date,state.shift);
       const byId=new Map(old.map(x=>[x.id,x]));let saved=0,errors=0;
       for(const x of selected){
         const f=directory.get(String(x.code));if(!f){errors++;continue;}
         const row=state.rows.find(r=>r.id===f.id)||{...f,...byId.get(f.id),draft:'',dirty:false};
         if(!editable(row)){errors++;continue;}
         row.draft=x.litres;row.dirty=true;
         if(x.needs_review)row.scanReview=true;
         try{await queueRow(row);saved++;}catch(e){errors++;row.error=e.message;}
       }
       closeOverlay();renderRows();
       if(errors)notification(errors+' नोंदी तपासा.',true);
       if(saved&&navigator.onLine&&state.token)scheduleMilkSync(0);
     }catch(e){notification(e.message,true);}finally{btn.disabled=false;}
   };
 }

 async function photoPreview(file){if(demo)return notification('नमुना स्क्रीन: प्रतिमा स्कॅन सर्व्हरवर उपलब्ध नाही.');if(!navigator.onLine)return notification('स्कॅनसाठी इंटरनेट आवश्यक आहे',true);if(file.size>8*1024*1024)return notification('फोटो 8 MB पेक्षा कमी असावा',true);notification('फोटो तपासला जात आहे. LLM धीमा असल्यास जतन प्रक्रिया थांबणार नाही.');try{let form=new FormData();form.append('file',file,file.name||'milk.jpg');const controller=new AbortController();const limit=setTimeout(()=>controller.abort(),60000);let response;try{response=await fetch('/api/v3/collector/scan-preview',{method:'POST',headers:{Authorization:'Bearer '+state.token},body:form,signal:controller.signal})}finally{clearTimeout(limit)}const out=await response.json().catch(()=>({detail:'अवैध प्रतिसाद'}));if(!response.ok)throw Error(out.detail||'फोटो स्कॅन झाला नाही');let suggestions=out.rows.map(r=>({code:r.code,litres:r.litres,needs_review:r.needs_review}));notification(`${suggestions.length} ओळी · ${out.unmatched_count} या केंद्राबाहेरील/अनोळखी ओळी वगळल्या`);reviewSuggestions(suggestions,'फोटो स्कॅन · नोंदी तपासा');}catch(ex){notification(ex.name==='AbortError'?'स्कॅन 60 सेकंदात पूर्ण झाला नाही. पुन्हा प्रयत्न करा.':ex.message,true)}}
 function decodeCsv(text){const rows=[];let cell='',row=[],quoted=false;const add=()=>{row.push(cell);cell=''};for(let i=0;i<text.length;i++){let c=text[i];if(c==='"'){if(quoted&&text[i+1]==='"'){cell+='"';i++}else quoted=!quoted}else if(!quoted&&(c===','||c==='\t'||c===';')){add()}else if(!quoted&&(c==='\n'||c==='\r')){if(c==='\r'&&text[i+1]==='\n')i++;add();if(row.some(x=>x.trim()))rows.push(row);row=[]}else cell+=c}add();if(row.some(x=>x.trim()))rows.push(row);return rows;}
 async function importCsv(file){try{if(file.size>1024*1024)throw Error('CSV फाइल 1 MB पेक्षा लहान असावी');const csv=decodeCsv((await file.text()).replace(/^\ufeff/,''));if(csv.length<2)throw Error('CSV मध्ये नोंदी नाहीत');const head=csv[0].map(x=>x.trim().toLowerCase());const idx=(names)=>head.findIndex(h=>names.some(n=>h===n||h.includes(n)));const code=idx(['roll','code','customer','farmer id','शेतकरी क्रमांक','रोल']),litre=idx(['litre','liter','quantity','milk','लिटर','प्रमाण']);if(code<0||litre<0)throw Error('CSV मध्ये roll/code आणि litres/quantity कॉलम आवश्यक');const items=csv.slice(1,301).map(row=>({code:(row[code]||'').trim(),litres:(row[litre]||'').trim(),needs_review:false})).filter(x=>x.code);reviewSuggestions(items,'CSV आयात · नोंदी तपासा');}catch(ex){notification(ex.message,true)}}
 const devanagari='०१२३४५६७८९';function normalizeDigits(s){return String(s).replace(/[०-९]/g,c=>String(devanagari.indexOf(c)))}
 function parseVoiceCommand(s){const text=normalizeDigits(s.toLowerCase()).replace(/,/g,'.').replace(/रोल\s*क्रमांक/g,'रोल नंबर');const roll=text.match(/(?:रोल(?:\s*नंबर)?|क्रमांक|roll(?:\s*number)?)\s*[:#-]?\s*(\d{1,8})/i);const liters=text.match(/(?:लिटर|litre|liter|दूध|प्रमाण)\s*[:=-]?\s*(\d+(?:\.\d{1,3})?)/i)||text.match(/(\d+(?:\.\d{1,3})?)\s*(?:लिटर|litre|liter)/i);return roll&&liters?{code:roll[1],litres:liters[1]}:null}
 function voiceEntry(){const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SpeechRecognition){notification('या ब्राउझरमध्ये मराठी Speech Recognition उपलब्ध नाही. कीबोर्ड / CSV वापरा.',true);return}let rec=new SpeechRecognition();rec.lang='mr-IN';rec.interimResults=true;rec.continuous=false;overlay('<header><strong>आवाजाने दूध नोंद</strong><button data-close>✕</button></header><p>उदा. “रोल नंबर १०१ लिटर ८.५”</p><div id="voiceText" class="voiceText">ऐकत आहे…</div><p class="sheet-note">बोललेले शब्द दिसतील; तपासूनच सेव्ह करा.</p><button class="saveBtn" id="voiceApply" disabled>स्प्रेडशीटमध्ये भरा</button>');state.voice=rec;let parsed=null;rec.onresult=e=>{let text=Array.from(e.results).map(r=>r[0].transcript).join(' ');$('#voiceText').textContent=text;parsed=parseVoiceCommand(text);$('#voiceApply').disabled=!parsed};rec.onerror=e=>{$('#voiceText').textContent='आवाज ओळखता आला नाही: '+e.error};rec.onend=()=>{state.voice=null};$('#voiceApply').onclick=()=>{if(!parsed)return;const idx=state.rows.findIndex(r=>String(r.code)===String(parsed.code));if(idx<0){notification('या पानावर रोल '+parsed.code+' नाही. प्रथम रोल शोधा.',true);closeOverlay();return}if(!canEdit(state.rows[idx]))return notification('ही नोंद येथे बदलता येत नाही',true);state.rows[idx].draft=parsed.litres;state.rows[idx].dirty=true;trackDraftWrite(state.rows[idx]);closeOverlay();renderRows();focusGrid(idx,1);notification('आवाजातील नोंद भरली; खात्री करून जतन करा.');};try{rec.start()}catch(ex){notification(ex.message,true)}}
 function overlay(content){$('#dialogBody').innerHTML=content;$('#dialog').hidden=false;$('#dialog').onclick=e=>{if(e.target.id==='dialog')closeOverlay()};$('#dialogBody').querySelector('[data-close]')?.addEventListener('click',closeOverlay)}function closeOverlay(){if(state.voice){try{state.voice.stop()}catch{}state.voice=null}$('#dialog').hidden=true}
 // Collector can invite an existing farmer in the assigned centre, including later resends.
 // The authenticated backend produces the link; the device opens WhatsApp only
 // when the collector taps Send, avoiding async popup blockers.
 async function collectorFarmerShare(farmer,direct=false){
   if(demo)return notification('नमुना स्क्रीन: लिंक उपलब्ध नाही');
   try{
     const invite=await api(`/api/v3/onboarding/staff/farmers/${farmer.id}/invite`,'POST',{});
     if(!/^[6-9]\d{9}$/.test(invite.phone||'')||!/^https:\/\//.test(invite.url||''))
       throw Error('WhatsApp पाठवण्यासाठी योग्य फोन आणि सार्वजनिक HTTPS URL आवश्यक आहे');
     const msg=`नमस्कार ${farmer.name}, माझी डेअरी अॅप सक्रिय करण्यासाठी ही वैयक्तिक लिंक उघडा: ${invite.url}. लिंक २४ तास वैध आहे. ही लिंक इतरांना पाठवू नका.`;
     const whatsapp=`https://wa.me/91${invite.phone}?text=${encodeURIComponent(msg)}`;
     if(direct){location.href=whatsapp;return;}
     overlay(`<header><strong>शेतकरी नोंदला ✓</strong><button type="button" data-close>✕</button></header>
       <p class="farmerAddedName">${esc(farmer.code)} · ${esc(farmer.name)}</p>
       <p class="sheet-note">शेतकऱ्याला अॅपची लिंक पाठवण्यासाठी WhatsApp उघडा. मेसेज तयार असेल; Send तुम्ही दाबा.</p>
       <a class="saveBtn collectorInviteLink" target="_blank" rel="noopener noreferrer" href="${esc(whatsapp)}">◉ WhatsApp वर लिंक पाठवा</a>
       <button type="button" class="outline" data-close>नंतर पाठवेन</button>`);
     $('#dialogBody').querySelectorAll('[data-close]').forEach(b=>b.onclick=closeOverlay);
   }catch(ex){
     overlay(`<header><strong>शेतकरी जतन झाला ✓</strong><button type="button" data-close>✕</button></header>
      <p class="farmerAddedName">${esc(farmer.code)} · ${esc(farmer.name)}</p>
      <p class="sheet-note error">WhatsApp लिंक तयार झाली नाही: ${esc(ex.message)}. शेतकरी पुन्हा तयार करू नका.</p>
      <button id="retryFarmerInvite" class="saveBtn" type="button">लिंक पुन्हा तयार करा</button>`);
     $('#retryFarmerInvite').onclick=()=>void collectorFarmerShare(farmer);
   }
 }
 function registerModal(){
   overlay(`<header><strong>शेतकरी जोडा</strong><button type="button" data-close>✕</button></header>
     <p class="sheet-note">${esc(state.center.name)} · या केंद्रासाठी नवीन शेतकरी</p>
     <form id="regForm" class="collectorSimpleFarmer">
       <p class="sheet-note" id="collectorRollPreview" role="status">रोल क्रमांक सर्व्हरकडून आपोआप दिला जाईल…</p>
       <label>शेतकऱ्याचे नाव<input required name="name" maxlength="120" autocomplete="name" autofocus></label>
       <label>WhatsApp मोबाईल (१० अंक)<input required name="phone" type="tel" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" autocomplete="tel"></label>
       <details><summary>अधिक माहिती (ऐच्छिक)</summary>
         <label>गाव<input name="village" maxlength="100"></label>
         <label>दूध वर्ग<select name="milk_category"><option value="COW1">गाय</option><option value="BUFFALO">म्हैस</option></select></label></details>
       <p class="sheet-note">इतर तपशील व बँक माहिती मालक पडताळेल.</p>
       <button class="saveBtn" type="submit">शेतकरी जतन करा → WhatsApp</button>
     </form>`);
   api(`/api/v3/centers/${Number(state.center.id)}/next-roll`,'GET').then(data=>{
     const preview=$('#collectorRollPreview');if(preview)preview.textContent=`रोल क्रमांक #${data.roll} (जतन केल्यावर अंतिम)`;
   }).catch(()=>{const preview=$('#collectorRollPreview');if(preview)preview.textContent='रोल क्रमांक जतन केल्यावर दिला जाईल';});
   $('#regForm').onsubmit=async e=>{
     e.preventDefault();if(demo){notification('नमुना मोडमध्ये नोंदणी जतन होत नाही');closeOverlay();return;}
     const button=e.currentTarget.querySelector('button[type="submit"]');
     if(button.disabled)return;
     const body=Object.fromEntries(new FormData(e.target));
     if(!/^[6-9]\d{9}$/.test(body.phone||'')){notification('१० अंकी योग्य मोबाइल भरा',true);return;}
     button.disabled=true;button.textContent='जतन होत आहे…';
     try{
       const created=await api('/api/v3/collector/farmers','POST',body);
       state.directory=state.directory.filter(f=>f.id!==created.id).concat({...created,village:body.village||'',milk_category:body.milk_category||'COW1'});renderDirectory();if(state.device&&state.cacheAvailable){state.device={...state.device,farmers:state.directory};await store.put('meta',{key:'device',device:state.device}).catch(()=>{});}
       state.term=created.code;$('#farmerSearch').value=created.code;
       try{await load();}catch(err){notification('शेतकरी जतन झाला; यादी रिफ्रेश करा. '+err.message,true)}
       await collectorFarmerShare({...created,phone:body.phone});
     }catch(ex){notification(ex.message,true);button.disabled=false;button.textContent='शेतकरी जतन करा → WhatsApp';}
   };
 }

 // Feed is deliberately online-only: the backend must reserve stock and calculate price.
 // Never confuse Customer.id with the index of a paginated milk register.
 async function feedModal(farmer){
   if(!farmer||!Number.isSafeInteger(Number(farmer.id))||Number(farmer.id)<=0){
     notification('शेतकरी सापडला नाही. पुन्हा शोधून निवडा.',true);return;
   }
   if(!demo&&!state.token){notification('नोंद करण्यासाठी आधी लॉगिन करा.',true);return;}
   try{
     // A previous failed milk search must not prevent a new network attempt.
     let response;
     if(demo)response={products:[{id:1,name:'कापूस पेंड',unit:'BAG',price:'150.00',available:'100'},{id:2,name:'मका पशुखाद्य',unit:'KG',price:'35.00',available:'50'}]};
     else {
       let onlineError=null;
       if(navigator.onLine){try{response=await api('/api/v3/collector/feed-products');if(state.cacheAvailable&&state.scope)await store.put('meta',{key:'feed-products:'+state.scope,products:response.products,updated_at:new Date().toISOString()});}catch(ex){onlineError=ex;}}
       if(!response){const cached=state.cacheAvailable&&state.scope?await store.get('meta','feed-products:'+state.scope):null;response={products:cached?.products||[]};if(!cached)throw onlineError||Error('पशुखाद्य यादी पहिल्यांदा इंटरनेट असताना उघडा; त्यानंतर ऑफलाइन नोंद करता येईल.');}
     }
     const products=(response.products||[]).filter(p=>Number(p.available)>0);
     const allProducts=response.products||[];
     const productById=new Map(products.map(p=>[String(p.id),p]));
     const options=products.map(p=>`<option value="${Number(p.id)}">${esc(p.name)} · ₹${esc(p.price)} / ${esc(p.unit)} (साठा ${esc(p.available)})</option>`).join('');
     overlay(`<header><strong>पशुखाद्य विक्री</strong><button type="button" data-close aria-label="बंद करा">✕</button></header>
       <p class="feedFarmerIdentity">${esc(farmer.name)} · रोल ${esc(farmer.code)}</p>
       ${products.length?`<form id="feedForm">
         <label>पशुखाद्य प्रकार<select name="product_id" required>${options}</select></label>
         <label>प्रमाण<input name="quantity" type="number" step="0.001" min="0.001" inputmode="decimal" required value="1"></label>
         <label>पेमेंट<select name="payment_mode"><option value="BILL">दूध बिलातून</option><option value="CASH">आत्ता रोख</option><option value="UPI">UPI</option></select></label><label class="v533-total-label">एकूण रक्कम<output data-v533-total>—</output></label><label class="v533-manual"><span data-v533-amount-label>बिलातून कपात ₹</span><input name="payment_amount" data-v533-amount inputmode="decimal" autocomplete="off"><small>रिकामे = संपूर्ण रक्कम</small></label><div data-v533-payment-result class="v533-payment-result"></div><p id="feedEstimate" class="feedEstimate" aria-live="polite"></p>
         <p id="feedFormError" class="feedFormError" role="alert" aria-live="assertive" hidden></p>
         <button type="submit" class="saveBtn" id="feedSubmit">पशुखाद्य विक्री जतन करा</button>
         </form>`:`<p class="feedFormError" role="status">${allProducts.length?'सध्या कोणत्याही पशुखाद्याचा साठा उपलब्ध नाही. मालकाशी संपर्क करा.':'अजून पशुखाद्याचा दर किंवा साठा सेट झालेला नाही. मालकाशी संपर्क करा.'}</p>`}`);
     const form=$('#feedForm');if(!form)return;DairyAIRegister486.productChoices(form.elements.product_id,products,undefined,{quantity:form.elements.quantity,keyboard:true});
     DairyAIRegister486.paymentChooser(form.elements.payment_mode);window.DairyAIEntryKeys?.bind(form,{fields:()=>[form.elements.product_id,form.elements.quantity,form.elements.payment_mode,form.elements.payment_amount],save:()=>form.requestSubmit()});
     const button=$('#feedSubmit'),error=$('#feedFormError'),estimate=$('#feedEstimate');
     let savedKey=null,savedPayload=null;
     const readOrder=()=>{
       const data=Object.fromEntries(new FormData(form));
       const product=productById.get(String(data.product_id));
       const raw=String(data.quantity||'').trim(),quantity=Number(raw);
       if(!product)throw Error('पशुखाद्य प्रकार निवडा.');
       if(Number(product.price)<=0)throw Error('मालकाकडून विक्री दर नोंदवा.');
       if(!/^\d+(?:\.\d{1,3})?$/.test(raw)||!Number.isFinite(quantity)||quantity<=0)
         throw Error('योग्य प्रमाण भरा (जास्तीत जास्त ३ दशांश).');
       if(quantity>Number(product.available))throw Error(`पुरेसा साठा नाही. उपलब्ध: ${product.available} ${product.unit}`);
       const amount=DairyAIRegister486.lineTotal(raw,product.price),payment_mode=data.payment_mode||'BILL',allocation=DairyAIRegister486.paymentAllocation(amount,payment_mode,data.payment_amount);
       return {product,quantity:raw,amount:Number(amount),productId:Number(product.id),payment_mode,allocation};
     };
     const updateEstimate=()=>{
       try{const order=readOrder();DairyAIRegister486.paintPayment(form,order.amount,order.payment_mode,form.elements.payment_amount.value);estimate.textContent=`उपलब्ध साठा ${order.product.available} ${order.product.unit}`;
         error.hidden=true;error.textContent='';}
       catch(ex){estimate.textContent='';error.hidden=false;error.textContent=ex.message;}
     };
     form.elements.payment_mode.addEventListener('change',()=>{form.elements.payment_amount.value='';});form.addEventListener('input',updateEstimate);form.addEventListener('change',updateEstimate);updateEstimate();DairyAIRegister486.advise(form.elements.quantity,()=>({kind:'feed',day:v487FeedToday(),farmer_id:farmer.id,product_id:form.elements.product_id.value,quantity:form.elements.quantity.value,unit:productById.get(form.elements.product_id.value)?.unit}),api);
     form.onsubmit=async event=>{
       event.preventDefault();if(button.disabled)return;
       let order;try{order=readOrder();}catch(ex){error.hidden=false;error.textContent=ex.message;return;}
       if(demo){error.hidden=false;error.textContent='हा नमुना आहे. खरी विक्री जतन झालेली नाही.';return;}
       const payloadKey=JSON.stringify([farmer.id,v487FeedToday(),order.productId,order.quantity,order.payment_mode,order.allocation.selected,String(order.product.price)]);
       if(payloadKey!==savedPayload){savedKey=uuid();savedPayload=payloadKey;}
       const body={customer_id:Number(farmer.id),sale_date:v487FeedToday(),
         idempotency_key:savedKey,items:[{product_id:order.productId,quantity:order.quantity,expected_selling_price:String(order.product.price)}],payment_mode:order.payment_mode,payment_amount:order.allocation.selected,auto_notify:false};
       button.disabled=true;button.textContent='विक्री जतन करत आहोत…';error.hidden=true;
       try{
         if(!state.cacheAvailable||!state.scope)throw Error('या फोनवर सुरक्षित ऑफलाइन जतन उपलब्ध नाही. इंटरनेट जोडून पुन्हा प्रयत्न करा.');
         const pending={key:body.idempotency_key,scope:state.scope,payload:body,payload_schema_version:1,status:'QUEUED',created_at:new Date().toISOString(),farmer_name:farmer.name,farmer_code:farmer.code,product_name:order.product.name,quantity:order.quantity,unit:order.product.unit,estimated_amount:order.amount};
         await store.enqueueFeed(pending);
         state.feedQueue=await store.feedPending(state.scope);
         closeOverlay();
         if(navigator.onLine)scheduleFeedSync(0);
         paintFeedSyncStatus();void v487RefreshCollectorFeed();
       }catch(ex){error.hidden=false;error.textContent=ex.message;}
       finally{button.disabled=false;button.textContent='पशुखाद्य विक्री जतन करा';}
     };
   }catch(ex){notification('पशुखाद्य साठा/दर मिळाले नाहीत: '+ex.message,true);}
 }
 async function recent(){if(state.active<0)return notification('प्रथम शेतकरी निवडा',true);const row=state.rows[state.active];try{const r=demo?{rows:[]}:await api('/api/v3/recent/'+row.id+'?days=3');$('#recent').hidden=false;$('#recent').innerHTML=`<strong>रोल ${esc(row.code)} · मागील ३ दिवस</strong>${r.rows.map(x=>`<div>${esc(x.collection_date)} · ${x.shift==='morning'?'सकाळ':'संध्याकाळ'} · ${esc(x.litres)} L</div>`).join('')||'<div>नोंदी नाहीत</div>'}`;}catch(ex){notification(ex.message,true)}}
 window.DairyAIUpdateGuard=async()=>{
   // Unauthenticated login/setup pages are safe to update (IDB is untouched).
   if(!state.token)return {home:!!$('#collectorPassword')||!!$('#d461CollectorSetup'),blocked:!!$('#collectorLoginSubmit')?.disabled||!!$('#d461CollectorSetup button[type=submit]')?.disabled};
   const idle=()=>['home','milk','today','farmers'].includes(state.view)&&!!$('#dialog')?.hidden;
   const busy=()=>!!globalThis.document?.querySelector('.v486-batch [data-save]:disabled')?.disabled||state.syncing||state.feedSyncing||state.writes.size||state.busy.size||collectorSale.busy||collectorSale.edit||collectorSale.request||['csLitres','csFat','csSnf'].some(id=>$('#'+id)?.value?.trim());
   if(!state.scope||!idle())return {home:false,blocked:true};
   if(!state.cacheAvailable||busy())return {home:true,blocked:true,message:'या फोनवरील नोंदी जतन होत आहेत किंवा तपासता आल्या नाहीत.'};
   const scope=state.scope,token=state.token,day=state.date,shift=state.shift;
   const [,drafts]=await Promise.all([store.pending(scope),store.allDrafts(scope),store.feedPending(scope)]);
   const persisted=new Map(drafts.map(d=>[d.key,d]));
   // A dirty row may already be a durable draft. Verify its current values
   // rather than requiring it to be sent to the server before the update.
   const unsaved=state.rows.some(row=>{
     if(!row.dirty)return false;
     const d=persisted.get(rowIdentity(row,day,shift));
     return !d||String(d.quantity_litres??'')!==String(row.draft??'')||
       String(d.collector_fat??'')!==String(row.draftFat??row.collector_fat??'')||
       String(d.collector_snf??'')!==String(row.draftSnf??row.collector_snf??'')||
       d.collection_id!==(row.collection_id||null)||d.expected_version!==(row.version||null)||
       d.milk_type!==(row.milk_type||(row.milk_category==='BUFFALO'?'buffalo':'cow'));
   });
   return {home:state.scope===scope&&state.token===token&&state.date===day&&state.shift===shift&&idle(),
     blocked:!!(unsaved||busy()||!state.cacheAvailable),message:unsaved?'अपूर्ण नोंदी आधी फोनवर जतन करा.':undefined};
 };
 if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js',{updateViaCache:'none'}).catch(()=>{});
 document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'&&!e.defaultPrevented){e.preventDefault();saveAll();}});


 // v486: shared register controls. The normal collector keypad and sync protocol are unchanged.
 function v486CollectorProgress(){
   if(demo||!state.scope)return;const scope=state.scope,day=state.date;
   const opts={local:{scope:'collector:'+scope,read:async key=>(await store.get('meta',key))?.value,write:(key,value)=>store.put('meta',{key,value}),changes:()=>store.progressChanges(scope,day,5)},api:(...args)=>{if(scope!==state.scope)throw Error('Account changed');return api(...args);},params:{start:state.date,end:state.date,shift:state.shift},notify:notification,refresh:v486CollectorProgress,
     jump:async r=>{state.date=r.date;state.shift=r.shift;$('#collectDate').value=state.date;document.querySelectorAll('[data-shift]').forEach(x=>x.classList.toggle('active',x.dataset.shift===state.shift));state.todayKey='';state.todayProgress=null;setCollectorView('milk');const f=state.directory.find(x=>Number(x.id)===r.farmer_id);if(!f)throw Error('शेतकरी यादी अद्ययावत करा');state.term=String(f.code);$('#farmerSearch').value=state.term;await load();await pickRoll(f.id);}};
   const host=state.view==='today'?$('#v486DayProgress'):$('#v486MilkProgress');
   if(host&&!host.closest('[hidden]'))DairyAIRegister486.progress(host,opts);
 }
 function v486CollectorDeleteButton(g,e){
   if(e.delivery_state==='SENT'&&!e.pending_review)return '';
   if((e.canDelete||e.state==='review')&&(e.pendingKey||e.draftKey))return '<button type="button" class="v486-delete" data-v486-local="'+esc(e.pendingKey||e.draftKey)+'" data-draft="'+(e.draftKey?'1':'0')+'" aria-label="नोंद हटवा">'+DairyAIRegister486.icon('trash')+'</button>';
   if(e.editable&&e.id&&e.version&&navigator.onLine&&!e.pendingKey&&!e.draftKey)return '<button type="button" class="v486-delete" data-v486-remote="'+Number(e.id)+'" data-version="'+Number(e.version)+'" data-farmer="'+Number(g.id)+'" data-day="'+esc(e.day||state.date)+'" data-entry-shift="'+esc(e.shift||state.shift)+'" aria-label="नोंद हटवा">'+DairyAIRegister486.icon('trash')+'</button>';
   return '';
 }
 async function v486CollectorRefresh(farmerId,day=state.date,sh=state.shift){
   if(state.cacheAvailable&&farmerId){const key=store.rowKey(state.scope,day,sh,farmerId);await store.remove('snapshots',key).catch(()=>{});}
   state.todayProgress=null;state.todayKey='';state.historySnapshots=[];state.historySnapshotKey='';
   if(state.cacheAvailable){state.queueItems=await store.pending(state.scope);await load();}else await load();
   await refreshToday(true);renderToday();renderRecent();v486CollectorProgress();
 }
 async function v486RemoteDelete(id,version,farmerId,day=state.date,sh=state.shift,refresh){
   const scope=state.scope;
   if(state.syncing||state.savingEntry)throw Error('नोंदी जतन होत आहेत. पुन्हा प्रयत्न करा.');
   const refreshAll=async()=>{if(scope!==state.scope)return;await v486CollectorRefresh(farmerId,day,sh);await refresh?.();};
   const result=await api('/api/v3/register/milk/'+id+'?expected_version='+version,'DELETE');
   await store.progressDelete(scope,id,version).catch(()=>{});DairyAIRegister486.invalidateProgress('collector:'+scope);
   if(scope!==state.scope)return;
   state.rows=state.rows.map(r=>Number(r.collection_id)===Number(id)?{...r,collection_id:null,version:null,litres:null,draft:null,collector_fat:null,collector_snf:null,draftFat:null,draftSnf:null,status:'EMPTY',localState:'',editable:true}:r);
   state.historySnapshots=(state.historySnapshots||[]).filter(r=>Number(r.collection_id)!==Number(id));state.todayProgress=null;state.todayKey='';renderRecent();
   DairyAIRegister486.undo(result,(...args)=>{if(scope!==state.scope)throw Error('Account changed');return api(...args).then(r=>{DairyAIRegister486.invalidateProgress('collector:'+scope);return r;});},refreshAll,notification);
   await refreshAll();
 }
 document.addEventListener('click',e=>{
   const b=e.target.closest('[data-v486-local],[data-v486-remote],[data-v486-feed-local],[data-v486-feed-request],[data-v487-feed-delete]');if(!b||b.disabled)return;e.preventDefault();e.stopPropagation();b.disabled=true;
   const scope=state.scope;
   void(async()=>{try{
     if(b.dataset.v486Remote){await v486RemoteDelete(Number(b.dataset.v486Remote),Number(b.dataset.version),Number(b.dataset.farmer),b.dataset.day||state.date,b.dataset.entryShift||state.shift,state.view==='today'&&state.historyMode&&state.historyFarmer?()=>farmerHistory(state.historyFarmer):undefined);return;}
     if(b.dataset.v487FeedDelete){
       if(state.view!=='feed'||!v487Feed.registerOpen)return;
       const id=Number(b.dataset.v487FeedDelete),row=v487Feed.displayRows?.find(r=>Number(r.id)===id),path='/api/v3/register/feed/'+id;
       try{await api(path+'/delete-pending','POST',{expected_farmer_id:Number(b.dataset.farmer),expected_sale_total:b.dataset.total});}
       catch(e){if(scope!==state.scope)return;const ack=await api(path+'/status').catch(()=>null);if(!ack?.voided||Number(ack.farmer_id)!==Number(b.dataset.farmer)||Number(ack.total)!==Number(b.dataset.total))throw e;}
       if(scope!==state.scope)return;
       v528CollectorClearWarning();if(b.closest('#dialog'))closeOverlay();
       const keep=r=>Number(r.id)!==id;
       v487Feed.rows=v487Feed.rows.filter(keep);v487Feed.displayRows=(v487Feed.displayRows||[]).filter(keep);
       if(v487Feed.dayEntries)v487Feed.dayEntries.rows=v487Feed.dayEntries.rows.filter(r=>Number(r.sale_id)!==id);
       b.closest('.v513-feed-row,.v487-feed-record')?.remove();
       if(row&&state.cacheAvailable&&v487Feed.dayEntries?.day===row.date)void store.put('meta',{key:'v519-feed-day:'+scope+':'+row.date,rows:v487Feed.dayEntries.rows}).catch(()=>{});
       void v487RefreshCollectorFeed().catch(()=>{});void v518RefreshCollectorProducts(scope);void refreshToday(true);return;
     }
     if(b.dataset.v486FeedRequest){await api('/api/v3/register/feed/'+b.dataset.v486FeedRequest+'/cancel-request','POST',{reason:'Wrong entry'});b.disabled=true;b.innerHTML=DairyAIRegister486.icon('check');b.removeAttribute('data-v486-feed-request');notification('रद्द करण्याची विनंती मालकाकडे नोंदली');if(b.closest('#dialog'))closeOverlay();return;}
     const removed=await store.withSyncLock(scope,async()=>{
       if(b.dataset.v486FeedLocal){const r=(await store.feedPending(scope)).find(x=>x.key===b.dataset.v486FeedLocal);if(!r||r.retry_count||r.last_attempt_at)return false;await store.removeFeed(r.key);return true;}
       const key=b.dataset.v486Local;
       if(b.dataset.draft==='1'){await store.remove('drafts',key);return true;}
       const r=(await store.pending(scope)).find(x=>x.key===key);if(!r)return false;if(r.status==='REVIEW'&&!r.retry_exhausted)return store.archiveRejected(r,r.last_error||'Set aside by collector');if(r.sync_attempted||r.retry_count||r.status!=='QUEUED')return false;await store.remove('pending',key);return true;
     });
     if(!removed)throw Error('नोंद पाठवली जात आहे. अद्ययावत करा.');
     if(scope!==state.scope)return;
     if(b.dataset.v486FeedLocal){if(b.closest('#dialog'))closeOverlay();if(scope!==state.scope)return;v528CollectorClearWarning();b.closest('.v513-feed-row,.v487-feed-record')?.remove();state.feedQueue=await store.feedPending(scope).catch(()=>state.feedQueue.filter(r=>r.key!==b.dataset.v486FeedLocal));paintFeedSyncStatus();void v487RefreshCollectorFeed().catch(()=>{});return;}else{state.draftMap.clear();state.queueMap.clear();await v486CollectorRefresh();if(state.view==='today'&&state.historyMode&&state.historyFarmer)await farmerHistory(state.historyFarmer);}
     notification('नोंद हटवली');
   }catch(ex){notification(ex.message,true);}finally{b.disabled=false;}
})();
 },true);
 async function v486CollectorGrid(){
   const host=$('#collectorFarmerHistoryRows'),farmerId=state.historyFarmer,scope=state.scope,seq=state.farmerHistorySeq;
   const f=state.directory.find(x=>Number(x.id)===Number(farmerId));if(!f||!host)return;
   const start=$('#collectorHistoryStart').value,end=$('#collectorHistoryEnd').value;
   const base=state.farmerHistoryRows||[],pending=state.cacheAvailable?await store.pending(scope):[],localDrafts=state.cacheAvailable?await store.allDrafts(scope):[];
   if(scope!==state.scope||seq!==state.farmerHistorySeq||!host.isConnected)return;
   const draftKey=scope+'|'+farmerId+'|'+start+'|'+end;
   if(!state.v486GridDraftSets)state.v486GridDraftSets=new Map();
   if(!state.v486GridDraftSets.has(draftKey))state.v486GridDraftSets.set(draftKey,new Map());
   const drafts=state.v486GridDraftSets.get(draftKey),writes=new Map(),defaultType=f.milk_category==='BUFFALO'?'buffalo':'cow',rows=[];
   const key=(day,sh,type)=>day+'|'+sh+'|'+type;
   const locked=day=>day>now()||(state.v486Locks||[]).some(p=>p.start<=day&&day<=p.end);
   for(let d=new Date(start+'T00:00:00Z');d<=new Date(end+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+1)){
     const day=d.toISOString().slice(0,10),types=new Set(base.filter(r=>r.collection_date===day).map(r=>r.milk_type));if(!types.size)types.add(defaultType);
     for(const type of types){const line={label:day.slice(8)+'/'+day.slice(5,7)+(types.size>1?(type==='cow'?' गा':' म्ह'):'')};
       for(const sh of ['morning','evening']){
         const rec=base.find(r=>r.collection_date===day&&r.shift===sh&&r.milk_type===type),p=pending.find(r=>Number(r.farmer_id)===Number(farmerId)&&r.collection_date===day&&r.shift===sh),k=key(day,sh,type),draft=drafts.get(k);
         // The existing collector outbox is keyed by farmer/date/shift, not type.
         // Do not overwrite a different type or a request that has started syncing.
         const otherType=base.some(r=>r.collection_date===day&&r.shift===sh&&r.milk_type!==type),source=draft||(p?.milk_type===type?p:null)||rec||{};
         const local=localDrafts.find(x=>Number(x.farmer_id)===Number(farmerId)&&x.collection_date===day&&x.shift===sh&&x.milk_type===type);
         const compatible=local&&Number(local.collection_id||0)===Number(rec?.id||0)&&Number(local.expected_version||0)===Number(rec?.version||0);
         const chosen=draft||(compatible?local:null)||source;
         const before=new Date(day+'T00:00:00Z');before.setUTCDate(before.getUTCDate()-3);const from=before.toISOString().slice(0,10),prior=base.filter(x=>x.collection_date>=from&&x.collection_date<day&&x.shift===sh&&x.milk_type===type&&Number(x.litres)>0),baseline=prior.length?prior.reduce((n,x)=>n+Number(x.litres),0)/prior.length:null;
         const item={k,day,sh,type,rec,baseline,warning:baseline!=null&&Number(chosen.litres??chosen.quantity_litres)>0&&Math.abs(Number(chosen.litres??chosen.quantity_litres)-baseline)>=10,values:{litres:chosen.litres??chosen.quantity_litres??'',fat:chosen.fat??chosen.collector_fat??'',snf:chosen.snf??chosen.collector_snf??''},rate:draft||compatible?null:rec?.rate,amount:draft||compatible?null:rec?.amount,changed:!!draft||!!compatible,editable:state.cacheAvailable&&!locked(day)&&!p&&!otherType&&(!local||compatible)&&(!rec||rec.editable),deletable:!!rec?.editable&&!locked(day)&&!p&&navigator.onLine};
         line[sh]=item;
       }rows.push(line);}
   }
   const recentCandidates=base.map(r=>({day:r.collection_date,shift:r.shift,id:r.id,version:r.version,editable:r.editable&&!locked(r.collection_date),litres:r.litres,fat:r.fat,snf:r.snf,rate:r.rate,amount:r.amount,created_at:r.created_at})).filter(r=>!pending.some(p=>p.collection_date===r.day&&p.shift===r.shift&&Number(p.farmer_id)===Number(farmerId)));
   for(const r of pending.filter(p=>Number(p.farmer_id)===Number(farmerId)&&p.collection_date>=start&&p.collection_date<=end))recentCandidates.push({day:r.collection_date,shift:r.shift,pendingKey:r.key,canDelete:!r.sync_attempted&&!r.retry_count&&r.status==='QUEUED',litres:r.quantity_litres,fat:r.collector_fat,snf:r.collector_snf,created_at:r.updated_at||r.created_at});
   recentCandidates.sort((a,b)=>(Date.parse(b.created_at||'')||0)-(Date.parse(a.created_at||'')||0)||Number(b.id||0)-Number(a.id||0));
   const header=recentCandidates.length?'<details class="v502-recent"><summary>मागील नोंदी</summary><div class="v487-farmer-recent">'+recentCandidates.slice(0,3).reverse().map(e=>singleRow({id:farmerId,code:e.day.slice(8)+'/'+e.day.slice(5,7),name:e.shift==='morning'?'सकाळ':'संध्याकाळ'},e)).join('')+'</div></details>':'';
   host._v504HasDrafts=()=>rows.some(r=>r.morning?.changed||r.evening?.changed);
   DairyAIRegister486.grid(host,{rows,header,change:(item,field,v)=>{
       const values={...item.values};drafts.set(item.k,values);
       const identity=store.rowKey(scope,item.day,item.sh,farmerId);
       const operation=(writes.get(item.k)||Promise.resolve()).catch(()=>{}).then(()=>store.put('drafts',{key:identity,scope,farmer_id:farmerId,code:f.code,name:f.name,collection_date:item.day,shift:item.sh,milk_type:item.type,quantity_litres:values.litres,collector_fat:values.fat,collector_snf:values.snf,collection_id:item.rec?.id||null,expected_version:item.rec?.version||null,updated_at:new Date().toISOString(),status:'DRAFT'}));
       writes.set(item.k,operation);operation.catch(e=>notification(e.message,true));
     },warning:(item,v,field)=>field==='litres'&&Number(v)>0&&(Number(v)>200||item.baseline!=null&&Math.abs(Number(v)-item.baseline)>=10),localQuote:item=>collectorLocalQuote({farmer_id:farmerId,collection_date:item.day,milk_type:item.type,...item.values}),quote:item=>api('/api/v3/register/collector-preview','POST',{farmer_id:farmerId,collection_date:item.day,milk_type:item.type,quantity:item.values.litres,fat:item.values.fat,snf:item.values.snf}),notify:notification,
     remove:async item=>{await Promise.allSettled([...writes.values()]);drafts.delete(item.k);await store.remove('drafts',store.rowKey(scope,item.day,item.sh,farmerId));await v486RemoteDelete(item.rec.id,item.rec.version,farmerId,item.day,item.sh,()=>farmerHistory(farmerId));},
     save:async()=>{
       if(!state.cacheAvailable)throw Error('फोन स्टोरेज उपलब्ध नाही.');
       await Promise.all([...writes.values()]);
       const changed=rows.flatMap(r=>[r.morning,r.evening]).filter(i=>i.changed);
       for(const item of changed){if(!item.editable||!(Number(item.values.litres)>0&&Number.isFinite(Number(item.values.litres))))throw Error('लिटर तपासा');readQuality(item.values.fat,'FAT',15);readQuality(item.values.snf,'SNF',20);}
       const saved=await store.withSyncLock(scope,async()=>{
         for(const item of changed){if(scope!==state.scope)throw Error('Account changed');
           const q=await store.pending(scope),identity=store.rowKey(scope,item.day,item.sh,farmerId);
           if(q.some(p=>p.key===identity))throw Error('नोंद आधीच जतन होत आहे');
           collectorQualityGuard({collection_date:item.day,milk_type:item.type,fat:item.values.fat,snf:item.values.snf});const rec=item.rec,r={quality_policy:515,key:identity,scope,farmer_id:farmerId,code:f.code,name:f.name,collection_date:item.day,shift:item.sh,milk_type:item.type,quantity_litres:Number(item.values.litres).toFixed(3),collector_fat:readQuality(item.values.fat,'FAT',15),collector_snf:readQuality(item.values.snf,'SNF',20),operation:rec?'CORRECT':'CREATE',collection_id:rec?.id||null,expected_version:rec?.version||null,client_request_id:uuid(),sync_attempted:false,sync_protocol:429,payload_schema_version:1,created_at:new Date().toISOString(),updated_at:new Date().toISOString(),retry_count:0,status:'QUEUED',last_error:''};
           await store.enqueue(r);drafts.delete(item.k);
         }return true;
       });
       if(!saved)throw Error('नोंदी पाठवल्या जात आहेत. पुन्हा प्रयत्न करा.');
       state.queueItems=await store.pending(scope);scheduleMilkSync(0);notification('नोंदी फोनवर जतन झाल्या');await farmerHistory(farmerId);$('#collectorHistoryRoll')?.focus();$('#collectorHistoryRoll')?.select();void refreshToday(true);
     }});
   $('#collectorFarmerHistoryPager').innerHTML='';
   const progressHost=$('#v486FarmerProgress');progressHost._v486seq=(progressHost._v486seq||0)+1;progressHost.classList.remove('v486-progress');progressHost.innerHTML='<button type="button" class="outline v504-progress-toggle">बाकी नोंदी</button>';
   progressHost.querySelector('button').onclick=()=>DairyAIRegister486.progress(progressHost,{api,params:{start,end,farmer_id:farmerId},notify:notification,refresh:()=>farmerHistory(farmerId),jump:r=>{host.querySelectorAll('[data-cell486]').forEach(b=>{const line=rows[Number(b.dataset.cell486.split(':')[0])];if(line?.[r.shift]?.day===r.date&&Number(b.dataset.cell486.split(':')[1])===(r.shift==='morning'?0:3)&&!b.disabled)b.click();});}});
 }
 function v486BindCollectorSales(){
   const form=$('#collectorSaleForm');if(!form)return;
   let seq=0,timer;const input=()=>{const id=++seq;clearTimeout(timer);const body=csBody(),host=$('#v486SalePrice');host.textContent='';if(demo||!body.buyer||![body.litres,body.fat,body.snf].every(v=>Number(v)>0))return;const local=collectorLocalQuote({...body,purpose:'SALE'},collectorSale.edit?{chart_id:collectorSale.edit.rate_chart_id??collectorSale.edit.chart_id}:undefined);if(local){host.textContent='दर ₹'+local.rate_per_litre+'/लि. · ₹'+local.amount;return;}if(!navigator.onLine){host.textContent='दर पडताळणी बाकी';return;}timer=setTimeout(async()=>{try{const p=await api(salePath+'/preview'+(collectorSale.edit?'?sale_id='+collectorSale.edit.id:''),'POST',body);if(id===seq&&host.isConnected)host.textContent='दर ₹'+p.rate_per_litre+'/लि. · ₹'+p.amount;}catch(e){if(id===seq&&host.isConnected)host.textContent=e.message;}},220);};
   form.addEventListener('input',input);form.addEventListener('change',input);form.addEventListener('input',paintCollectorSaleQuality);form.addEventListener('change',paintCollectorSaleQuality);for(const id of ['csDay','csShift'])$('#'+id).addEventListener('change',()=>form.dispatchEvent(new Event('change')));DairyAIRegister486.advise($('#csLitres'),()=>({kind:'sale',day:$('#csDay').value,buyer:$('#csBuyer').value,milk_type:$('#csType').value,quantity:$('#csLitres').value}),api);
 }
 async function v486CollectorCount(selector,kind){const host=$(selector);if(!host||demo)return;try{const out=await api('/api/v3/register/today-counts');if(host.isConnected){host.classList.add('v513-register-count');host.innerHTML='<span>आज नोंदी <b>'+esc(out[kind]??0)+'</b></span>'+(out[kind+'_pending']!=null?'<span>बाकी <b>'+esc(out[kind+'_pending'])+'</b></span>':'');}}catch(e){if(host.isConnected)host.textContent='आजची मोजणी उपलब्ध नाही';}}
 async function v486CollectorBatch(kind){
   if(kind==='sale')return; // Milk sale uses the single-entry register.
   const host=kind==='sale'?$('#v486SaleBatch'):$('#v486FeedBatch');if(!host||host._v486batch||demo)return;
   const scope=state.scope,milk=kind==='sale',guard=()=>{if(scope!==state.scope)throw Error('Account changed');};
   let products=[];if(!milk){try{const res=await api('/api/v3/collector/feed-products');products=res.products||[];}catch(e){const cache=await store.get('meta','feed-products:'+scope).catch(()=>null);products=cache?.products||[];}if(!products.length){host.textContent='पशुखाद्य यादीसाठी इंटरनेट जोडा';return;}}
   if(!host.isConnected||scope!==state.scope)return;
   const people=state.directory,body=r=>({dispatch_date:r.day,shift:r.shift,milk_type:r.type,buyer:r.person,litres:r.quantity,fat:r.fat,snf:r.snf});
   DairyAIRegister486.batch(host,{scope,kind,day:milk?$('#csDay').value:state.date,today:now(),people,products,notify:notification,
     quote:async r=>{guard();let p=null;if(milk&&Number(r.fat)>0&&Number(r.snf)>0)p=await api(salePath+'/preview','POST',body(r));const w=await api('/api/v3/register/quantity-warning?'+DairyAIRegister486.qs({kind,day:r.day,quantity:r.quantity,buyer:milk?r.person:null,farmer_id:milk?null:r.person,product_id:milk?null:r.product,milk_type:milk?r.type:null}));return {warning:w.warning,price:p?'₹'+p.rate_per_litre+'/लि. · ₹'+p.amount:null};},
     save:async r=>{guard();if(milk){const b=body(r),p=await api(salePath+'/preview','POST',b);await api(salePath,'POST',{...b,expected_chart_id:p.chart_id,request_id:r.id});}
       else{if(!state.cacheAvailable)throw Error('फोन स्टोरेज उपलब्ध नाही');const f=people.find(x=>Number(x.id)===Number(r.person)),p=products.find(x=>Number(x.id)===Number(r.product));if(!f||!p)throw Error('शेतकरी व पशुखाद्य तपासा');if(Number(p.price)<=0)throw Error('मालकाकडून विक्री दर नोंदवा.');if(Number(r.quantity)>Number(p.available))throw Error('पुरेसा साठा नाही');await store.enqueueFeed({key:r.id,scope,payload:{customer_id:f.id,sale_date:r.day,idempotency_key:r.id,items:[{product_id:p.id,quantity:r.quantity,expected_selling_price:String(p.price)}]},payload_schema_version:1,status:'QUEUED',created_at:new Date().toISOString(),farmer_name:f.name,farmer_code:f.code,product_name:p.name,quantity:r.quantity,unit:p.unit,estimated_amount:Number(DairyAIRegister486.lineTotal(r.quantity,p.price))});if(duplicate)throw Error('खाद्य आधीच नोंदले आहे');}},
     refresh:async()=>{if(milk)await loadCollectorSales();else{state.feedQueue=await store.feedPending(scope);paintFeedSyncStatus();scheduleFeedSync(0);}}});
 }
 // v487: daily and historical feed share the same compact entry controls.
 document.addEventListener('keydown',e=>{
   const card=e.target.closest?.('.v527-task-grid .v527-task');if(!card||!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown'].includes(e.key))return;
   const grid=card.closest('.v527-task-grid'),cards=[...grid.querySelectorAll('.v527-task:not([hidden])')],i=cards.indexOf(card),cols=Math.max(1,getComputedStyle(grid).gridTemplateColumns.split(' ').length),delta={ArrowLeft:-1,ArrowRight:1,ArrowUp:-cols,ArrowDown:cols}[e.key];
   if(cards[i+delta]){e.preventDefault();cards[i+delta].focus({preventScroll:true});}
 },true);
 function v528CollectorClearWarning(){state.message='';state.error='';const box=$('#flash');if(box){box.hidden=true;box.textContent='';}}
 document.addEventListener('keydown',e=>{
   if(e.key.toLowerCase()!=='d'||e.repeat||e.ctrlKey||e.altKey||e.metaKey||e.isComposing||state.view!=='feed'||v487Feed.tab!=='quick'||!v487Feed.registerOpen||!$('#dialog')?.hidden||document.querySelector('.v487-feed-editor [data-save]:disabled'))return;
   const el=e.target;if(el?.isContentEditable||el?.matches('textarea,[type=search],input:not([data-field=roll]):not([data-field=quantity]),select'))return;
   const row=[...document.querySelectorAll('#v487CollectorFeedRecent .v513-feed-row')].at(-1),b=row?.querySelector('button.v486-delete:not(:disabled)');if(b){e.preventDefault();b.click();}
 },true);
 const v487FeedToday=()=>{const p=Object.fromEntries(new Intl.DateTimeFormat('en-GB',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date()).map(x=>[x.type,x.value]));return p.year+'-'+p.month+'-'+p.day;};
 const v487Feed={scope:null,tab:'quick',mode:'date',day:'',start:'',end:'',farmer:'',products:[],seq:0,openSeq:0,next:null,rows:[]};
 function v525CollectorDiscard(){const host=$('#v487CollectorFeedQuickForm'),qty=host?.querySelector('[data-field=quantity]');if(!v487Feed.registerOpen)return true;if(qty?.value&&!confirm('अपूर्ण नोंद सोडायची?'))return false;return host?._v525Discard?.()!==false;}
 function v525RegisterIcon(){return '<svg class="v524-filter-icon" viewBox="0 0 24 24" aria-hidden="true"><use href="/icons/ui.svg#register-pen"/></svg>';}
 function v525CollectorOpenRegister(){
   const c={parent:v487Feed.tab,mode:v487Feed.mode,day:v487Feed.day,detail:v487Feed.detail,farmer:v487Feed.tab==='history'&&v487Feed.mode==='farmer'?Number(v487Feed.farmer):null};
   if(c.parent==='history'&&c.mode==='term'){const range=csTerm(v487Feed.termDay||v487FeedToday());c.start=range.start;c.end=range.end<v487FeedToday()?range.end:v487FeedToday();}
   v487Feed.day=c.end||(c.farmer?v487FeedToday():c.day);v487Feed.context=c;v487Feed.registerOpen=true;v487Feed.tab='quick';void v487OpenCollectorFeed();
 }
 function v487FeedRange(){
   if(v487Feed.tab==='quick')return {start:v487Feed.day,end:v487Feed.day};
   if(v487Feed.mode==='farmer')return {start:v487FeedToday(),end:v487FeedToday(),farmer_id:Number(v487Feed.farmer)||null,all_history:true};
   const range=csTerm(v487Feed.termDay||v487FeedToday());return {start:range.start,end:range.end<v487FeedToday()?range.end:v487FeedToday()};
 }
 async function v487OpenCollectorFeed(){
   const direction=arguments[0];
   const scope=state.scope,today=v487FeedToday(),gen=++v487Feed.openSeq;
   if(v487Feed.scope!==scope||!v487Feed.day){Object.assign(v487Feed,{scope,dayEntries:null,tab:'landing',mode:'term',registerOpen:false,context:null,termDay:today,day:today,start:today.slice(0,8)+(Number(today.slice(8))<=10?'01':Number(today.slice(8))<=20?'11':'21'),end:today,farmer:'',detail:false,products:[],rows:[]});}
   const quick=v487Feed.tab==='quick',landing=v487Feed.tab==='landing',stock=v487Feed.tab==='stock',history=v487Feed.tab==='history';
   $('#v509CollectorFeedHome').hidden=!landing;$('#v509CollectorFeedStock').hidden=!stock;$('#v509CollectorFeedNav').hidden=true;$('#v509CollectorModes').hidden=!history||v487Feed.mode==='farmer'&&v487Feed.detail;
   $('#collectorTitle').textContent=landing?'पशुखाद्य':stock?'पशुखाद्य साठा':history?'विक्री इतिहास':'पशुखाद्य विक्री';
   const back=$('#v509CollectorFeedNav button:first-child'),openHistory=$('#v509CollectorFeedNav button:last-child');back.dataset.v487FeedTab=history?'quick':'landing';back.textContent=history?'‹ नोंदवही':'‹ पशुखाद्य';back.hidden=true;openHistory.hidden=!quick;openHistory.textContent='आजच्या नोंदी';
   $('#v487FeedQuick').hidden=!quick;$('#v487FeedHistory').hidden=!history;
   if(typeof v521CollectorMotion==='function')v521CollectorMotion(direction);
   if(landing)return;
   const nav=$('#v487CollectorFeedDay'),ctx=v487Feed.context,min=ctx?.start||'',max=ctx?.end||today;
   nav.innerHTML='<div class="v500-date-nav"><button type="button" data-feed-day="-1" aria-label="मागील दिवस" '+(min&&v487Feed.day<=min?'disabled':'')+'>‹</button><strong>'+esc(v487Feed.day.split('-').reverse().join('/'))+'</strong><button type="button" data-feed-day="1" aria-label="पुढील दिवस" '+(v487Feed.day>=max?'disabled':'')+'>›</button></div>';
   const summary=nav.closest('.v518-summary');summary.querySelector('#v525CollectorOpen')?.remove();if(quick&&!v487Feed.registerOpen){summary.insertAdjacentHTML('beforeend','<button type="button" id="v525CollectorOpen" class="outline v525-register-button">'+v525RegisterIcon()+' नोंदवही</button>');$('#v525CollectorOpen').onclick=v525CollectorOpenRegister;}
   nav.onclick=e=>{const b=e.target.closest('[data-feed-day]');if(!b||b.disabled||document.querySelector('.v487-feed-editor [data-save]:disabled')||!v525CollectorDiscard())return;const day=v500CollectorShift(v487Feed.day,Number(b.dataset.feedDay));if(day>max||min&&day<min)return;v487Feed.day=day;void v487OpenCollectorFeed();};
   document.querySelectorAll('[data-v487-feed-tab]').forEach(b=>{const active=b.dataset.v487FeedTab===v487Feed.tab;b.classList.toggle('active',active);b.setAttribute('aria-selected',String(active));});
   document.querySelectorAll('[data-v487-feed-mode]').forEach(b=>{const active=b.dataset.v487FeedMode===v487Feed.mode;b.classList.toggle('active',active);b.setAttribute('aria-pressed',String(active));});
   if(history){v487CollectorFeedFilters();$('#v487CollectorFeedBatch').hidden=true;}else $('#v487CollectorFeedBatch').hidden=false;$('#v487CollectorFeedQuickForm').hidden=!quick||!v487Feed.registerOpen;if(quick&&!v487Feed.registerOpen){$('#v487CollectorFeedQuickForm').innerHTML='';$('#v487CollectorFeedQuickForm')._v487key=null;}
   if(quick||history&&(v487Feed.mode==='term'||v487Feed.detail))void v487RefreshCollectorFeed();else if(history){$('#v487CollectorFeedRows').innerHTML='';$('#v487CollectorFeedMore').hidden=true;}
   let products=v487Feed.products;
   if(demo)products=[{id:1,name:'कापूस पेंड',price:'150',unit:'BAG',available:'100'}];
   else{
     try{const res=await api('/api/v3/collector/feed-products');products=res.products||[];if(state.cacheAvailable)await store.put('meta',{key:'feed-products:'+scope,products,updated_at:new Date().toISOString()});}
     catch(e){if(state.cacheAvailable&&e.status!==401&&e.status!==403){const cache=await store.get('meta','feed-products:'+scope).catch(()=>null);products=cache?.products||products;}else if(e.status===401||e.status===403)products=[];}
   }
   if(scope!==state.scope||gen!==v487Feed.openSeq||state.view!=='feed')return;
   const changed=JSON.stringify(v487Feed.products)!==JSON.stringify(products);v487Feed.products=products;if(changed){const editor=$(quick?'#v487CollectorFeedQuickForm':'#v487CollectorFeedBatch');if(editor&&!editor.querySelector('[data-save]:disabled'))editor._v487key=null;}
   if(stock){const host=$('#v509CollectorFeedStock');host.innerHTML='<div class="v509-recent-table"><table><thead><tr><th>पशुखाद्य</th><th>उपलब्ध साठा</th><th>विक्री दर ₹</th></tr></thead><tbody>'+products.map(p=>'<tr><td>'+esc(p.name)+'</td><td class="'+(p.low_stock||Number(p.available)<=0?'v509-low-stock':'')+'">'+esc(qualityFmt(p.available))+' '+esc(p.unit)+'</td><td>₹'+esc(Number(Number(p.price).toFixed(1)).toLocaleString('en-IN',{maximumFractionDigits:1}))+'</td></tr>').join('')+'</tbody></table></div>';if(!products.length)host.textContent='साठा उपलब्ध नाही';return;}
   if(quick&&v487Feed.registerOpen){v487CollectorFeedEditor();if(v487Feed.context?.farmer)$('#v487CollectorFeedQuickForm [data-field=product]')?._v513Focus?.();}
 }
 function v500CollectorShift(day,delta){const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10);}
 function v487CollectorFeedFilters(){
   const host=$('#v487CollectorFeedFilters'),today=v487FeedToday(),farmer=v487Feed.mode==='farmer';
   if(!host)return;host.onclick=null;host.onchange=null;
   if(farmer&&!v487Feed.detail){
     host.innerHTML='<input id="v500FeedRoll" type="search" placeholder="रोल / नाव शोधा"><div id="v500FeedLand" class="v525-farmer-directory"></div>';
     const field=$('#v500FeedRoll'),list=$('#v500FeedLand');
     const open=id=>{v487Feed.farmer=String(id);v487Feed.detail=true;void v487OpenCollectorFeed();};
     const paint=()=>{const q=field.value.trim().toLowerCase();list.innerHTML=state.directory.filter(f=>!q||String(f.code)===q||String(f.name).toLowerCase().includes(q)).map(f=>'<button type="button" class="v500-history-row" data-feed-farmer="'+Number(f.id)+'"><b>'+esc(f.code+' · '+f.name)+'</b>›</button>').join('');};
     field.oninput=paint;field.onkeydown=e=>{if(e.key==='Enter'){e.preventDefault();const buttons=list.querySelectorAll('button');if(buttons.length===1)open(buttons[0].dataset.feedFarmer);else buttons[0]?.focus();}};list.onclick=e=>{const b=e.target.closest('[data-feed-farmer]');if(b)open(b.dataset.feedFarmer);};list.onkeydown=e=>{if(['ArrowDown','ArrowUp'].includes(e.key)&&e.target.matches('button')){e.preventDefault();(e.key==='ArrowDown'?e.target.nextElementSibling:e.target.previousElementSibling)?.focus();}};paint();return;
   }
   const range=csTerm(v487Feed.termDay||today),f=state.directory.find(x=>Number(x.id)===Number(v487Feed.farmer));
   host.innerHTML=(farmer?'<div class="v525-selected-farmer"><b>'+esc((f?.code||'')+' · '+(f?.name||''))+'</b></div>':'<div class="v500-date-nav"><button type="button" data-v525-term="-1" aria-label="मागील टर्म">‹</button><strong>'+esc(range.start.slice(8)+'–'+range.end.slice(8)+'/'+range.end.slice(5,7)+'/'+range.end.slice(0,4))+'</strong><button type="button" data-v525-term="1" aria-label="पुढील टर्म" '+(range.end>=today?'disabled':'')+'>›</button></div>')+'<div class="v518-summary v525-feed-summary"><span id="v525CollectorHistoryCount"></span><b id="v525CollectorHistoryTotal">—</b><button type="button" id="v525CollectorHistoryRegister" class="outline v525-register-button">'+v525RegisterIcon()+' नोंदवही</button></div>';
   $('#v525CollectorHistoryRegister')?.remove();host.onclick=e=>{const b=e.target.closest('[data-v525-term]');if(!b||b.disabled)return;v487Feed.termDay=v500CollectorShift(Number(b.dataset.v525Term)<0?range.start:range.end,Number(b.dataset.v525Term));void v487OpenCollectorFeed();};
 }
 async function v518RefreshCollectorProducts(scope){
   try{const res=await api('/api/v3/collector/feed-products');if(scope!==state.scope||!Array.isArray(res.products))return;
   for(const p of v487Feed.products){const next=res.products.find(x=>Number(x.id)===Number(p.id));if(next)Object.assign(p,next);}
   if(state.cacheAvailable)await store.put('meta',{key:'feed-products:'+scope,products:res.products,updated_at:new Date().toISOString()});
   if(scope===state.scope&&state.view==='feed')document.querySelectorAll('#v487CollectorFeedQuickForm [data-field=product]').forEach(el=>el._v518UpdateProducts?.(res.products));
   }catch{/* retain scoped cached inventory if the network is unavailable */}
 }
 function v519CollectorDuplicate(r){
   const day=v487Feed.dayEntries?.day===r.day?v487Feed.dayEntries.rows:[];
   const found=day.find(x=>Number(x.farmer_id)===Number(r.person)&&Number(x.product_id)===Number(r.product)&&x.request_id!==r.id);
   if(found)return found;
   const local=(state.feedQueue||[]).find(x=>x.key!==r.id&&x.payload.sale_date===r.day&&Number(x.payload.customer_id)===Number(r.person)&&x.payload.items.some(i=>Number(i.product_id)===Number(r.product)));
   return local?{quantity:local.quantity,amount:local.estimated_amount}:null;
 }
 async function v519CollectorDayEntries(day,scope){
   const key='v519-feed-day:'+scope+':'+day,seq=(v487Feed.dayKeySeq||0)+1;v487Feed.dayKeySeq=seq;
   let d=null;try{if(!demo)d=await api('/api/v3/register/feed/day-entries?'+DairyAIRegister486.qs({day}));if(d&&state.cacheAvailable)await store.put('meta',{key,rows:d.rows});}catch(e){if(state.cacheAvailable&&e.status!==401&&e.status!==403)d=await store.get('meta',key).catch(()=>null);}
   if(scope===state.scope&&day===v487Feed.day&&seq===v487Feed.dayKeySeq&&d){v487Feed.dayEntries={day,rows:d.rows||[]};$('#v487CollectorFeedQuickForm')?._v519Check?.();}
 }
 function v487CollectorFeedEditor(){
   const quick=v487Feed.tab==='quick',host=$(quick?'#v487CollectorFeedQuickForm':'#v487CollectorFeedBatch'),range=v487FeedRange(),scope=state.scope;
   if(!host)return;
   if(!quick||!v487Feed.registerOpen){host.innerHTML='';host._v487key=null;return;}
   if(!v487Feed.products.length){host.innerHTML='<p class="feedNetworkTip">पशुखाद्य यादी उपलब्ध नाही. इंटरनेट जोडून पुन्हा उघडा किंवा मालकाकडून साठा नोंदवा.</p>';host._v487key=null;return;}
   const products=v487Feed.products.filter(p=>Number(p.price)>0),people=state.directory;
   DairyAIRegister486.feedRegister(host,{scope,mode:quick?'date':v487Feed.mode,start:range.start,end:range.end,farmer:range.farmer_id,fixedFarmer:v487Feed.context?.farmer,single:quick,dateRows:!quick&&v487Feed.mode==='farmer',people,products,notify:(m,err)=>err?notification(m,true):v528CollectorClearWarning(),duplicate:v519CollectorDuplicate,
    quote:r=>api('/api/v3/register/quantity-warning?'+DairyAIRegister486.qs({kind:'feed',day:r.day,farmer_id:r.person,product_id:r.product,quantity:r.quantity})),
    save:async r=>{
     if(demo)throw Error('हा नमुना आहे. नोंद जतन झालेली नाही.');
     if(scope!==state.scope)throw Error('Account changed');
     const f=people.find(x=>Number(x.id)===Number(r.person)),p=products.find(x=>Number(x.id)===Number(r.product));
     if(!f||!p)throw Error('शेतकरी व पशुखाद्य तपासा');if(Number(p.price)<=0)throw Error('मालकाकडून विक्री दर नोंदवा.');
     const payment_mode=r.payment_mode||'BILL',body={customer_id:Number(f.id),sale_date:r.day,idempotency_key:r.id,items:[{product_id:Number(p.id),quantity:r.quantity,expected_selling_price:String(p.price)}],payment_mode,payment_amount:DairyAIRegister486.paymentAllocation(DairyAIRegister486.lineTotal(r.quantity,p.price),payment_mode,r.payment_amount).selected,auto_notify:false};
     if(v519CollectorDuplicate(r))throw Error('खाद्य आधीच नोंदले आहे');
     if(state.cacheAvailable){const duplicate=await (store.enqueueNewFeed||store.enqueueFeed)({key:r.id,scope,payload:body,payload_schema_version:1,status:'QUEUED',created_at:new Date().toISOString(),farmer_name:f.name,farmer_code:f.code,product_name:p.name,quantity:r.quantity,unit:p.unit,estimated_amount:Number(DairyAIRegister486.lineTotal(r.quantity,p.price))});if(duplicate)throw Error('खाद्य आधीच नोंदले आहे');}
     else{const result=await api('/api/v3/collector/feed-sales','POST',body);if(!result.sale_id)throw Error('जतनाची पुष्टी मिळाली नाही');}
    },
    refresh:async()=>{if(scope!==state.scope)return;if(state.cacheAvailable){state.feedQueue=await store.feedPending(scope);paintFeedSyncStatus();scheduleFeedSync(0);}await v487RefreshCollectorFeed().catch(()=>{});if(!quick&&v487Feed.mode==='farmer'){$('#v487FeedFarmerRoll')?.focus();$('#v487FeedFarmerRoll')?.select();}}});
 }
 function v487FeedAction(r){
   if(state.view!=='feed'||v487Feed.tab!=='quick'||!v487Feed.registerOpen)return '';
   if(r.local)return r.canDelete?'<button class="v486-delete" type="button" data-v486-feed-local="'+esc(r.request_id)+'" aria-label="नोंद हटवा">'+DairyAIRegister486.icon('trash')+'</button>':'';
   if(r.can_delete&&navigator.onLine)return '<button class="v486-delete" type="button" data-v487-feed-delete="'+Number(r.id)+'" data-farmer="'+Number(r.farmer_id)+'" data-total="'+esc(r.total_amount)+'" aria-label="नोंद हटवा">'+DairyAIRegister486.icon('trash')+'</button>';
   if(r.can_request_cancel&&navigator.onLine)return '<button class="v487-icon" type="button" data-v486-feed-request="'+Number(r.id)+'" aria-label="रद्द करण्याची विनंती">'+DairyAIRegister486.icon('trash')+'</button>';
   return '';
 }
 function v533CollectorPayLabel(r){const p=DairyAIRegister486.receiptPayment(r),f=n=>Number(n).toLocaleString('en-IN',{maximumFractionDigits:1});return p.received_amount>0&&p.bill_amount>0?(r.payment_mode==='UPI'?'UPI':'रोख')+' '+f(p.received_amount)+' · बिल '+f(p.bill_amount):p.received_amount>0?(r.payment_mode==='UPI'?'UPI':'रोख'):'बिल';}
 function v509CollectorRecent(r,latest,age=0){
   const key=r.local?'local:'+r.request_id:'remote:'+r.id;
   const names=r.items.map(i=>i.product_name).join(', '),qty=r.items.length===1?qualityFmt(r.items[0].quantity):r.items.length+' प्रकार';
   const pay=v533CollectorPayLabel(r);
   return '<div class="v513-feed-row v512-age-'+age+'"><span>'+v487FeedAction(r)+'</span><button type="button" class="v513-person" data-v509-recent-feed="'+esc(key)+'" title="'+esc(r.name)+'">'+esc(r.code+' · '+v510CollectorShort(r.name))+'</button><span>'+esc(names)+'</span><span>'+esc(qty)+'</span>'+v519CollectorFeedMoney(r.items.length===1?r.items[0].price:null,r.total_amount)+'<small>'+pay+(r.local?' ◷':r.notice_state==='SENT'?' ✓✓':' ◷')+'</small></div>';
 }
 function v509CollectorFeedDetails(r){
   const action=v487FeedAction(r);overlay('<header><strong>'+esc(r.code+' · '+r.name)+'</strong><button type="button" data-close>×</button></header><p>'+esc(r.date)+'</p>'+r.items.map(i=>'<div class="v509-term-total">'+esc(i.product_name+' · '+qualityFmt(i.quantity)+' '+i.unit)+'<b>'+esc(i.price?'₹'+fmt(i.price,2):'')+'</b></div>').join('')+'<p>₹'+esc(fmt(r.total_amount,2))+'</p>'+(action?'<div class="v509-receipt-action">'+action+'<span>'+ (r.can_request_cancel?'रद्द करण्याची विनंती':'नोंद रद्द करा')+'</span></div>':'<small>नोंदीचा तपशील</small>'));
 }
 function v487FeedRow(r,quick){
   const warning=r.items?.some(i=>DairyAIRegister486.warning('feed',i.quantity,i.unit));
   return '<div class="v487-feed-record v525-feed-record '+(warning?'v486-amber':'')+'"><span>'+v487FeedAction(r)+'</span><strong>'+esc(r.code+' · '+r.name)+(quick?'':'<small>'+esc(r.date.split('-').reverse().join('/'))+'</small>')+'</strong><span>'+r.items.map(i=>esc(i.product_name)+'<small>'+esc(qualityFmt(i.quantity))+' '+esc(i.unit)+(i.price?' · ₹'+esc(fmt(i.price,2)):'')+'</small>').join('')+'</span><b>₹'+esc(fmt(r.total_amount,2))+'<small>'+esc(v533CollectorPayLabel(r))+'</small>'+(r.local?'<small>'+(r.review?'तपासा':'फोनवर जतन')+'</small>':r.voided?'<small>रद्द</small>':r.notice_state==='SENT'?'<small>संदेश नोंदला</small>':'')+'</b></div>';
 }
 async function v487RefreshCollectorFeed(more=false){
   if(state.view!=='feed'||!['quick','history'].includes(v487Feed.tab)||v487Feed.tab==='history'&&v487Feed.mode==='farmer'&&!v487Feed.detail)return;
   const scope=state.scope,quick=v487Feed.tab==='quick',host=$(quick?'#v487CollectorFeedRecent':'#v487CollectorFeedRows'),range=v487FeedRange(),seq=++v487Feed.seq;
   if(!host)return;const current=()=>seq===v487Feed.seq&&scope===state.scope&&state.view==='feed'&&host.isConnected&&v487Feed.tab===(quick?'quick':'history')&&JSON.stringify(range)===JSON.stringify(v487FeedRange());
   const register=quick&&v487Feed.registerOpen,fixed=register&&v487Feed.context?.farmer;const moreButton=$(quick?'#v525CollectorDayMore':'#v487CollectorFeedMore');moreButton.hidden=true;
   if(!quick&&v487Feed.mode==='farmer'&&(!v487Feed.detail||!range.farmer_id)){host.innerHTML='';return;}
   if(!more){v487Feed.rows=[];v487Feed.next=null;}
   if(quick)void v519CollectorDayEntries(v487Feed.day,scope);
   const context=v487Feed.context,historyRange=fixed?{start:range.start,end:range.end,farmer_id:fixed,all_history:true}:register&&context?.start?{start:context.start,end:range.end}:range;const path='/api/v3/register/feed/collector-history?'+DairyAIRegister486.qs({...historyRange,limit:register?4:80,offset:more?v487Feed.next||0:0});
   let data={rows:[],next_offset:null},unavailable=false;
   if(!demo){try{data=await api(path);}catch(e){unavailable=true;}}
   if(!current())return;
   if(more)v487Feed.rows.push(...data.rows);else v487Feed.rows=data.rows;
   v487Feed.next=data.next_offset;
   const existing=new Set(v487Feed.rows.map(r=>r.request_id));
   const local=(state.feedQueue||[]).filter(x=>!existing.has(x.key)&&(historyRange.all_history||x.payload.sale_date>=historyRange.start)&&x.payload.sale_date<=historyRange.end&&(!historyRange.farmer_id||Number(x.payload.customer_id)===historyRange.farmer_id)).map(x=>({local:true,review:x.status==='REVIEW',canDelete:x.status==='QUEUED'&&!x.retry_count&&!x.last_attempt_at,request_id:x.key,code:x.farmer_code,name:x.farmer_name,date:x.payload.sale_date,created_at:x.created_at,total_amount:x.estimated_amount,payment_mode:x.payload.payment_mode||'BILL',...(x.payload.payment_amount!=null?DairyAIRegister486.paymentAllocation(x.estimated_amount,x.payload.payment_mode||'BILL',x.payload.payment_amount):{}),items:[{product_name:x.product_name,quantity:x.quantity,unit:x.unit,price:x.estimated_amount/Number(x.quantity)}]}));
   const rows=[...local,...v487Feed.rows].sort((a,b)=>String(b.date).localeCompare(String(a.date))||String(b.created_at||'').localeCompare(String(a.created_at||''))||Number(b.id||0)-Number(a.id||0));
   v487Feed.displayRows=rows;host.classList.toggle('v518-recent',register);host.innerHTML=(rows.length?(register?rows.slice(0,2).reverse().map((r,i,a)=>v509CollectorRecent(r,i===a.length-1,a.length-1-i)):rows.map(r=>v487FeedRow(r,false))).join(''):'<small class="v487-empty-recent">'+(unavailable?'सर्व्हरवरील नोंदी उपलब्ध नाहीत':'नोंदी नाहीत')+'</small>');
   host.onclick=null;
   if(unavailable&&rows.length)host.insertAdjacentHTML('beforeend','<small class="v487-empty-recent">सर्व्हरवरील नोंदी उपलब्ध नाहीत</small>');
   if(!register)moreButton.hidden=data.next_offset==null;
   if(!quick){const count=$('#v525CollectorHistoryCount'),total=$('#v525CollectorHistoryTotal');if(count)count.textContent='नोंदी '+(data.count??rows.length);if(total)total.textContent=unavailable?'—':'₹'+fmt(data.total??rows.reduce((n,r)=>n+Number(r.total_amount||0),0),2);}
   if(quick){const count=$('#v486CollectorFeedCount'),total=$('#v518CollectorFeedTotal');const pending=local.length;
     const paintSummary=(n,amount)=>{if(!current())return;if(count)count.textContent='नोंदी '+n+(pending?' · ◷ '+pending:'');if(total)total.textContent=amount==null?'—':'₹'+fmt(amount,2);};
     paintSummary(data.count??rows.length,unavailable?null:data.total??rows.reduce((a,r)=>a+Number(r.total_amount||0),0));

   }
 }
 start().catch(e=>login('खाते उघडता आले नाही. इंटरनेट तपासून पुन्हा प्रयत्न करा.'));
})();
