/* V3.12 Marathi collector: offline drafts and queued collections use IndexedDB.
   Server confirmation, never an optimistic checkmark, is authoritative. */
(()=>{'use strict';
 const $=q=>document.querySelector(q), root=$('#app');
 const demo=new URLSearchParams(location.search).get('demo')==='1';
 const esc=x=>String(x??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const now=()=>{const d=new Date();return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`};
 const uuid=()=>{if(globalThis.crypto&&typeof crypto.randomUUID==='function')return crypto.randomUUID();
    const bytes=new Uint8Array(16);if(globalThis.crypto&&typeof crypto.getRandomValues==='function')crypto.getRandomValues(bytes);else for(let i=0;i<bytes.length;i++)bytes[i]=Math.floor(Math.random()*256);
    const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');return `${hex.slice(0,8)}-${hex.slice(8,12)}-${hex.slice(12,16)}-${hex.slice(16,20)}-${hex.slice(20)}`;};
 const state={token:sessionStorage.getItem('dairyai-v3-token'),center:null,shift:localStorage.getItem('dairyai-collector-shift')||((new Date()).getHours()<14?'morning':'evening'),date:now(),rows:[],cursor:null,offlineOffset:0,term:'',active:-1,col:1,loading:false,busy:new Set(),lastLatency:null,error:'',message:'',requestKeys:new Map(),searchAbort:null,requestSeq:0,voice:null,
   scope:null,device:null,directory:[],cacheAvailable:false,storageError:'',queueItems:[],queueMap:new Map(),draftMap:new Map(),writes:new Map(),syncing:false,server:'unknown',authRequired:false,reconnectWired:false,view:'milk',lastBatchReceipt:null};
 const sample=[{id:11,code:'101',name:'गणेश पाटील',milk_category:'COW1',litres:'8.500',collection_id:11,version:1,status:'RECEIVED'},{id:12,code:'102',name:'सुनिता शिंदे',milk_category:'COW2',litres:'7.000',collection_id:12,version:1,status:'RECEIVED'},{id:13,code:'103',name:'विठ्ठल जाधव',milk_category:'BUFFALO',litres:null,collection_id:null,version:null,status:'EMPTY'},{id:14,code:'104',name:'मंगला कदम',milk_category:'COW1',litres:'6.500',collection_id:14,version:1,status:'RECEIVED'},{id:15,code:'105',name:'राहुल मोरे',milk_category:'COW2',litres:null,collection_id:null,version:null,status:'EMPTY'}];
 async function api(path,method='GET',body,signal){
   const ctrl=new AbortController(), timeout=setTimeout(()=>ctrl.abort(),12000);
   const external=()=>ctrl.abort();if(signal)signal.addEventListener('abort',external,{once:true});
   const ts=performance.now();
   try{
     const r=await fetch(path,{method,headers:{Authorization:'Bearer '+state.token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined,signal:ctrl.signal});
     let data;try{data=await r.json()}catch{data={detail:'HTTP '+r.status}}
     if(!r.ok){const err=new Error(typeof data.detail==='string'?data.detail:'HTTP '+r.status);err.status=r.status;throw err;}
     state.server='online';state.lastLatency=Math.round(performance.now()-ts);return data;
   }catch(error){if(transient(error)&&!(error.name==='AbortError'&&signal?.aborted))state.server='unreachable';throw error;
   }finally{clearTimeout(timeout);if(signal)signal.removeEventListener('abort',external);}
 }
 function notification(message,err=false){state.message=message;state.error=err?message:'';const box=$('#flash');if(box){box.textContent=message;box.className='flash '+(err?'bad':'ok');box.hidden=false;} }
  function login(){root.innerHTML=`<div class="loginShell"><h1>DairyAI <small>दूध संकलक</small></h1>
    <form id="collectorMobile"><label>मोबाईल नंबर<input name="phone" type="tel" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" required></label>
    <label>डेअरी कोड<input name="dairy_code" maxlength="40" required placeholder="उदा. MAULI01"></label>
    <button class="saveBtn">OTP पाठवा</button></form>
    <form id="collectorOtp" hidden><label>६ अंकी OTP<input name="code" type="text" inputmode="numeric" pattern="[0-9]{6}" maxlength="6" required></label>
    <button class="saveBtn">लॉगिन करा</button></form>
    <p id="authError" role="alert" aria-live="polite"></p>
    <details><summary>जुना ईमेल / पासवर्ड लॉगिन</summary><form id="login"><label>ई-मेल<input type="email" name="identifier" required></label><label>पासवर्ड<input type="password" name="password" required></label><button class="saveBtn">लॉगिन</button></form></details>
    <button type="button" id="openOffline" class="outline">फोनवर जतन नोंदवही उघडा (ऑफलाइन)</button><p class="smallWarn">फक्त स्वतःच्या लॉक असलेल्या फोनवर वापरा. Sync करण्यासाठी लॉगिन आवश्यक.</p>
    <a href="collector.html?demo=1">नमुना स्क्रीन पहा</a></div>`;
    $('#openOffline').onclick=()=>startOffline();
    let challenge=null;
    const note=msg=>{$('#authError').textContent=msg};
    $('#collectorMobile').onsubmit=async e=>{e.preventDefault();try{
      const data=Object.fromEntries(new FormData(e.target));
      const r=await fetch('/api/auth/collector-otp/start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
      const out=await r.json();if(!r.ok)throw Error(out.detail||'OTP पाठवता आला नाही');
      challenge=out.challenge_id;$('#collectorOtp').hidden=false;note(out.dev_otp?`चाचणी OTP: ${out.dev_otp}`:'OTP मोबाईलवर पाठवला आहे');
    }catch(ex){note(ex.message)}};
    $('#collectorOtp').onsubmit=async e=>{e.preventDefault();try{
      const code=new FormData(e.target).get('code');
      const r=await fetch('/api/auth/collector-otp/verify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({challenge_id:challenge,code})});
      const out=await r.json();if(!r.ok)throw Error(out.detail||'OTP चुकीचा आहे');
      state.token=out.access_token;sessionStorage.setItem('dairyai-v3-token',state.token);await start();
    }catch(ex){note(ex.message)}};
    $('#login').onsubmit=async e=>{e.preventDefault();try{const x=Object.fromEntries(new FormData(e.target));const r=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(x)});const val=await r.json();if(!r.ok)throw new Error(val.detail||'Login failed');state.token=val.access_token;sessionStorage.setItem('dairyai-v3-token',state.token);await start();}catch(ex){note(ex.message)}};
  }
 function shell(){root.innerHTML=`<div class="collectorApp"><header class="mobileHead"><div><div class="logo">◈ DairyAI <span>संकलक</span></div><div id="centerLabel" class="centerLabel">केंद्र : ${esc(state.center?.name||'—')}</div></div><span class="online">${demo?'नमुना':'● ऑनलाइन'}</span></header><main><div class="heading"><div><h1>दूध नोंदी</h1><div class="subline">शेतकरी निवडा · लिटर, FAT, SNF · फोनवर जतन, नंतर आपोआप Sync</div></div><button id="addFarmer" class="outline">＋ शेतकरी</button></div><div class="collectorTabs" role="tablist" aria-label="कामाचे विभाग"><button type="button" data-collector-view="milk" class="active" role="tab">🥛 दूध संकलन</button><button type="button" data-collector-view="feed" role="tab">▣ पशुखाद्य</button></div><div class="controls"><label>तारीख<input id="collectDate" type="date" value="${state.date}"></label><div class="segmented"><button data-shift="morning" class="${state.shift==='morning'?'active':''}">☀ सकाळ</button><button data-shift="evening" class="${state.shift==='evening'?'active':''}">☾ संध्याकाळ</button></div></div><div class="searchbar"><span>⌕</span><input id="farmerSearch" inputmode="search" placeholder="रोल नं. / शेतकऱ्याचे नाव" autocomplete="off" aria-label="रोल नंबर शोधा"><button id="clearSearch" aria-label="शोध साफ करा">✕</button></div><div class="actions"><button id="cameraHelp">▣ स्कॅन</button><button id="voiceHelp">🎙 आवाज</button><button id="machineHelp">⇣ CSV आयात</button><button id="showRecent">◷ मागील ३ दिवस</button></div><input id="photoFile" type="file" accept="image/jpeg,image/png" capture="environment" hidden><input id="csvFile" type="file" accept=".csv,.tsv,text/csv,text/tab-separated-values" hidden><div id="flash" class="flash" role="status" aria-live="polite" hidden></div><div id="syncBanner" class="syncBanner" role="status" aria-live="polite" hidden></div><div id="saveSummary" class="saveSummary" aria-live="polite"></div><div class="bulkActions"><button id="saveAll" class="bulkPrimary">✓ सर्व नोंदी जतन करा</button><button id="syncNow" class="bulkSecondary">⟳ Sync Now</button></div><div class="recoveryActions emergencyActions"><button id="backupCsv" title="आपत्कालीन बॅकअप; दैनंदिन वापरासाठी आवश्यक नाही">⬇ आपत्कालीन बॅकअप</button><button id="restoreCsv" title="केवळ जुना बॅकअप परत आणण्यासाठी">⇧ बॅकअप परत</button><button id="reviewIssues">⚠ तपासा</button><input id="restoreFile" type="file" accept=".csv,text/csv" hidden></div><div id="syncProgress" class="syncProgress" aria-live="polite"></div><button id="receiptButton" class="receiptButton" type="button">▤ सर्व नोंदींची स्थिती पाहा</button><div id="syncReceipt" class="syncReceipt" role="status" aria-live="polite"></div><section class="register"><div class="rhead"><span>शेतकरी निवडा · रोल / नाव</span><span>जतन स्थिती</span></div><div id="rows"></div></section><div class="belowGrid"><button id="more" class="outline">आणखी शेतकरी दाखवा ↓</button><span id="latency" title="शेवटच्या API प्रतिसादाचा वेळ">—</span></div><div id="recent" hidden></div><div class="footnote">प्रत्येक बदल फोनवर जतन होतो. इंटरनेट परत आल्यावर Sync आपोआप सुरू होते. फक्त ✓ सर्व्हर पुष्टी असलेली नोंद मालकाला दिसेल. फोनवरील डेटा/साइट डेटा काढू नका.</div></main><footer class="keypadArea"><div class="saveInfo"><span id="selectedLabel">रोल निवडा</span><span id="total">—</span></div><div class="keypad" id="keypad"><button data-num="1">1</button><button data-num="2">2</button><button data-num="3">3</button><button id="saveNext" class="nextKey">जतन करा<br>आणि पुढे →</button><button data-num="4">4</button><button data-num="5">5</button><button data-num="6">6</button><button data-num="7">7</button><button data-num="8">8</button><button data-num="9">9</button><button data-num=".">.</button><button data-num="0">0</button><button data-num="back">⌫</button></div></footer><div id="dialog" class="overlay" hidden><div id="dialogBody" class="sheet" role="dialog" aria-modal="true"></div></div></div>`;
 document.querySelectorAll('[data-collector-view]').forEach(b=>b.onclick=()=>setCollectorView(b.dataset.collectorView));$('#receiptButton').onclick=showReceipt;
 $('#collectDate').onchange=e=>{if(!canDiscard()){e.target.value=state.date;return}state.date=e.target.value;load()};document.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>{if(!canDiscard())return;state.shift=b.dataset.shift;localStorage.setItem('dairyai-collector-shift',state.shift);document.querySelectorAll('[data-shift]').forEach(x=>x.classList.toggle('active',x===b));load()});
 let searchTimer;$('#farmerSearch').oninput=e=>{clearTimeout(searchTimer);state.term=e.target.value.trim();searchTimer=setTimeout(()=>{if(canDiscard())load()},110)};$('#clearSearch').onclick=()=>{if(!canDiscard())return;$('#farmerSearch').value='';state.term='';load()};$('#more').onclick=()=>load(true);$('#saveNext').onclick=()=>saveActive(true);$('#saveAll').onclick=saveAll;$('#syncNow').onclick=syncQueue;$('#backupCsv').onclick=downloadBackup;$('#reviewIssues').onclick=showConflicts;$('#restoreCsv').onclick=()=>$('#restoreFile').click();$('#restoreFile').onchange=e=>{if(e.target.files[0])recoverBackup(e.target.files[0]);e.target.value=''};$('#addFarmer').onclick=registerModal;$('#showRecent').onclick=recent;
 $('#cameraHelp').onclick=()=>$('#photoFile').click();$('#photoFile').onchange=e=>{if(e.target.files[0])photoPreview(e.target.files[0]);e.target.value=''};$('#voiceHelp').onclick=voiceEntry;$('#machineHelp').onclick=()=>$('#csvFile').click();$('#csvFile').onchange=e=>{if(e.target.files[0])importCsv(e.target.files[0]);e.target.value=''};
 $('#keypad').onclick=e=>{const n=e.target.closest('[data-num]');if(n)keypad(n.dataset.num)};if(!state.reconnectWired){wireReconnect();state.reconnectWired=true;}updateOnline();
 $('#rows').addEventListener('keydown',gridKeys);$('#rows').addEventListener('focusin',e=>{const x=e.target.closest('[data-cell]');if(x)selectCell(x.dataset.index,x.dataset.col)});$('#rows').addEventListener('input',e=>{if(e.target.matches('[data-litre],[data-fat],[data-snf]')){const row=state.rows[Number(e.target.dataset.index)];if(row){if(state.syncing||row.localState==='review'){e.target.value=e.target.matches('[data-fat]')?(row.draftFat??''):e.target.matches('[data-snf]')?(row.draftSnf??''):(row.draft??'');return;}if(e.target.matches('[data-fat]'))row.draftFat=e.target.value;else if(e.target.matches('[data-snf]'))row.draftSnf=e.target.value;else row.draft=e.target.value;row.dirty=true;row.error='';const day=state.date,shift=state.shift;const previous=state.writes.get(row.id)||Promise.resolve();const next=previous.catch(()=>{}).then(()=>draftOnDevice(row,day,shift));state.writes.set(row.id,next);paintStatus(Number(e.target.dataset.index));updateTotal();updateStats();}}});$('#rows').addEventListener('click',e=>{
   const choice=e.target.closest('[data-pickfarmer]');if(choice){
     const i=Number(choice.dataset.pickfarmer);state.active=i;state.col=1;$('.collectorApp')?.classList.remove('show-keypad');renderRows();focusGrid(i,1);return;
   }
   if(e.target.closest('[data-close-farmer]')){state.active=-1;$('.collectorApp')?.classList.remove('show-keypad');renderRows();return;}
   if(e.target.closest('[data-toggle-keypad]')){$('.collectorApp')?.classList.toggle('show-keypad');return;}
   if(e.target.closest('[data-save-farmer]')){saveActive(false);return;}
   const feedChoice=e.target.closest('[data-pickfeed]');if(feedChoice){feedModal(Number(feedChoice.dataset.pickfeed));return;}
   const x=e.target.closest('[data-feed]');if(x)feedModal(Number(x.dataset.index));
 });}
 async function start(){
   if(demo){state.center={id:1,name:'लोणी केंद्र'};state.directory=structuredClone(sample);shell();state.rows=structuredClone(sample);renderRows();return;}
   try{await initializeCache();state.cacheAvailable=true;}catch(e){state.cacheAvailable=false;state.storageError=e.message;}
   if(!state.token){login();return;}
   const cached=await cachedDevice();let verified=null;
   try{
     verified=await api('/api/v3/me');
     if(verified.role!=='COLLECTOR')throw Object.assign(Error('हा स्क्रीन फक्त दूध संकलकासाठी आहे'),{status:403});
     const device=await onlineBootstrap();
     loadDevice(device);sessionStorage.setItem('dairyai-v312-approved-scope',state.scope);
     shell();await load();
     if(state.cacheAvailable)store.askForDurableStorage().catch(()=>{});
     syncQueue();
   }catch(e){
     if(e.status===401||e.status===403){state.token=null;sessionStorage.removeItem('dairyai-v3-token');sessionStorage.removeItem('dairyai-v312-approved-scope');login();$('#authError').textContent=e.message;return;}
     const approved=verified ? (cached && verified.user_id===cached.user_id && verified.dairy_id===cached.dairy_id)
       : (cached && store.scopeId(cached)===sessionStorage.getItem('dairyai-v312-approved-scope'));
     if(approved&&state.cacheAvailable){loadDevice(cached);state.server='unreachable';shell();await load();notification('सर्व्हर बंद आहे. फोनवर ऑफलाइन काम सुरू ठेवता येईल.');}
     else {login();$('#authError').textContent='सर्व्हर उपलब्ध नाही; या फोनवर आधीची सुरक्षित सत्र-ओळख सापडली नाही.';}
   }
 }
 async function load(append=false){
   const selectedFarmerId=state.rows[state.active]?.id;
   if(!append){state.cursor=null;state.offlineOffset=0;}
   const sequence=++state.requestSeq;
   if(state.searchAbort)state.searchAbort.abort();state.searchAbort=new AbortController();
   try{
     state.loading=true;let rows=[],retrieved=false;
     if(demo){rows=sample.filter(r=>(r.code+r.name).toLowerCase().includes(state.term.toLowerCase()));state.lastLatency=0;state.cursor=null;}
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
         notification('API ला संपर्क झाला नाही. फोनवरची यादी वापरत आहोत. '+(e.message||''),true);
       }
     }
     if(sequence!==state.requestSeq)return;
     if(!retrieved&&!demo){
       const cached=state.cacheAvailable?await store.snapshots(state.scope,state.date,state.shift):[];
       const byId=new Map(cached.map(r=>[r.id,r]));
       const term=state.term.toLocaleLowerCase();
       const filtered=state.directory.filter(r=>(String(r.code)+' '+r.name).toLocaleLowerCase().includes(term));
       const offset=append?state.offlineOffset:0;
       rows=filtered.slice(offset,offset+50).map(r=>({...r,...byId.get(r.id)}));
       state.offlineOffset=offset+rows.length;
       state.cursor=state.offlineOffset<filtered.length?'offline:'+state.offlineOffset:null;
       state.lastLatency=null;
     }
     if(sequence!==state.requestSeq)return;
     if(state.cacheAvailable&&state.scope){await Promise.allSettled([...state.writes.values()]);await refreshLocal();}
     const merged=overlaySaved(rows);
     state.rows=append?[...state.rows,...merged.filter(r=>!state.rows.some(x=>x.id===r.id))]:merged;
   if(!append)state.active=state.rows.findIndex(x=>x.id===selectedFarmerId);
   renderRows();updateOnline();
   }catch(e){if(e.name!=='AbortError')notification('यादी दाखवता आली नाही: '+e.message,true);}
   finally{if(sequence===state.requestSeq)state.loading=false;}
 }
 function renderRows(){
   const list=$('#rows');if(!list)return;
   if(state.view==='feed'){
     list.innerHTML=state.rows.map((farmer,i)=>`<div class="rrow farmer-choice"><button type="button" class="farmerPick" data-pickfeed="${i}"><span class="farmer-number">${esc(farmer.code)}</span><span class="farmer-identity"><strong>${esc(farmer.name)}</strong><small>पशुखाद्य विक्री नोंदवा</small></span><span class="pick-arrow">›</span></button></div>`).join('')||'<div class="empty">शेतकरी सापडले नाहीत</div>';
     $('#more').hidden=!state.cursor;updateStats();return;
   }
   // Keep all farmers in the register but never expose/edit their litres until selected.
   list.innerHTML=state.rows.map((r,i)=>{
     const [label,kind]=localLabel(r),selected=i===state.active;
     const status=`<span class="rstatus ${kind}" id="rs-${i}" title="${esc(r.error||label)}" aria-live="polite">${esc(r.error?'⚠ '+r.error:label)}</span>`;
     if(!selected)return `<div class="rrow farmer-choice" data-row="${i}">
       <button type="button" class="farmerPick" data-pickfarmer="${i}" aria-label="रोल ${esc(r.code)} · ${esc(r.name)} निवडा">
        <span class="farmer-number">${esc(r.code)}</span><span class="farmer-identity"><strong>${esc(r.name)}</strong><small>${esc(r.code)} · ${esc(r.milk_category||'दूध')}</small></span>
        ${status}<span class="pick-arrow">›</span></button></div>`;
     const verified=!!(r.collection_id&&!['queued','draft','syncing','review'].includes(r.localState));
     const proof=verified?`✓ सर्व्हरवर जतन झाले · नोंद #${esc(r.collection_id)} · आवृत्ती ${esc(r.version||1)}`:
       r.localState==='queued'?'◉ फोनवर जतन · सर्व्हरला पाठवत आहोत':
       r.localState==='draft'?'◷ फोनवर मसुदा · अजून सर्व्हरवर नाही':
       r.localState==='review'?'⚠ सर्व्हरवरील नोंदीशी संघर्ष · तपासा':'लिटर जतन झाल्यावर सर्व्हरची पुष्टी येथे दिसेल';
     return `<div class="rrow farmer-selected" data-row="${i}">
      <div class="selectedFarmerHeader"><button type="button" data-close-farmer class="backToFarmers">← यादी</button>
        <div class="farmer-identity"><strong>रोल ${esc(r.code)} · ${esc(r.name)}</strong><small>दूध नोंदवही · ${esc(state.date)} · ${state.shift==='morning'?'सकाळ':'संध्याकाळ'}</small></div>${status}</div>
      <div class="entryEditor qualityEditor"><label>लिटर<input id="activeLitres" class="litres ${r.scanReview?'uncertain':''} ${r.dirty?'changed':''}"
         data-cell data-litre data-index="${i}" data-col="1" inputmode="decimal" value="${esc(r.draft??r.litres??'')}" placeholder="7.200"
         ${(r.status==='PRICED'||state.syncing||r.localState==='review')?'readonly title="तपासणी/समक्रमण सुरू"':''} aria-label="रोल ${esc(r.code)} लिटर"></label>
       <label>FAT %<input class="litres" data-cell data-fat data-index="${i}" data-col="2" inputmode="decimal" type="number" min="0.001" max="15" step="0.001" value="${esc(r.draftFat??r.collector_fat??'')}" placeholder="4.2" ${(r.status==='PRICED'||state.syncing||r.localState==='review')?'readonly':''}></label>
       <label>SNF %<input class="litres" data-cell data-snf data-index="${i}" data-col="3" inputmode="decimal" type="number" min="0.001" max="20" step="0.001" value="${esc(r.draftSnf??r.collector_snf??'')}" placeholder="8.5" ${(r.status==='PRICED'||state.syncing||r.localState==='review')?'readonly':''}></label>
       <button type="button" class="saveFarmer" data-save-farmer ${r.status==='PRICED'?'disabled':''}>✓ ${verified&&!r.dirty?'पुष्टी पहा':'नोंद जतन'}</button>
       <button type="button" class="outline" data-toggle-keypad title="अंक कीपॅड">⌨</button></div>
       <p class="provisionalHint">FAT/SNF ही संकलकाची प्राथमिक नोंद आहे. मालकाच्या तपासणीनंतरच दूध दर आणि बिल निश्चित होते.</p>
      <div class="syncProof ${verified?'confirmed':r.localState==='review'?'warning':''}" role="status" aria-live="polite">${esc(proof)}</div></div>`;
   }).join('')||'<div class="empty">या केंद्रात शेतकरी सापडले नाहीत. रोल नंबर किंवा नावाने शोधा.</div>';
   $('#more').hidden=!state.cursor;
   $('#latency').textContent=state.lastLatency===null?'ऑफलाइन यादी':`API ${state.lastLatency} ms`;
   updateTotal();updateSelected();updateStats();showReceipt();
 }
 function paintStatus(i){const node=$('#rs-'+i),row=state.rows[i];if(node&&row){const [label,kind]=localLabel(row);node.textContent=row.error?'⚠ '+row.error:label;node.title=row.error||label;node.className='rstatus '+(row.error?'err':kind);}}
 function updateSelected(){const r=state.rows[state.active];$('#selectedLabel').textContent=r?`रोल ${r.code} · ${r.name}`:'रोल निवडा';$('.collectorApp')?.classList.toggle('has-selection',!!r);document.querySelectorAll('.rrow').forEach((n,i)=>n.classList.toggle('on',i===state.active))}
 function canDiscard(){return state.cacheAvailable || !state.rows.some(r=>r.dirty) || window.confirm('फोनवर जतन न झालेल्या नोंदी रद्द करायच्या?')}
 function updateOnline(){const el=$('.online');if(el&&!demo){const down=!navigator.onLine||state.server==='unreachable';el.textContent=down?'● सर्व्हर बंद · ऑफलाइन':'● सर्व्हर उपलब्ध';el.classList.toggle('offline',down);}updateStats();}
 function updateTotal(){const num=state.rows.reduce((s,r)=>s+Number(r.draft??r.litres??0),0);$('#total').textContent=`दाखवलेले: ${num.toFixed(2)} L`}
 function selectCell(i,col){const changed=state.active!==Number(i);state.active=Number(i);state.col=Number(col);if(changed)renderRows();else updateSelected();}
 function focusGrid(row,col){if(!state.rows.length)return;row=Math.max(0,Math.min(state.rows.length-1,row));if(state.active!==row){state.active=row;renderRows();}const next=$(`[data-row="${row}"] [data-col="${col}"]`)||$(`[data-row="${row}"] [data-col="1"]`);if(next){next.focus({preventScroll:true});next.scrollIntoView({block:'nearest'});if(next.tagName==='INPUT')next.select()}}
 function gridKeys(e){const c=e.target.closest('[data-cell]');if(!c)return;const i=Number(c.dataset.index),col=Number(c.dataset.col);if(e.key==='F2'){c.dataset.editMode='1';return;}if(['ArrowUp','ArrowDown','ArrowLeft','ArrowRight'].includes(e.key)&&c.dataset.editMode!=='1'){e.preventDefault();focusGrid(i+(e.key==='ArrowUp'?-1:e.key==='ArrowDown'?1:0),Math.max(1,Math.min(3,col+(e.key==='ArrowLeft'?-1:e.key==='ArrowRight'?1:0))));}else if(e.key==='Escape'){delete c.dataset.editMode;c.blur();}else if(e.key==='Enter'){e.preventDefault();if(col===3)saveActive(true);else focusGrid(i,col+1)}else if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'){e.preventDefault();saveAll();}else if(e.key==='Tab'&&!e.shiftKey&&col===3){e.preventDefault();focusGrid(i+1,1)}}
 function keypad(k){if(state.active<0){return notification('प्रथम यादीतून शेतकरी निवडा',true);}const input=$(`[data-row="${state.active}"] input[data-litre]`);if(!input)return;let v=input.value;if(k==='back')v=v.slice(0,-1);else if(k!=='.'||!v.includes('.'))v+=k;input.value=v;input.dispatchEvent(new Event('input',{bubbles:true}));}
 async function saveActive(advance){
   const i=state.active;if(i<0||state.syncing)return;
   if(demo)return notification('नमुना स्क्रीन: नोंदी जतन होत नाहीत.');
   const row=state.rows[i];if(!row||row.status==='PRICED')return notification('तपासणी झालेली नोंद बदलता येत नाही',true);
   if(!row.dirty&&row.collection_id&&!pendingFor(row)){notification(`✓ रोल ${row.code}: सर्व्हरवर जतन झाले · नोंद #${row.collection_id}`);if(advance)focusGrid(i+1,1);return;}
   try{await (state.writes.get(row.id)||Promise.resolve());
     if(!state.cacheAvailable){await saveDirectOnline(row);notification(`✓ रोल ${row.code}: सर्व्हरवर जतन पुष्टी झाली`);}
     else{await queueRow(row);notification('◉ फोनवर जतन झाले. सर्व्हरची पुष्टी बाकी.');if(navigator.onLine&&state.token)await syncQueue();}
     if(advance)focusGrid(i+1,1);
   }catch(e){row.error=e.message;paintStatus(i);notification(e.message,true);}
 }

 // In-memory status is only a rendering cache; IndexedDB is the durable source.
 const store = window.DairyAICollectorOffline;
 function rowIdentity(row, day=state.date, shift=state.shift) {
   return store.rowKey(state.scope, day, shift, row.id);
 }
 function transient(error) {
   return !error.status || error.status >= 500 || error.status === 408 || error.status === 429;
 }
 function localLabel(row) {
   if (row.localState === 'review') return ['⚠ तपासा','err'];
   if (row.localState === 'syncing') return ['⟳ पाठवत आहे','sending'];
   if (row.localState === 'queued') return ['◉ फोनमध्ये जतन','queued'];
   if (row.localState === 'draft') return ['◷ मसुदा फोनवर','draft'];
   if (row.collection_id) return ['✓ सर्व्हरवर','confirmed'];
   return ['—','empty'];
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
       const unsynced=(await store.pending(oldScope)).length+(await store.allDrafts(oldScope)).length;
       if(unsynced)throw Error(`आधीच्या केंद्रात ${unsynced} नोंदी फोनमध्ये बाकी आहेत. केंद्र बदलण्यापूर्वी त्या सिंक/बॅकअप करा.`);
     }
     await store.put('meta',{key:'device',device});
   }
   return device;
 }
 function loadDevice(device) {
   state.device=device;
   state.scope=store.scopeId(device);
   state.center=device.center;
   state.directory=device.farmers;
 }
 async function startOffline() {
   if(!state.cacheAvailable) return login();
   const device=await cachedDevice();
   if(!device || !Array.isArray(device.farmers) || !device.farmers.length) return login();
   loadDevice(device);
   state.server='unreachable';
   shell();
   await load();
   notification('फोनवरील शेतकरी यादी उघडली. सर्व्हर सुरू झाल्यावर पुन्हा लॉगिन करून नोंदी पाठवा.');
 }
 async function refreshLocal() {
   if(!state.cacheAvailable||!state.scope) return;
   state.queueItems=await store.pending(state.scope);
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
     if(draft){row.draft=draft.quantity_litres;row.draftFat=draft.collector_fat??'';row.draftSnf=draft.collector_snf??'';row.dirty=true;row.localState='draft';}
     else if(saved){row.draft=saved.quantity_litres;row.draftFat=saved.collector_fat??'';row.draftSnf=saved.collector_snf??'';row.localState=saved.status==='REVIEW'?'review':'queued';row.error=saved.last_error||'';}
   }
   return rows;
 }
 async function draftOnDevice(row,day=state.date,shift=state.shift) {
   if(!state.scope||!state.cacheAvailable||demo)return;
   const record={key:rowIdentity(row,day,shift),scope:state.scope,farmer_id:row.id,code:row.code,name:row.name,
     collection_date:day,shift:shift,milk_type:row.milk_category==='BUFFALO'?'buffalo':'cow',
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
   if(row.status==='PRICED') throw Error('तपासणी झालेल्या नोंदी येथे बदलू शकत नाही');
   await (state.writes.get(row.id)||Promise.resolve());
   const q=Number(String(row.draft).replace(/,/g,'.'));
   if(!Number.isFinite(q)||q<=0||q>200) throw Error('लिटर ० पेक्षा जास्त आणि २०० पर्यंत असावेत');
   const fat=readQuality(row.draftFat,'FAT',15),snf=readQuality(row.draftSnf,'SNF',20);
   if(pendingFor(row)?.status==='REVIEW') throw Error('संघर्ष असलेली नोंद आधी तपासा; आपोआप बदल करणार नाही');
   const prev=pendingFor(row);
   const next={key:rowIdentity(row),scope:state.scope,farmer_id:row.id,
     code:row.code,name:row.name,collection_date:state.date,shift:state.shift,
     milk_type:row.milk_category==='BUFFALO'?'buffalo':'cow',quantity_litres:q.toFixed(3),
     collector_fat:fat,collector_snf:snf,
     operation:row.collection_id?'CORRECT':'CREATE',collection_id:row.collection_id||null,
     expected_version:row.collection_id?row.version:null,
     client_request_id:prev?.client_request_id||state.draftMap.get(row.id)?.client_request_id||uuid(),updated_at:new Date().toISOString(),
     status:'QUEUED',last_error:''};
   await store.enqueue(next); // Resolves only after IndexedDB commit.
   state.queueMap.set(row.id,next);
   state.draftMap.delete(row.id);
   state.queueItems=state.queueItems.filter(p=>p.key!==next.key).concat(next);
   row.localState='queued';row.dirty=false;row.error='';row.scanReview=false;
   paintStatus(state.rows.indexOf(row));updateStats();
   return next;
 }
 // Online-only fallback for browsers with an inaccessible IndexedDB database.
 // A server acknowledgement is required before showing any green confirmation.
 async function saveDirectOnline(row){
   if(!navigator.onLine||!state.token||state.authRequired)throw Error('फोन स्टोरेज उपलब्ध नाही. सर्व्हरशी संपर्क झाल्याशिवाय जतन करणार नाही.');
   const n=Number(String(row.draft).replace(/,/g,'.'));
   if(!Number.isFinite(n)||n<=0||n>200)throw Error('लिटर ० पेक्षा जास्त आणि २०० पर्यंत असावेत');
   const fat=readQuality(row.draftFat,'FAT',15),snf=readQuality(row.draftSnf,'SNF',20);
   const identity=[state.date,state.shift,row.id,row.collection_id||0,row.version||0].join(':');
   const clientId=state.requestKeys.get(identity)||uuid();state.requestKeys.set(identity,clientId);
   const payload={client_request_id:clientId,farmer_id:row.id,collection_date:state.date,shift:state.shift,
     milk_type:row.milk_category==='BUFFALO'?'buffalo':'cow',quantity_litres:n.toFixed(3),
     collector_fat:fat,collector_snf:snf,
     operation:row.collection_id?'CORRECT':'CREATE',
     ...(row.collection_id?{collection_id:row.collection_id,expected_version:row.version}:{})};
   const reconciled=await api('/api/v3/collector/collections/reconcile','POST',{entries:[payload]});
   const first=reconciled.results?.[0];
   if(first?.state==='conflict')throw Error(first.error||'ही नोंद आधी सर्व्हरवर आहे; पुन्हा लोड करून तपासा');
   let confirmed=first;
   if(first?.state!=='confirmed'){
     const sent=await api('/api/v3/collector/collections/batch','POST',{entries:[payload]});
     confirmed=sent.results?.[0];
   }
   if(confirmed?.state!=='confirmed'||!confirmed.record)throw Error(confirmed?.error||'सर्व्हर जतनाची पुष्टी मिळाली नाही');
   const record=confirmed.record;
   row.collection_id=record.id;row.version=record.version;row.status=record.status;
   row.litres=record.litres;row.draft=record.litres;row.collector_fat=record.collector_fat??fat;row.collector_snf=record.collector_snf??snf;row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';row.localState='';row.error='';row.dirty=false;
   state.requestKeys.delete(identity);renderRows();
   return record;
 }
 function updateStats() {
   const el=$('#saveSummary');if(!el)return;
   const saved=(state.queueItems||[]).filter(x=>x.status!=='REVIEW').length;
   const conflicts=(state.queueItems||[]).filter(x=>x.status==='REVIEW').length;
   const visible=state.rows.filter(x=>x.collection_id&&x.localState!=='queued'&&x.localState!=='review').length;
   const drafts=state.rows.filter(x=>x.localState==='draft').length;
   el.innerHTML=`<strong>✓ ${visible} सर्व्हरवर</strong> · <strong>◉ ${saved} फोनवर बाकी</strong>${drafts?` · <strong>◷ ${drafts} मसुदे</strong>`:''}${conflicts?` · <strong class="dangerText">⚠ ${conflicts} तपासा</strong>`:''}`;
   const banner=$('#syncBanner');
   if(banner){
     const down=!navigator.onLine||state.server==='unreachable';
     banner.hidden=!(down||saved||conflicts||state.storageError);
     banner.className='syncBanner '+(state.storageError?'bad':conflicts?'warning':down?'offline':'pending');
     banner.textContent=state.storageError?(navigator.onLine?'फोन स्टोरेज वापरता येत नाही · ऑनलाइन सर्व्हर जतन चालू. ऑफलाइन जतन उपलब्ध नाही.':'⚠ फोन स्टोरेज बंद आहे; ऑफलाइन जतन उपलब्ध नाही. ')+state.storageError:
       down?`${saved} नोंदी फोनवर सुरक्षित आहेत; सर्व्हर बंद/इंटरनेट नाही. काम चालू ठेवा.`:
       conflicts?`⚠ ${conflicts} नोंदी तपासाव्या लागतील. बाकीच्या नोंदी सुरक्षित आहेत.`:
       `${saved} नोंदी पाठवायच्या बाकी आहेत. Sync Now दाबा.`;
     if(state.authRequired){banner.hidden=false;banner.textContent='सत्र संपले. नोंदी फोनवर सुरक्षित आहेत. ';const b=document.createElement('button');b.textContent='पुन्हा लॉगिन';b.className='reauthButton';b.onclick=()=>{state.token=null;sessionStorage.removeItem('dairyai-v3-token');login()};banner.append(b);}
   }
 }
 async function saveAll() {
   if(state.syncing)return;
   if(demo)return notification('नमुना स्क्रीन: नोंदी फोनवर किंवा सर्व्हरवर जतन होत नाहीत.');
   if(!state.cacheAvailable){
     if(!navigator.onLine||!state.token)return notification('फोन स्टोरेज बंद आहे. ऑनलाइन लॉगिन आवश्यक.',true);
     let saved=0,failed=0;for(const row of state.rows.filter(x=>x.dirty)){try{await saveDirectOnline(row);saved++;}catch(e){row.error=e.message;failed++;}}
     notification(`✓ ${saved} सर्व्हरवर जतन. ${failed?failed+' नोंदी तपासा.':''}`,!!failed);return;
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
   const items=[...visible.values()].filter(r=>r.dirty && r.status!=='PRICED');
   if(!items.length){notification('नवीन बदल नाहीत. फोनवर बाकी नोंदी असतील तर Sync Now दाबा.');await showReceipt();return;}
   let stored=0,invalid=0;
   for(const row of items){
     try{await queueRow(row);stored++;}catch(e){row.error=e.message;invalid++;paintStatus(state.rows.indexOf(row));}
   }
   notification(`${stored} नोंदी फोनमध्ये जतन. ${invalid?invalid+' नोंदी तपासा.':''}`);
   if(navigator.onLine&&state.token)await syncQueue();
   await showReceipt();
 }

 function readQuality(value,label,max){
   const text=String(value??'').trim().replace(',','.');
   if(!text)return null;
   const num=Number(text);
   if(!Number.isFinite(num)||num<=0||num>max||!/^\d+(?:\.\d{1,3})?$/.test(text))throw Error(`${label}: 0 ते ${max} मध्ये ३ दशांशापर्यंत नोंदवा`);
   return num.toFixed(3);
 }
 function setCollectorView(view){
   state.view=view==='feed'?'feed':'milk';state.active=-1;
   document.querySelectorAll('[data-collector-view]').forEach(b=>{const active=b.dataset.collectorView===state.view;b.classList.toggle('active',active);b.setAttribute('aria-selected',active?'true':'false');});
   $('.collectorApp')?.classList.toggle('feed-view',state.view==='feed');
   renderRows();
 }
 async function showReceipt(){
   if(!state.scope||demo)return;
   try{
     const pending=state.cacheAvailable?await store.pending(state.scope):[];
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
     el.innerHTML=`<div class="receiptCounts"><span>✓ दिसणाऱ्या नोंदी सर्व्हरवर: ${confirmed}</span><span>◉ पाठवायच्या: ${queued.length}</span><span>◷ मसुदे: ${staged.length}</span><span>⚠ तपासा: ${review.length}</span></div>`+
       `<details><summary>एकेक नोंदीची पुष्टी / स्थिती (${confirmed+queued.length+staged.length+review.length})</summary>${confirmedRows.map(x=>line(x,'✓ सर्व्हर · #'+x.collection_id)).join('')}${queued.map(x=>line(x,'◉ सिंक बाकी')).join('')}${staged.map(x=>line(x,'◷ मसुदा')).join('')}${review.map(x=>line(x,x.last_error||'⚠ तपासा')).join('')}</details>`;
     state.lastBatchReceipt={confirmed,pending:queued.length,drafts:staged.length,failed:review.length};
   }catch(error){const el=$('#syncReceipt');if(el)el.textContent='नोंदींची स्थिती मिळाली नाही: '+error.message;}
 }
 function wireReconnect() {
   window.addEventListener('online',()=>{state.server='unknown';updateOnline();syncQueue();});
   window.addEventListener('offline',()=>{state.server='unreachable';updateOnline();});
   document.addEventListener('visibilitychange',()=>{if(!document.hidden&&state.token)syncQueue()});
   // Timers are best-effort while open. Browser background sync is not guaranteed.
   setInterval(()=>{if(!document.hidden&&state.token&&navigator.onLine)syncQueue();},12000);
 }
 function syncPayload(p) {
   return {client_request_id:p.client_request_id,farmer_id:p.farmer_id,
     collection_date:p.collection_date,shift:p.shift,milk_type:p.milk_type,
     collector_fat:p.collector_fat??null,collector_snf:p.collector_snf??null,
     quantity_litres:p.quantity_litres,operation:p.operation,
     ...(p.operation==='CORRECT'?{collection_id:p.collection_id,expected_version:p.expected_version}:{})};
 }
 async function confirmLocal(p,record) {
   const farmer=state.directory.find(x=>x.id===p.farmer_id)||{};
   await store.saveRows(state.scope,p.collection_date,p.shift,[{
     id:p.farmer_id,code:p.code||farmer.code||'',name:p.name||farmer.name||'',
     collector_fat:record.collector_fat??p.collector_fat??null,collector_snf:record.collector_snf??p.collector_snf??null,
     milk_category:p.milk_type==='buffalo'?'BUFFALO':farmer.milk_category||'COW1',
     collection_id:record.id,version:record.version,litres:record.litres,
     status:record.status||'RECEIVED'
   }]);
   await store.remove('pending',p.key);
   state.queueItems=state.queueItems.filter(x=>x.key!==p.key);
   if(p.collection_date===state.date&&p.shift===state.shift)state.queueMap.delete(p.farmer_id);
   if(p.collection_date===state.date&&p.shift===state.shift){
     const row=state.rows.find(x=>x.id===p.farmer_id);
     if(row){row.collection_id=record.id;row.version=record.version;row.status=record.status;
       row.litres=record.litres;row.draft=record.litres;row.collector_fat=record.collector_fat??p.collector_fat??null;row.collector_snf=record.collector_snf??p.collector_snf??null;row.draftFat=row.collector_fat??'';row.draftSnf=row.collector_snf??'';row.localState='';row.error='';row.dirty=false;
       paintStatus(state.rows.indexOf(row));if(state.active===state.rows.indexOf(row))renderRows();}
   }
   updateStats();
 }
 async function flagReview(p,why) {
   const changed={...p,status:'REVIEW',last_error:String(why||'सर्व्हरवरील नोंदीशी फरक आहे').slice(0,200)};
   await store.put('pending',changed);
   state.queueItems=state.queueItems.map(x=>x.key===p.key?changed:x);
   if(p.collection_date===state.date&&p.shift===state.shift){
     state.queueMap.set(p.farmer_id,changed);
     const row=state.rows.find(x=>x.id===p.farmer_id);
     if(row){row.localState='review';row.error=changed.last_error;paintStatus(state.rows.indexOf(row));}
   }
   updateStats();
 }
 async function syncQueue() {
   if(state.syncing||demo||!state.scope||!state.token||state.authRequired||!navigator.onLine||!state.cacheAvailable)return;
   let queue;
   try{const held=new Set((await store.allDrafts(state.scope)).map(x=>x.key));queue=(await store.pending(state.scope)).filter(x=>x.status==='QUEUED'&&!held.has(x.key));}
   catch(e){state.storageError=e.message;updateStats();return;}
   if(!queue.length)return;
   state.syncing=true;const btn=$('#syncNow');if(btn)btn.disabled=true;
   let confirmed=0, review=0;
   try{
     for(let offset=0;offset<queue.length;offset+=50){
       let chunk=queue.slice(offset,offset+50);
       const prior=await api('/api/v3/collector/collections/reconcile','POST',{entries:chunk.map(syncPayload)});
       const remaining=[];
       for(let i=0;i<chunk.length;i++){
         const p=chunk[i],out=prior.results.find(x=>x.client_request_id===p.client_request_id);
         if(out?.state==='confirmed'){await confirmLocal(p,out.record);confirmed++;}
         else if(out?.state==='conflict'){await flagReview(p,out.error||'नोंद आधीच सर्व्हरवर वेगळी आहे');review++;}
         else remaining.push(p);
       }
       if(!remaining.length)continue;
       for(const p of remaining){const row=state.rows.find(r=>r.id===p.farmer_id);
         if(row&&p.collection_date===state.date&&p.shift===state.shift){row.localState='syncing';paintStatus(state.rows.indexOf(row));}}
       const result=await api('/api/v3/collector/collections/batch','POST',{entries:remaining.map(syncPayload)});
       for(const p of remaining){
         const out=result.results.find(x=>x.client_request_id===p.client_request_id);
         if(out?.state==='confirmed'){await confirmLocal(p,out.record);confirmed++;}
         else {await flagReview(p,out?.error||'नोंद जतन झाली नाही. तपासा.');review++;}
       }
       const label=$('#syncProgress');if(label)label.textContent=`${confirmed} नोंदी सर्व्हरवर पुष्टी · ${review} तपासा`;
     }
     state.server='online';updateOnline();await showReceipt();
     notification(`✓ ${confirmed} सर्व्हरवर जतन. ${review?review+' नोंदी तपासाव्या लागतील.':'सर्व प्रलंबित नोंदी पाठवल्या.'}`);
   }catch(error){
     if(error.status===401){state.authRequired=true;notification('सत्र संपले. फोनवरील नोंदी सुरक्षित आहेत. पुन्हा लॉगिन करून Sync Now दाबा.',true);}
     else if(error.status===403){state.authRequired=true;notification('केंद्र/परवानगी बदलली. नोंदी सुरक्षित आहेत; व्यवस्थापकाला सांगा.',true);}
     else{state.server='unreachable';notification('सर्व्हरपर्यंत नोंदी पाठवता आल्या नाहीत. फोनवरील नोंदी सुरक्षित आहेत. Sync Now नंतर पुन्हा प्रयत्न करा.',true);}
     updateOnline();
   }finally{
     state.syncing=false;
     if(btn)btn.disabled=false;
     for(const row of state.rows){if(row.localState==='syncing')row.localState='queued';paintStatus(state.rows.indexOf(row));}
     updateStats();await showReceipt();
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
          !['cow','buffalo'].includes(milkType)||!Number.isFinite(litres)||litres<=0||litres>200)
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
         status:status==='REVIEW'?'REVIEW':'QUEUED',updated_at:new Date().toISOString(),last_error:''};
       prepared.push({item,status});
     }
     if(!prepared.length)throw Error('बॅकअपमध्ये नोंदी नाहीत');
     const existing=await store.pending(state.scope);
     if(prepared.some(({item})=>existing.some(x=>x.key===item.key&&(x.client_request_id!==item.client_request_id||x.quantity_litres!==item.quantity_litres))))
       throw Error('फोनवर दुसरी नोंद आधीच आहे. सुरक्षिततेसाठी आयात थांबवली.');
     if(!window.confirm(`${prepared.length} नोंदी या फोनवर परत आणायच्या? तारीख, लिटर, रोल तपासले आहेत का?`))return;
     for(const {item,status} of prepared){
       if(status==='DRAFT')await store.put('drafts',{...item,status:'DRAFT'});
       else await store.enqueue(item);
     }
     await load();notification(`${prepared.length} नोंदी फोनवर परत आणल्या. Sync Now नंतरच सर्व्हर पुष्टी होईल.`);
   }catch(e){notification('बॅकअप आयात: '+e.message,true);}
 }
 async function downloadBackup() {
   try{const total=await store.exportBackup(state.scope);notification(`${total} प्रलंबित/मसुदा नोंदींचा CSV बॅकअप डाउनलोड झाला. फाईल सुरक्षित ठेवा.`);}
   catch(e){notification(e.message,true);}
 }
 async function showConflicts() {
   const conflicts=(await store.pending(state.scope)).filter(x=>x.status==='REVIEW');
   if(!conflicts.length)return notification('तपासण्यासारख्या नोंदी नाहीत');
   overlay(`<header><strong>⚠ सर्व्हर/फोन फरक · ${conflicts.length}</strong><button data-close>✕</button></header><p class="sheet-note">या नोंदी आपोआप बदलल्या जाणार नाहीत. आधी CSV बॅकअप घ्या, मालकाशी पडताळा.</p><div class="scan-list">${conflicts.map((p,i)=>`<div class="conflictLine"><b>${esc(p.code||p.farmer_id)} · ${esc(p.collection_date)} · ${esc(p.shift)}</b><p>${esc(p.quantity_litres)} L · ${esc(p.last_error)}</p><button data-remove-conflict="${i}">पडताळल्यानंतर फोनवरील प्रलंबित नोंद काढा</button></div>`).join('')}</div>`);
   $('#dialogBody').querySelectorAll('[data-remove-conflict]').forEach(btn=>btn.onclick=async()=>{
     const p=conflicts[Number(btn.dataset.removeConflict)];
     if(!window.confirm('सर्व्हरवरील नोंद तपासली आहे आणि CSV बॅकअप घेतला आहे? फोनवरील प्रलंबित नोंदच काढली जाईल.'))return;
     await store.remove('pending',p.key);closeOverlay();await load();notification('फोनवरील प्रलंबित नोंद काढली. सर्व्हरवरील दूध नोंदी बदलल्या नाहीत.');
   });
 }

 // Import suggestions are never submitted without a human confirming row values.
 function reviewSuggestions(items,title){
   const seen={};items.forEach(i=>{seen[i.code]=(seen[i.code]||0)+1;i.needs_review=i.needs_review||
     !/^\d+(?:\.\d{1,3})?$/.test(String(i.litres))||Number(i.litres)<=0||Number(i.litres)>200||seen[i.code]>1;});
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
         if(row.status==='PRICED'){errors++;continue;}
         row.draft=x.litres;row.dirty=true;
         if(x.needs_review)row.scanReview=true;
         try{await queueRow(row);saved++;}catch(e){errors++;row.error=e.message;}
       }
       closeOverlay();renderRows();
       notification(`✓ ${saved} नोंदी फोनमध्ये जतन. ${errors?errors+' नोंदी तपासा.':''}`);
       if(saved&&navigator.onLine&&state.token)syncQueue();
     }catch(e){notification(e.message,true);}finally{btn.disabled=false;}
   };
 }

 async function photoPreview(file){if(demo)return notification('नमुना स्क्रीन: प्रतिमा स्कॅन सर्व्हरवर उपलब्ध नाही.');if(!navigator.onLine)return notification('स्कॅनसाठी इंटरनेट आवश्यक आहे',true);if(file.size>8*1024*1024)return notification('फोटो 8 MB पेक्षा कमी असावा',true);notification('फोटो तपासला जात आहे. LLM धीमा असल्यास जतन प्रक्रिया थांबणार नाही.');try{let form=new FormData();form.append('file',file,file.name||'milk.jpg');const controller=new AbortController();const limit=setTimeout(()=>controller.abort(),60000);let response;try{response=await fetch('/api/v3/collector/scan-preview',{method:'POST',headers:{Authorization:'Bearer '+state.token},body:form,signal:controller.signal})}finally{clearTimeout(limit)}const out=await response.json().catch(()=>({detail:'अवैध प्रतिसाद'}));if(!response.ok)throw Error(out.detail||'फोटो स्कॅन झाला नाही');let suggestions=out.rows.map(r=>({code:r.code,litres:r.litres,needs_review:r.needs_review}));notification(`${suggestions.length} ओळी · ${out.unmatched_count} या केंद्राबाहेरील/अनोळखी ओळी वगळल्या`);reviewSuggestions(suggestions,'फोटो स्कॅन · नोंदी तपासा');}catch(ex){notification(ex.name==='AbortError'?'स्कॅन 60 सेकंदात पूर्ण झाला नाही. पुन्हा प्रयत्न करा.':ex.message,true)}}
 function decodeCsv(text){const rows=[];let cell='',row=[],quoted=false;const add=()=>{row.push(cell);cell=''};for(let i=0;i<text.length;i++){let c=text[i];if(c==='"'){if(quoted&&text[i+1]==='"'){cell+='"';i++}else quoted=!quoted}else if(!quoted&&(c===','||c==='\t'||c===';')){add()}else if(!quoted&&(c==='\n'||c==='\r')){if(c==='\r'&&text[i+1]==='\n')i++;add();if(row.some(x=>x.trim()))rows.push(row);row=[]}else cell+=c}add();if(row.some(x=>x.trim()))rows.push(row);return rows;}
 async function importCsv(file){try{if(file.size>1024*1024)throw Error('CSV फाइल 1 MB पेक्षा लहान असावी');const csv=decodeCsv((await file.text()).replace(/^\ufeff/,''));if(csv.length<2)throw Error('CSV मध्ये नोंदी नाहीत');const head=csv[0].map(x=>x.trim().toLowerCase());const idx=(names)=>head.findIndex(h=>names.some(n=>h===n||h.includes(n)));const code=idx(['roll','code','customer','farmer id','शेतकरी क्रमांक','रोल']),litre=idx(['litre','liter','quantity','milk','लिटर','प्रमाण']);if(code<0||litre<0)throw Error('CSV मध्ये roll/code आणि litres/quantity कॉलम आवश्यक');const items=csv.slice(1,301).map(row=>({code:(row[code]||'').trim(),litres:(row[litre]||'').trim(),needs_review:false})).filter(x=>x.code);reviewSuggestions(items,'CSV आयात · नोंदी तपासा');}catch(ex){notification(ex.message,true)}}
 const devanagari='०१२३४५६७८९';function normalizeDigits(s){return String(s).replace(/[०-९]/g,c=>String(devanagari.indexOf(c)))}
 function parseVoiceCommand(s){const text=normalizeDigits(s.toLowerCase()).replace(/,/g,'.').replace(/रोल\s*क्रमांक/g,'रोल नंबर');const roll=text.match(/(?:रोल(?:\s*नंबर)?|क्रमांक|roll(?:\s*number)?)\s*[:#-]?\s*(\d{1,8})/i);const liters=text.match(/(?:लिटर|litre|liter|दूध|प्रमाण)\s*[:=-]?\s*(\d+(?:\.\d{1,3})?)/i)||text.match(/(\d+(?:\.\d{1,3})?)\s*(?:लिटर|litre|liter)/i);return roll&&liters?{code:roll[1],litres:liters[1]}:null}
 function voiceEntry(){const SpeechRecognition=window.SpeechRecognition||window.webkitSpeechRecognition;if(!SpeechRecognition){notification('या ब्राउझरमध्ये मराठी Speech Recognition उपलब्ध नाही. कीबोर्ड / CSV वापरा.',true);return}let rec=new SpeechRecognition();rec.lang='mr-IN';rec.interimResults=true;rec.continuous=false;overlay('<header><strong>आवाजाने दूध नोंद</strong><button data-close>✕</button></header><p>उदा. “रोल नंबर १०१ लिटर ८.५”</p><div id="voiceText" class="voiceText">ऐकत आहे…</div><p class="sheet-note">बोललेले शब्द दिसतील; तपासूनच सेव्ह करा.</p><button class="saveBtn" id="voiceApply" disabled>स्प्रेडशीटमध्ये भरा</button>');state.voice=rec;let parsed=null;rec.onresult=e=>{let text=Array.from(e.results).map(r=>r[0].transcript).join(' ');$('#voiceText').textContent=text;parsed=parseVoiceCommand(text);$('#voiceApply').disabled=!parsed};rec.onerror=e=>{$('#voiceText').textContent='आवाज ओळखता आला नाही: '+e.error};rec.onend=()=>{state.voice=null};$('#voiceApply').onclick=()=>{if(!parsed)return;const idx=state.rows.findIndex(r=>String(r.code)===String(parsed.code));if(idx<0){notification('या पानावर रोल '+parsed.code+' नाही. प्रथम रोल शोधा.',true);closeOverlay();return}state.rows[idx].draft=parsed.litres;state.rows[idx].dirty=true;draftOnDevice(state.rows[idx]);closeOverlay();renderRows();focusGrid(idx,1);notification('आवाजातील नोंद भरली; खात्री करून जतन करा.');};try{rec.start()}catch(ex){notification(ex.message,true)}}
 function overlay(content){$('#dialogBody').innerHTML=content;$('#dialog').hidden=false;$('#dialog').onclick=e=>{if(e.target.id==='dialog')closeOverlay()};$('#dialogBody').querySelector('[data-close]')?.addEventListener('click',closeOverlay)}function closeOverlay(){if(state.voice){try{state.voice.stop()}catch{}state.voice=null}$('#dialog').hidden=true}
 function registerModal(){overlay(`<header><strong>नवीन शेतकरी · ${esc(state.center.name)}</strong><button data-close>✕</button></header><form id="regForm"><label>रोल नंबर<input required name="code" maxlength="30" inputmode="numeric"></label><label>शेतकरी नाव<input required name="name" maxlength="120"></label><label>मोबाईल<input name="phone" maxlength="20" inputmode="tel"></label><label>गाव<input name="village" maxlength="100"></label><label>बचत वर्ग<select name="milk_category"><option value="COW1">गाय 1</option><option value="COW2">गाय 2</option><option value="BUFFALO">म्हैस</option></select></label><small>सरकारी Farmer ID, Cow IDs आणि बँक तपशील मालक पडताळेल.</small><button class="saveBtn">शेतकरी नोंदवा</button></form>`);$('#regForm').onsubmit=async e=>{e.preventDefault();if(demo){notification('डेमोमध्ये नोंदणी जतन होत नाही');closeOverlay();return;}try{const body=Object.fromEntries(new FormData(e.target));await api('/api/v3/collector/farmers','POST',body);closeOverlay();state.term=body.code;$('#farmerSearch').value=body.code;await load();notification('शेतकरी नोंदला; मालकाची पडताळणी बाकी');}catch(ex){notification(ex.message,true)}}}
 async function feedModal(i){if(!navigator.onLine||state.server==='unreachable'||!state.token)return notification('पशुखाद्य साठा पडताळणीसाठी ऑनलाइन असणे आवश्यक आहे; विक्री जतन झालेली नाही.',true);state.active=i;updateSelected();const r=state.rows[i];if(!r)return;try{const products=demo?[{id:1,name:'कापूस पेंड',unit:'BAG',price:'150.00',available:'100'},{id:2,name:'मका पशुखाद्य',unit:'KG',price:'35.00',available:'50'}]:(await api('/api/v3/collector/feed-products')).products;overlay(`<header><strong>पशुखाद्य विक्री · रोल ${esc(r.code)}</strong><button data-close>✕</button></header><form id="feedForm"><label>पशुखाद्य प्रकार<select name="product_id">${products.map(p=>`<option value="${p.id}">${esc(p.name)} · ₹${esc(p.price)} / ${esc(p.unit)} (साठा ${esc(p.available)})</option>`).join('')}</select></label><label>प्रमाण<input name="quantity" type="number" step="0.001" min="0.001" inputmode="decimal" required value="1"></label><small>पशुखाद्य स्टॉक आणि शेतकरी खाते आपोआप अपडेट होईल.</small><button class="saveBtn" ${products.length?'':'disabled'}>पशुखाद्य विक्री जतन करा</button></form>`);$('#feedForm').onsubmit=async e=>{e.preventDefault();if(demo){notification('डेमो मोड · विक्री जतन नाही');closeOverlay();return}try{const data=Object.fromEntries(new FormData(e.target));await api('/api/v3/collector/feed-sales','POST',{customer_id:r.id,sale_date:state.date,idempotency_key:uuid(),items:[{product_id:Number(data.product_id),quantity:data.quantity}]});closeOverlay();notification('पशुखाद्य विक्री नोंदली');}catch(ex){notification(ex.message,true)}}}catch(ex){notification(ex.message,true)}}
 async function recent(){if(state.active<0)return notification('प्रथम शेतकरी निवडा',true);const row=state.rows[state.active];try{const r=demo?{rows:[]}:await api('/api/v3/recent/'+row.id+'?days=3');$('#recent').hidden=false;$('#recent').innerHTML=`<strong>रोल ${esc(row.code)} · मागील ३ दिवस</strong>${r.rows.map(x=>`<div>${esc(x.collection_date)} · ${x.shift==='morning'?'सकाळ':'संध्याकाळ'} · ${esc(x.litres)} L</div>`).join('')||'<div>नोंदी नाहीत</div>'}`;}catch(ex){notification(ex.message,true)}}
 if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
 document.addEventListener('keydown',e=>{if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='s'&&!e.defaultPrevented){e.preventDefault();saveAll();}});
 start();
})();
