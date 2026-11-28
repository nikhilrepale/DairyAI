/* Three role-specific preview apps sharing the real /api/v3 backend.
   Add ?demo=1 for fictional layouts without credentials. No fake success in live mode. */
(() => {
  'use strict';
  const role = document.body.dataset.view;
  // A shared WhatsApp URL mistakenly opened as farmer.html?invite=… must still
  // enter the invitation flow, rather than dropping into the OTP login screen.
  if(role==='farmer'){const invited=new URLSearchParams(location.search).get('invite');
    if(invited){location.replace('/onboarding/join.html?invite='+encodeURIComponent(invited));return}}
  const demo = new URLSearchParams(location.search).get('demo') === '1' || document.body.dataset.demo === '1';
  const state = { session: null, token: demo ? null : sessionStorage.getItem('dairyai-v3-token'), shift:'morning',
    farmerId:null, rows:[], pending:[], pendingCursor:null, daySummary:null, farmers:[], notifications:[], broadcasts:[], start:dateOffset(-9),end:dateOffset(0),profile:null,finance:null,error:'',message:'',farmerTab:'home',farmerInboxLoaded:false, inboxOpen:false, seenIds:new Set(), pushConfigured:false };
  let pushRegistrationAttempted=false;
  let inboxPollBusy=false, inboxPrimed=false, latestBroadcast=0, latestNotification=0;
  const inboxRecent = items => (items||[]).filter(x=>{const d=Date.parse(x.created_at||'');return Number.isFinite(d)&&d>=Date.now()-10*86400000}).sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at));
  const broadcastMarkup=items=>''; // All messages render in the same latest-first inbox.
  const noticeMarkup=(items,messages=[])=>[
    ...inboxRecent(messages).map(m=>({...m,uid:'b-'+m.id,kind:'OWNER_MESSAGE',title:'डेअरीचा संदेश'})),
    ...inboxRecent(items).map(n=>({...n,uid:'n-'+n.id}))
  ].sort((a,b)=>Date.parse(b.created_at)-Date.parse(a.created_at)).map(n=>{
    const seen=state.seenIds.has(String(n.uid));
    const shift=n.shift==='morning'?'सकाळ':n.shift==='evening'?'संध्याकाळ':'';
    return `<button type="button" class="notify farmer-message-card ${seen?'read':'unread'} ${Number(n.version||0)>1?'dairyai-edited':''}"
      data-message-uid="${esc(n.uid)}" aria-label="${esc(n.title||'संदेश')} — तपशील पहा">
      <span class="notify-icon" aria-hidden="true">${n.kind==='OWNER_MESSAGE'?'✉':'✓'}</span>
      <span class="farmer-message-text"><strong>${esc(n.title||'दूध सूचना')}</strong><small>${esc(new Date(n.created_at).toLocaleDateString('mr-IN'))}${shift?' · '+esc(shift):''}</small>
      <span class="farmer-message-preview">${esc(n.message||'नोंद पहा')}</span></span>
      ${seen?'':`<span class="farmer-unread-dot" aria-label="न वाचलेला संदेश"></span>`}<span class="farmer-message-chevron" aria-hidden="true">›</span>
    </button>`;
  }).join('')||'<p class="small">गेल्या १० दिवसांत नवीन संदेश नाहीत.</p>';
  function openPrint(title,markup){const win=window.open('','_blank');if(!win){alert('PDF साठी पॉपअप परवानगी द्या.');return}win.document.write(`<!doctype html><html lang="mr"><meta charset="utf-8"><title>${esc(title)}</title><style>body{font-family:system-ui,'Noto Sans Devanagari',sans-serif;margin:30px;color:#17212c}h1{text-align:center}table{width:100%;border-collapse:collapse}td,th{border:1px solid #bbb;padding:8px}footer{margin-top:50px;display:flex;justify-content:space-between}@media print{button{display:none}}</style><h1>${esc(title)}</h1>${markup}<button onclick="print()">PDF / प्रिंट</button></html>`);win.document.close();win.focus();}
  function farmerAdvancePrint(){const amount=Number(document.getElementById('advanceAmount')?.value||0);if(!Number.isFinite(amount)||amount<=0||amount>100000000){alert('योग्य रक्कम भरा');return}const p=state.profile||{};openPrint('अग्रिम रक्कम मागणी अर्ज',`<p>प्रति, व्यवस्थापक / अध्यक्ष, दुग्ध संस्था</p><p>विषय: ₹${amount.toLocaleString('en-IN')} अग्रिम रक्कम मिळणेबाबत विनंती.</p><p>मी, <b>${esc(p.name||'____________')}</b> (रोल क्रमांक ${esc(p.code||'—')}), आपल्या संस्थेकडे ₹${amount.toLocaleString('en-IN')} अग्रिम रकमेची विनंती करीत आहे.</p><p>अर्ज दिनांक: ${esc(new Date().toLocaleDateString('mr-IN'))}</p><p>हा अर्ज विनंती आहे; डेअरी मालकाची मंजुरी किंवा शिफारस नाही.</p><footer><span>अर्जदाराची सही: __________</span><span>कार्यालयीन वापरासाठी: __________</span></footer>`)}
  async function farmerBillsPrint(){const start=document.getElementById('billStart')?.value,end=document.getElementById('billEnd')?.value;if(!start||!end||end<start){alert('योग्य तारीख निवडा');return}try{const data=await api(`/api/v3/farmer/bills?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`);const bills=data.bills||[];if(!bills.length){alert('या कालावधीत अंतिम केलेले बिल नाही.');return}openPrint(`${data.dairy_name||'दुग्ध संस्था'} — मुदतवार दूध बिल`, `<p>शेतकरी: ${esc(state.profile?.name||'')} | ${esc(start)} ते ${esc(end)}</p><table><thead><tr><th>मुदत</th><th>दूध रक्कम</th><th>खाद्य कपात</th><th>अग्रिम</th><th>व्याज</th><th>अनामत</th><th>देय</th></tr></thead><tbody>${bills.map(b=>`<tr><td>${esc(b.start)} – ${esc(b.end)}</td><td>${currency(b.milk_amount)}</td><td>${currency(b.feed_amount)}</td><td>${currency(b.advance_principal)}</td><td>${currency(b.advance_interest)}</td><td>${currency(b.anamat_amount)}</td><td>${currency(b.payable)}</td></tr>`).join('')}</tbody></table>`)}catch(e){alert(e.message||'बिल मिळाले नाही')}}
  function showEntrySheet(rows){
    document.getElementById('dairyai-entry-sheet')?.remove();
    const overlay=document.createElement('div');overlay.id='dairyai-entry-sheet';overlay.className='dairyai-sheet-overlay';
    overlay.innerHTML=`<section class="dairyai-sheet" role="dialog" aria-modal="true" aria-label="दूध नोंद"><button class="dairyai-sheet-close" aria-label="बंद करा">✕</button><h2>दुधाची नोंद</h2>${rows.map(([k,v])=>`<div class="dairyai-sheet-row"><span>${esc(k)}</span><strong>${esc(v??'—')}</strong></div>`).join('')}</section>`;
    overlay.addEventListener('click',e=>{if(e.target===overlay||e.target.closest('.dairyai-sheet-close'))overlay.remove()});
    document.body.append(overlay);
  }
  function noteForUid(uid){
    if(uid.startsWith('b-'))return state.broadcasts.find(x=>'b-'+x.id===uid);
    return state.notifications.find(x=>'n-'+x.id===uid);
  }
  async function openNoticeEntry(uid){
    const note=noteForUid(uid);if(!note)return;
    markNoticeRead(uid);
    const title=uid.startsWith('b-')?'डेअरीचा संदेश':note.title||'दूध नोंद';
    const date=note.created_at?new Date(note.created_at).toLocaleString('mr-IN'):'—';
    // Show the tapped message immediately, even when the collection API is slow.
    showEntrySheet([['दिनांक',date],['संदेश',note.message||'—']]);
    const sheet=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(sheet)sheet.querySelector('h2').textContent=title;
    if(uid.startsWith('b-')||(!note.collection_id&&!note.feed_sale_id))return;
    const opened=document.getElementById('dairyai-entry-sheet');
    try{
      const d=await api(`/api/v3/notifications/${Number(note.id)}/entry`),c=d.collection||{};
      if(document.getElementById('dairyai-entry-sheet')!==opened)return;
      if(d.feed_sale){const f=d.feed_sale;if(f.reassigned){showEntrySheet([['स्थिती','ही विक्री आता तुमच्या खात्यात नाही'],['संदेश',note.message||'—']]);const a=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(a)a.querySelector('h2').textContent=title;return;}showEntrySheet([['दिनांक',f.sale_date],['विक्री क्रमांक',f.id],['पशुखाद्य',f.items.map(x=>x.product+' · '+x.quantity+' '+x.unit).join(', ')],['एकूण कपात',f.voided?'₹0 (विक्री रद्द)':currency(f.total_amount)],['स्थिती',f.voided?'रद्द':'नोंदवलेली / सुधारित']]);
        const detail=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(detail)detail.querySelector('h2').textContent=title;return;}
      showEntrySheet([['दिनांक',c.collection_date||c.date||date],['पाळी',c.shift==='morning'?'सकाळ':c.shift==='evening'?'संध्याकाळ':c.shift||'—'],
        ['दूध (लिटर)',c.litres||'—'],['फॅट',c.fat??c.collector_fat??'तपासणी बाकी'],['SNF',c.snf??c.collector_snf??'तपासणी बाकी'],
        ['रक्कम',c.amount==null?'तपासणी बाकी':currency(c.amount)],['स्थिती',d.edited?'सुधारित':'मूळ नोंद'],
        ...(d.quantity_warning?.warning?[['⚠ दूध प्रमाण तपासा',`मागील ३ दिवसांची सरासरी ${d.quantity_warning.baseline_litres} लि. · फरक ${d.quantity_warning.difference_litres} लि.`]]:[])]);
      const actual=document.querySelector('#dairyai-entry-sheet .dairyai-sheet');if(actual){actual.querySelector('h2').textContent=title;if(d.quantity_warning?.warning)actual.classList.add('dairyai-vague-entry')}
    }catch(error){
      if(document.getElementById('dairyai-entry-sheet')!==opened)return;
      const tip=document.createElement('p');tip.className='farmer-message-detail-error';tip.textContent='नोंदीचे तपशील मिळाले नाहीत. संदेश वर दिलेला आहे. पुन्हा प्रयत्न करा.';
      opened.querySelector('.dairyai-sheet')?.appendChild(tip);
    }
  }
  function markNoticeRead(uid){
    state.seenIds.add(String(uid));
    try{localStorage.setItem('dairyai-read-notes-'+(state.farmerId||'unknown'),JSON.stringify([...state.seenIds].slice(-500)))}catch(_e){}
    const card=[...document.querySelectorAll('[data-message-uid]')].find(n=>n.dataset.messageUid===uid);
    if(card){card.classList.remove('unread');card.classList.add('read');card.querySelector('.farmer-unread-dot')?.remove();}
    updateUnreadBadge();
  }
  function updateUnreadBadge(){
    const unread=state.notifications.filter(n=>!state.seenIds.has('n-'+n.id)).length+
      state.broadcasts.filter(n=>!state.seenIds.has('b-'+n.id)).length;
    document.querySelectorAll('[data-unread-count]').forEach(el=>{el.textContent=unread>99?'99+':String(unread);el.hidden=!unread});
    const banner=document.getElementById('farmerUnreadAction');if(banner){banner.hidden=!unread;banner.textContent=`${unread} नवीन संदेश — वाचण्यासाठी उघडा ›`}
  }
  async function initFarmerPush(){
    if(demo||role!=='farmer'||!state.token||!window.isSecureContext||!('Notification' in window)||!('serviceWorker' in navigator))return;
    const status=document.getElementById('farmerPushStatus');
    if(Notification.permission==='denied'){if(status)status.textContent='फोनच्या सेटिंगमध्ये सूचना परवानगी सुरू करा. ॲपमधील संदेश तरीही दिसतील.';return}
    if(Notification.permission!=='granted'){if(status)status.textContent='दूध नोंदींच्या सूचना मिळवण्यासाठी परवानगी द्या.';return}
    try{
      const cfg=await api('/api/v3/push/config');
      if(!cfg.enabled){if(status)status.textContent='Firebase सर्व्हरवर सेटअप बाकी आहे (Web config / VAPID). अ‍ॅपमधील संदेश सुरू आहेत.';return}
      if(!window.firebase?.messaging){if(status)status.textContent='Firebase लायब्ररी लोड झाली नाही. Chrome मध्ये इंटरनेट तपासा.';return}
      if(!firebase.apps.length)firebase.initializeApp(cfg.firebase);
      const reg=await navigator.serviceWorker.register('/service-worker.js',{scope:'/'});await navigator.serviceWorker.ready;
      const token=await firebase.messaging().getToken({vapidKey:cfg.vapid_public_key,serviceWorkerRegistration:reg});
      if(!token)throw Error('FCM token unavailable');
      await api('/api/v3/push/token','POST',{token});
      if(status)status.textContent='✓ फोन Firebase ला जोडला आहे. सर्व्हर संदेश पाठवेल तेव्हा सूचना मिळेल.';
      // Inform the user if server delivery is still missing even though browser registration passed.
      try{
        const health=await api('/api/v3/push/status');
        if(status&&!health.service_credentials_available)status.textContent='फोन नोंदणी झाली; पण सर्व्हरवर Firebase पाठवण्याची की सेट केलेली नाही. डेअरीला कळवा.';
      }catch(error){console.warn('FCM status check:',error)}
      firebase.messaging().onMessage(()=>{void refreshFarmerInbox()});
    }catch(e){if(status)status.textContent='Firebase सूचना सुरू झाल्या नाहीत: '+(e?.message||'अज्ञात त्रुटी')+'. अ‍ॅपमधील संदेश उपलब्ध आहेत.';console.warn('FCM registration:',e)}
  }
  async function refreshFarmerInbox(){
    if(demo||role!=='farmer'||!state.token||inboxPollBusy||document.visibilityState==='hidden')return;
    inboxPollBusy=true;
    try{
      const [notes, messages]=await Promise.all([api('/api/v3/notifications'),api('/api/v3/messages/mine')]);
      const allNotes=notes.notifications||[], allMessages=messages.messages||[];
      const newNotes=allNotes.filter(n=>Number(n.id)>latestNotification);
      const newMessages=allMessages.filter(m=>Number(m.id)>latestBroadcast);
      state.notifications=inboxRecent(allNotes);state.broadcasts=inboxRecent(allMessages);
      latestNotification=Math.max(latestNotification,...allNotes.map(n=>Number(n.id)||0));
      latestBroadcast=Math.max(latestBroadcast,...allMessages.map(m=>Number(m.id)||0));
      const messageList=document.getElementById('farmerMessagesList');if(messageList)messageList.innerHTML='';
      const noticeList=document.getElementById('farmerNoticesList');if(noticeList)noticeList.innerHTML=noticeMarkup(state.notifications,state.broadcasts);
      updateUnreadBadge();
      if(inboxPrimed&&(newNotes.length||newMessages.length)){
        const banner=document.getElementById('farmerInboxNew');
        if(banner){banner.hidden=false;banner.textContent=`${newNotes.length+newMessages.length} नवीन सूचना / संदेश आले आहेत`}
        const recent=newMessages[0]||newNotes[0];
        if(recent&&'Notification' in window&&Notification.permission==='granted'){
          try{new Notification('माझी डेअरी · नवीन संदेश',{body:recent.message,tag:'dairyai-farmer-inbox'})}catch(_ignored){}
        }
      }
      inboxPrimed=true;state.farmerInboxLoaded=true;
      const err=document.getElementById('farmerInboxError');if(err)err.hidden=true;
    }catch(_ignored){const err=document.getElementById('farmerInboxError');if(err){err.hidden=false;err.textContent='संदेश मिळाले नाहीत. इंटरनेट तपासून पुन्हा प्रयत्न करा.'}}
    finally{inboxPollBusy=false}
  }
  // No continuous polling: fetch inbox on app open and on explicit refresh.
  // If the farmer returns to the app after 5 minutes, refresh once. This is
  // not Firebase/FCM; it avoids two API calls every eight seconds per farmer.
  let lastInboxCheck=Date.now();
  document.addEventListener('visibilitychange',()=>{
    if(role==='farmer' && state.farmerInboxLoaded && state.farmerTab==='messages' && document.visibilityState==='visible' &&
        Date.now()-lastInboxCheck>=300_000){
      lastInboxCheck=Date.now();void refreshFarmerInbox();
    }
  });
  let farmerInstallPrompt=null;
  if(role==='farmer')window.addEventListener('beforeinstallprompt',event=>{
    event.preventDefault();farmerInstallPrompt=event;
    const button=document.getElementById('farmerInstall');if(button)button.hidden=false;
  });
  navigator.serviceWorker?.addEventListener('message',event=>{if(event.data?.type==='DAIRYAI_OPEN_INBOX'){state.farmerTab='messages';if(role==='farmer')void loadRole()}});
  const root = document.getElementById('app');
  if(role==='farmer' && window.isSecureContext && 'serviceWorker' in navigator){
    navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
  }
  const today = () => new Date().toLocaleDateString('en-CA');
  function dateOffset(delta){const d=new Date();d.setDate(d.getDate()+delta);const y=d.getFullYear(),m=String(d.getMonth()+1).padStart(2,'0'),day=String(d.getDate()).padStart(2,'0');return `${y}-${m}-${day}`;}
  const esc=x=>String(x??'').replace(/[&<>"']/g,s=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[s]));
  const currency=v=>'₹'+Number(v||0).toLocaleString('en-IN',{minimumFractionDigits:2,maximumFractionDigits:2});
  const sampleFarmers=[{id:105,code:'105',name:'सुनिता पाटील'},{id:106,code:'106',name:'राजेंद्र शिंदे'},{id:107,code:'107',name:'सचिन देशमुख'}];
  const sampleRows=[
    {id:11,farmer_id:105,collection_date:dateOffset(0),shift:'morning',litres:'8.500',status:'PRICED',fat:'4.200',snf:'8.500',rate:'38.5000',amount:'327.25'},
    {id:12,farmer_id:106,collection_date:dateOffset(0),shift:'morning',litres:'6.750',status:'RECEIVED',fat:null,snf:null,rate:null,amount:null},
    {id:13,farmer_id:107,collection_date:dateOffset(0),shift:'morning',litres:'9.200',status:'RECEIVED',fat:null,snf:null,rate:null,amount:null},
    {id:14,farmer_id:105,collection_date:dateOffset(-1),shift:'evening',litres:'7.200',status:'PRICED',fat:'4.100',snf:'8.600',rate:'38.0000',amount:'273.60'},
    {id:15,farmer_id:105,collection_date:dateOffset(-1),shift:'morning',litres:'8.000',status:'PRICED',fat:'4.200',snf:'8.500',rate:'38.5000',amount:'308.00'},
  ];
  const demoNotes=[
    {id:3,kind:'QUALITY_CONFIRMED',title:'दुधाचे बिल तयार झाले',message:'८.५० लिटर | फॅट ४.२ | SNF ८.५ | रक्कम ₹३२७.२५'},
    {id:2,kind:'MILK_COLLECTED',title:'दूध स्वीकारले',message:'आज सकाळ · ८.५० लिटर · तपासणी पूर्ण'},
    {id:1,kind:'MILK_COLLECTED',title:'दूध स्वीकारले',message:'काल संध्याकाळ · ७.२० लिटर'},
  ];
  async function api(path, method='GET', body){
    const r=await fetch(path,{method,headers:{'Authorization':'Bearer '+state.token,...(body?{'Content-Type':'application/json'}:{})},body:body?JSON.stringify(body):undefined});
    let out;try{out=await r.json()}catch{out={detail:`HTTP ${r.status}`}}
    if(!r.ok){const rid=r.headers.get('x-request-id');throw new Error((typeof out.detail==='string'?out.detail:JSON.stringify(out.detail||r.status))+(rid?' · Ref '+rid:''));}
    return out;
  }
  const fName=id=>state.farmers.find(x=>x.id===id)?.name||`Farmer #${id}`;
  const fCode=id=>state.farmers.find(x=>x.id===id)?.code||String(id);
  const header=(label,sub)=>`<div class="top"><div class="logo"><i>◒</i><span>DairyAI</span></div><div class="row">${demo?'<span class="demo">DEMO · fictional data</span>':''}<span class="role">${esc(label)}</span></div></div><div class="intro"><div><h1>${esc(sub)}</h1><p>${role==='collector'?'दूध संकलन · कमी क्लिक्स, जलद नोंद':role==='owner'?'प्रत्येक शेतकऱ्याची स्वतंत्र FAT/SNF तपासणी':'तुमचे दूध, तुमची कमाई आणि पावत्या'}</p></div><div class="status"><span class="dot"></span>${demo?'Preview mode':'Backend connected'}</div></div>`;
  const shell=(label,title,content)=>`<div class="page">${header(label,title)}${state.error?`<div class="alert error" role="alert">${esc(state.error)}</div>`:''}${state.message?`<div class="alert success" role="status">${esc(state.message)}</div>`:''}${content}<div class="footer">DairyAI V3 · ${demo?'Prototype — no database changes':'Pilot integration — no offline queue yet'} · <a class="link" href="collector.html${demo?'?demo=1':''}">Collector</a> · <a class="link" href="owner.html${demo?'?demo=1':''}">Owner</a> · <a class="link" href="farmer.html${demo?'?demo=1':''}">Farmer</a></div><div class="mobile-foot"><span>☰&nbsp; ${role==='collector'?'संकलन':role==='owner'?'तपासणी':'माझे दूध'}</span><span>◉&nbsp; ${role==='collector'?'नोंदी':role==='owner'?'दैनिक काम':'बिल'}</span><span>⚙&nbsp; सेटिंग</span></div></div>`;
  function collectorPage(){
    const recent=state.rows.filter(r=>r.farmer_id===Number(state.farmerId)).slice(0,6);
    const fopts=state.farmers.map(f=>`<option value="${f.id}" ${Number(state.farmerId)===f.id?'selected':''}>${esc(f.code)} · ${esc(f.name)}</option>`).join('');
    const markup=`<div class="layout"><section class="panel"><div class="row"><h2>नवीन दूध नोंद</h2><span class="pill">${state.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'}</span></div><p class="sub">संकलन तारीख ${esc(today())}</p><form id="collectionForm"><div class="field"><label>शेतकरी निवडा</label><input id="searchFarmer" placeholder="नाव किंवा शेतकरी क्रमांक शोधा" autocomplete="off"><select id="farmerId" required>${fopts}</select></div><div class="field"><label>संकलन वेळ</label><div class="toggle"><button type="button" data-shift="morning" class="${state.shift==='morning'?'on':''}">☀ सकाळ</button><button type="button" data-shift="evening" class="${state.shift==='evening'?'on':''}">☾ संध्याकाळ</button></div></div><div class="field biginput"><label>दूध (लिटर)</label><input name="quantity" type="number" min="0.001" max="200" step="0.001" placeholder="0.000" required inputmode="decimal"></div><div class="field"><label>दुधाचा प्रकार</label><select name="milk_type"><option value="cow">गाय</option><option value="buffalo">म्हैस</option></select></div><button class="primary" type="submit">✓ &nbsp; दूध नोंदवा</button></form><div class="alert">${demo?'Demo mode: saving is disabled.':'Online-only pilot: if disconnected, do not assume the entry was saved.'}</div></section><section class="panel"><div class="row"><h2>गेल्या ३ दिवसांच्या नोंदी</h2><span class="pill">Live history</span></div><p class="sub">शेतकऱ्याची अलीकडील सकाळ व संध्याकाळ नोंद</p>${recent.length?recent.map(r=>`<div class="entry"><div class="row"><div><strong>${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.collection_date)}</strong><div class="small">${r.status==='PRICED'?'FAT '+esc(r.fat)+' · SNF '+esc(r.snf):'FAT / SNF तपासणी बाकी'}</div></div><div style="text-align:right"><strong>${esc(r.litres)} L</strong><div class="small">${r.amount!==null?currency(r.amount):'Pending'}</div></div></div></div>`).join(''):'<p class="small">अजून नोंदी उपलब्ध नाहीत.</p>'}<div class="sep"></div><div class="row"><span class="small">मागील ३ दिवसांचा तपशील</span><button class="ghost" id="refresh">↻ Refresh</button></div></section></div>`;
    root.innerHTML=shell('Milk Collector','दूध संकलन',markup);
    root.querySelectorAll('[data-shift]').forEach(b=>b.onclick=()=>{state.shift=b.dataset.shift;collectorPage()});
    root.querySelector('#farmerId').onchange=async e=>{state.farmerId=Number(e.target.value); await refreshRecent()};
    root.querySelector('#searchFarmer').oninput=async e=>{
      const text=e.target.value.trim();if(demo){const list=sampleFarmers.filter(f=>(f.name+f.code).includes(text));refreshFarmerOptions(list);return}
      if(text.length<2)return;
      try{const data=await api(`/api/v3/farmers?q=${encodeURIComponent(text)}&limit=30`);state.farmers=data.farmers;refreshFarmerOptions(data.farmers)}catch(err){showError(err)}
    };
    root.querySelector('#refresh').onclick=refreshRecent;
    root.querySelector('#collectionForm').onsubmit=async e=>{
      e.preventDefault();if(demo){state.message='Preview only — no milk saved';collectorPage();return}
      const form=new FormData(e.target);const btn=e.target.querySelector('button[type=submit]');btn.disabled=true;
      try{await api('/api/v3/collections','POST',{
        farmer_id:Number(root.querySelector('#farmerId').value),collection_date:dateOffset(0),
        shift:state.shift,milk_type:form.get('milk_type'),quantity_litres:String(form.get('quantity')),
        client_request_id:crypto.randomUUID(),
      });state.message='दूध नोंद यशस्वी · Farmer notification saved';state.error='';await refreshRecent()}
      catch(err){showError(err)}finally{btn.disabled=false}
    };
  }
  function refreshFarmerOptions(list){const el=root.querySelector('#farmerId');if(!el)return;el.innerHTML=list.map(f=>`<option value="${f.id}">${esc(f.code)} · ${esc(f.name)}</option>`).join('');if(list.length){state.farmerId=list[0].id;refreshRecent()}}
  async function refreshRecent(){if(!demo){try{const rows=await api(`/api/v3/recent/${state.farmerId}?days=3`);state.rows=rows.rows;state.error=''}catch(err){showError(err);return}}collectorPage()}
  function ownerPage(){
    const todayRows=state.rows.filter(r=>r.collection_date===dateOffset(0));
    const pending=state.pending||[];
    const litre=Number(state.daySummary?.litres||0);
    const amount=Number(state.daySummary?.confirmed_amount||0);
    const pendingCount=Number(state.daySummary?.pending_quality||0);
    const quality=pending.map(r=>`<div class="quality-entry" data-row="${r.id}"><div><strong>${esc(fCode(r.farmer_id))} · ${esc(fName(r.farmer_id))}</strong><div class="statusline">${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.litres)} L</div></div><div class="score"><div><label>FAT</label><input data-fat="${r.id}" type="number" min="0.1" max="15" step="0.1" placeholder="4.2" inputmode="decimal"></div><div><label>SNF</label><input data-snf="${r.id}" type="number" min="0.1" max="20" step="0.1" placeholder="8.5" inputmode="decimal"></div></div><button class="ghost" data-test="${r.id}">✓ Save</button></div>`).join('');
    const markup=`<div class="cards"><div class="stat"><span class="label">आजचे एकूण दूध</span><div class="metric">${litre.toFixed(2)} <em>L</em></div><span class="small">सकाळ + संध्याकाळ</span></div><div class="stat"><span class="label">FAT/SNF बाकी</span><div class="metric">${pendingCount}</div><span class="small">Individual tests pending</span></div><div class="stat"><span class="label">पुष्टी झालेली कमाई</span><div class="metric">${currency(amount)}</div><span class="small">Approved quality only</span></div></div><div class="layout"><section class="panel"><div class="row"><h2>FAT / SNF तपासणी</h2><a class="link" href="farmers.html">♧ शेतकरी नोंदवही</a><span class="pill pending">${pendingCount} Pending</span></div><p class="sub">प्रत्येक संकलनासाठी स्वतंत्र तपासणी आणि दर गणना · ↑ ↓ ← → सेल बदला · Enter जतन</p>${quality||'<p class="small">सर्व नोंदी तपासल्या गेल्या आहेत.</p>'}${state.pendingCursor?'<div class="sep"></div><button class="ghost" id="morePending">Show more pending ↓</button>':''}</section><section class="panel"><div class="row"><h2>आजच्या नोंदी</h2><button class="ghost" id="refresh">↻</button></div><p class="sub">Milk collection overview</p>${todayRows.map(r=>`<div class="entry"><div class="row"><div><strong>${esc(fName(r.farmer_id))}</strong><div class="small">${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.litres)} L</div></div><div style="text-align:right">${r.amount!==null?`<strong class="money">${currency(r.amount)}</strong>`:'<span class="pill pending">Testing pending</span>'}${r.fat?`<div class="small">${esc(r.fat)} FAT · ${esc(r.snf)} SNF</div>`:''}</div></div></div>`).join('')||'<p class="small">आज नोंद नाही.</p>'}<div class="sep"></div><div class="row"><span class="small">Current term and billing</span><a class="link" href="../index.html">Open main DairyAI ↗</a></div></section></div>`;
    root.innerHTML=shell('Dairy Owner / Tester','आजचे दूध व तपासणी',markup);
    root.querySelector('#refresh').onclick=loadRole;
    const more=root.querySelector('#morePending');if(more)more.onclick=async()=>{
      if(demo)return;
      try{const r=await api(`/api/v3/quality/pending?collection_date=${dateOffset(0)}&limit=40&cursor=${state.pendingCursor}`);
          state.pending=[...state.pending,...r.rows];state.pendingCursor=r.next_cursor;ownerPage()}
      catch(err){showError(err)}
    };
    root.querySelectorAll('[data-test]').forEach(b=>b.onclick=async()=>{
      if(demo){state.message='Demo only — no test saved';ownerPage();return}
      const id=b.dataset.test, fat=root.querySelector(`[data-fat="${id}"]`).value,snf=root.querySelector(`[data-snf="${id}"]`).value;
      if(!fat||!snf){state.error='FAT आणि SNF दोन्ही आवश्यक आहेत';ownerPage();return}
      b.disabled=true;
      try{await api(`/api/v3/collections/${id}/quality`,'POST',{fat,snf});state.message='गुणवत्ता तपासली व कमाई मोजली';state.error='';await loadRole()}
      catch(err){showError(err)}finally{b.disabled=false}
    });
  }
  function printStatement(){
    const rows=state.rows||[], profile=state.profile||{}, litre=rows.reduce((a,r)=>a+Number(r.litres||0),0), earnings=rows.reduce((a,r)=>a+Number(r.amount||0),0);
    const wrapper=document.createElement('section');wrapper.className='print-statement';wrapper.id='printStatementContainer';
    wrapper.innerHTML=`<h1>DairyAI · दूध संकलन अहवाल</h1><p>शेतकरी: ${esc(profile.name||'—')} · रोल: ${esc(profile.code||'—')}</p><p>${esc(state.start)} ते ${esc(state.end)}</p><p><strong>हा तात्पुरता दूध कमाई अहवाल आहे; अंतिम बिल नाही.</strong></p><table><thead><tr><th>तारीख</th><th>वेळ</th><th>लिटर</th><th>FAT</th><th>SNF</th><th>रक्कम</th></tr></thead><tbody>${rows.map(r=>`<tr><td>${esc(r.collection_date)}</td><td>${r.shift==='morning'?'सकाळ':'संध्याकाळ'}</td><td>${esc(r.litres)}</td><td>${esc(r.fat||'—')}</td><td>${esc(r.snf||'—')}</td><td>${r.amount===null?'बाकी':currency(r.amount)}</td></tr>`).join('')}</tbody></table><p>एकूण दूध: ${litre.toFixed(2)} L · तपासलेली कमाई: ${currency(earnings)}</p>`;
    document.getElementById('printStatementContainer')?.remove();document.body.appendChild(wrapper);document.body.classList.add('printing-statement');
    const clean=()=>{document.body.classList.remove('printing-statement');wrapper.remove();window.removeEventListener('afterprint',clean)};
    window.addEventListener('afterprint',clean);window.print();
  }
  // Simple mobile-first farmer home. Four tabs are UI-only navigation; moving
  // between them never fires a SQL/API request. Messages are fetched on demand.
  function farmerPage(){
    const p=state.profile||{}, rows=state.rows||[], summary=state.summary||{};
    try{state.seenIds=new Set(JSON.parse(localStorage.getItem('dairyai-read-notes-'+(state.farmerId||'unknown'))||'[]').map(id=>/^\d+$/.test(String(id))?'n-'+id:id))}catch(_e){state.seenIds=new Set()}
    const todayIso=dateOffset(0), todayRows=rows.filter(r=>r.collection_date===todayIso);
    const totalLitres=Number(summary.litres??rows.reduce((a,r)=>a+Number(r.litres||0),0));
    const totalMilk=Number(summary.milk_earnings??rows.reduce((a,r)=>a+Number(r.amount||0),0));
    const todayLitres=todayRows.reduce((a,r)=>a+Number(r.litres||0),0);
    const todayMilk=todayRows.reduce((a,r)=>a+Number(r.amount||0),0);
    const pending=rows.filter(r=>r.amount==null).length;
    const isFinal=state.finance?.status==='FINALIZED' && !!state.finance.bill;
    const bill=isFinal?state.finance.bill:null;
    const category=({COW1:'गाय',COW2:'गाय',BUFFALO:'म्हैस'})[p.milk_category]||'—';
    const standalone=window.matchMedia?.('(display-mode: standalone)').matches||navigator.standalone===true;
    const welcome=new URLSearchParams(location.search).has('welcome');
    if(new URLSearchParams(location.search).has('inbox')){state.farmerTab='messages';history.replaceState(null,'','/ecosystem/farmer.html')}
    if(welcome)history.replaceState(null,'','/ecosystem/farmer.html');
    const values=(items)=>items.map(r=>`<article class="farmer-milk-row">
      <div class="farmer-row-symbol" aria-hidden="true">${r.shift==='morning'?'☀':'☾'}</div>
      <div class="farmer-row-text"><strong>${r.shift==='morning'?'सकाळ':'संध्याकाळ'} · ${esc(r.collection_date)}</strong>
      <small>${Number(r.litres||0).toFixed(2)} लि. ${r.fat==null?'· FAT/SNF तपासणी बाकी':`· FAT ${esc(r.fat)} · SNF ${esc(r.snf)}`}</small></div>
      <div class="farmer-row-money"><strong>${r.amount==null?'प्रलंबित':currency(r.amount)}</strong><small>${r.amount==null?'तपासणी बाकी':'दूध कमाई'}</small></div>
    </article>`).join('')||'<div class="farmer-empty">या कालावधीत दूध नोंदी नाहीत.</div>';
    const alertMessage=state.error?`<p class="farmer-notice error" role="alert">${esc(state.error)}</p>`:'';
    const messageMessage=state.message?`<p class="farmer-notice success" role="status">${esc(state.message)}</p>`:'';
    const installCard=standalone||localStorage.getItem('dairyai-farmer-install-dismissed')==='1'?'':`<section class="farmer-install">
        <div class="farmer-install-icon" aria-hidden="true">📱</div><div class="farmer-install-body">
          <strong>माझी डेअरी फोनवर ठेवा</strong><p>पुन्हा WhatsApp लिंक शोधण्याची गरज नाही.</p>
          <div class="farmer-install-actions"><button class="farmer-action" id="farmerInstall" type="button">अ‍ॅप जोडा</button>
          <button class="farmer-link-button" id="farmerDismissInstall" type="button">नंतर</button></div>
          <p class="farmer-install-help" id="farmerInstallHelp" hidden role="status"></p>
        </div></section>`;
    const summaryCard=`<section class="farmer-hero" aria-label="दूध कमाईचा सारांश">
       <div class="farmer-hero-heading"><span>${isFinal?'अंतिम देय रक्कम':'या कालावधीतील दूध कमाई'}</span><span class="farmer-hero-icon">₹</span></div>
       <div class="farmer-hero-amount">${currency(isFinal?bill.payable:totalMilk)}</div>
       <p>${isFinal?'या निवडलेल्या कालावधीचे अंतिम बिल':'फक्त तपासलेल्या दुधाची कमाई · अंतिम देय रक्कम नाही'}</p>
       <div class="farmer-hero-stats"><div><span>एकूण दूध</span><b>${totalLitres.toFixed(2)} लि.</b></div>
       <div><span>नोंदी</span><b>${esc(summary.collections??rows.length)}</b></div></div>
      </section>`;
    const latest=values(todayRows);
    const advanceOutstanding=(state.finance?.advance_rates||[]).reduce((sum,a)=>sum+Number(a.outstanding||0),0);
    const deductions=isFinal?`<div class="farmer-amount-breakdown">
         <div><span>दूध फरक</span><b>${currency(bill.difference_amount||0)}</b></div>
         <div><span>अनामत कपात</span><b>${currency(bill.anamat_amount||0)}</b></div>
         <div><span>रिबेट</span><b>${currency(bill.year_end_bonus||0)}</b></div>
         <div><span>बक्षीस</span><b>${currency(bill.special_bonus||0)}</b></div>
         <div><span>व्यवस्थापन शुल्क</span><b>${currency(bill.platform_fee_collected||0)}</b></div>
         <div class="farmer-total"><span>अंतिम देय</span><b>${currency(bill.payable)}</b></div>
        </div>`:`<p class="farmer-helper">या कालावधीचे अंतिम बिल तयार झालेले नाही. दूध कमाई ही अंदाजित देय रक्कम नाही. अनामत, अ‍ॅडव्हान्स आणि इतर कपाती अंतिम बिलात दिसतील.</p>`;
    root.innerHTML=`<div class="farmer-app"><header class="farmer-topbar">
       <div class="farmer-mark" aria-hidden="true">✦</div><div><div class="farmer-brand">माझी डेअरी</div><div class="farmer-byline">शेतकऱ्यांसाठी सोपा दूध हिशोब</div></div>
       <button class="farmer-bell" id="farmerBell" type="button" aria-label="नवीन संदेश">♧<span data-unread-count hidden></span></button><button class="farmer-refresh" id="farmerRefresh" type="button" aria-label="हिशोब पुन्हा तपासा" title="पुन्हा तपासा">↻</button></header>
       <main class="farmer-content">
       ${alertMessage}${messageMessage}
       ${welcome?'<div class="farmer-welcome">✓ तुमचे खाते सुरू झाले आहे. आता दूध नोंदी येथे पाहू शकता.</div>':''}
       <div class="farmer-greeting"><div><span>नमस्कार 👋</span><h1>${esc(p.name||'शेतकरी')}</h1><p>रोल क्रमांक ${esc(p.code||'—')} · ${esc(category)}</p></div></div>
       <section class="farmer-tab-panel" data-farmer-panel="home">
        ${summaryCard}<button type="button" id="farmerUnreadAction" class="farmer-unread-action" hidden></button><div class="farmer-advance-card"><span>शिल्लक अ‍ॅडव्हान्स</span><strong>${currency(advanceOutstanding)}</strong><button type="button" data-go-tab="account">तपशील पहा ›</button></div>${installCard}
        <div class="farmer-two-stats"><div><span>आजचे दूध</span><strong>${todayLitres.toFixed(2)} <small>लि.</small></strong></div>
          <div><span>आजची तपासलेली कमाई</span><strong>${currency(todayMilk)}</strong></div></div>
        <section class="farmer-section"><div class="farmer-section-head"><h2>आजच्या नोंदी</h2><button class="farmer-inline-link" data-go-tab="records" type="button">सर्व नोंदी पहा ›</button></div>
         ${latest}</section>
        ${pending?`<p class="farmer-helper">या कालावधीत ${pending} नोंदींची गुणवत्ता/दर तपासणी बाकी आहे.</p>`:''}
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="records" hidden>
         <section class="farmer-section"><div class="farmer-section-head"><h2>दूध नोंदी</h2><button class="farmer-inline-link" id="printStatement" type="button">प्रिंट / PDF</button></div>
         <p class="farmer-helper">तुमच्या सकाळ आणि संध्याकाळच्या नोंदी — जास्तीत जास्त ३५ दिवस</p>
         <form class="farmer-range" id="farmerDateForm"><label>सुरुवात<input id="start" type="date" value="${esc(state.start)}" required></label>
         <label>शेवट<input id="end" type="date" value="${esc(state.end)}" required></label>
         <button class="farmer-action" type="submit">पाहा</button></form>
         <div class="farmer-term-stats"><span>एकूण ${totalLitres.toFixed(2)} लि.</span><b>${currency(totalMilk)} दूध कमाई</b></div>
         ${values(rows)}</section><section class="farmer-section"><h2>हिशोब व कपात</h2>${deductions}</section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="account" hidden>
         <section class="farmer-section"><h2>शिल्लक अ‍ॅडव्हान्स</h2><p class="farmer-account-balance">${currency(advanceOutstanding)}</p></section><section class="farmer-section"><h2>मुदतवार दूध बिल</h2><p class="farmer-helper">अंतिम केलेली बिले निवडलेल्या कालावधीत मराठी PDF म्हणून मिळतील.</p><div class="farmer-range"><label>सुरुवात<input type="date" id="billStart" value="${esc(state.start)}"></label><label>शेवट<input type="date" id="billEnd" value="${esc(state.end)}"></label><button type="button" class="farmer-action" id="farmerBillsPdf">PDF / प्रिंट</button></div></section>
         <section class="farmer-section"><h2>अग्रिम अर्ज</h2><label>मागणी रक्कम (₹)<input type="number" id="advanceAmount" min="1" max="100000000" step="1" value="100000"></label><p class="farmer-helper">हा अर्ज मालकाची मंजुरी नाही. अधिकृत प्रमाणपत्रासाठी मालकाची पडताळणी आवश्यक आहे.</p><button type="button" class="farmer-action" id="farmerAdvancePdf">अर्ज PDF / प्रिंट</button></section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="messages" hidden>
         <section class="farmer-section"><h2>फोनवर सूचना</h2><p id="farmerPushStatus" class="farmer-helper">दूध नोंदीच्या सूचना सुरू करा.</p><button type="button" id="farmerEnablePush" class="farmer-action">सूचना सुरू करा</button></section>
         <section class="farmer-section"><div class="farmer-section-head"><h2>संदेश व दूध सूचना</h2><button class="farmer-inline-link" id="farmerRefreshInbox" type="button">↻ तपासा</button></div>
           <p id="farmerInboxError" class="farmer-notice error" hidden></p>
           <div id="farmerMessagesList" hidden></div><div id="farmerNoticesList">${noticeMarkup(state.notifications,state.broadcasts)}</div></section>
       </section>
       <section class="farmer-tab-panel" data-farmer-panel="profile" hidden>
         <section class="farmer-section"><h2>माझी माहिती</h2><dl class="farmer-profile-grid">
           <div><dt>नाव</dt><dd>${esc(p.name||'—')}</dd></div><div><dt>रोल क्रमांक</dt><dd>${esc(p.code||'—')}</dd></div>
           <div><dt>दुधाचा प्रकार</dt><dd>${esc(category)}</dd></div>
           <div><dt>अनामत / लिटर</dt><dd>${currency(p.bachat_per_litre||0)}</dd></div>
           <div><dt>शेतकरी ID</dt><dd>${esc(p.government_farmer_id||'नोंद नाही')}</dd></div>
           <div><dt>गाय ID</dt><dd>${p.cow_ids?.length?esc(p.cow_ids.join(', ')):'नोंद नाही'}</dd></div>
           <div><dt>पडताळणी</dt><dd>${p.verified?'✓ पूर्ण':'बाकी'}</dd></div>
           </dl><p class="farmer-helper">माहिती चुकीची असल्यास डेअरी मालकाशी संपर्क साधा.</p></section>
         <section class="farmer-section"><h2>मदत आणि खाते</h2><p class="farmer-helper">या मोबाईलवर खाते चालू राहील. सामायिक मोबाईलवर वापरून झाल्यावर लॉगआउट करा.</p>
           <button id="farmerLogout" class="farmer-logout" type="button">या फोनमधून लॉगआउट</button></section>
       </section>
       </main><nav class="farmer-bottom-nav" aria-label="शेतकरी मेनू" role="tablist">
       ${[['home','⌂','मुख्य'],['records','≡','नोंदी व बिल'],['account','₹','माझे खाते']].map(([id,icon,label])=>
         `<button data-farmer-tab="${id}" type="button" role="tab" aria-selected="false"><span aria-hidden="true">${icon}</span><small>${label}</small></button>`).join('')}
       </nav></div>`;
    updateUnreadBadge();
    if(!demo && !pushRegistrationAttempted && 'Notification' in window && Notification.permission==='granted'){pushRegistrationAttempted=true;void initFarmerPush()}
    function switchTab(next){
      state.farmerTab=next;
      root.querySelectorAll('[data-farmer-panel]').forEach(node=>{node.hidden=node.dataset.farmerPanel!==next});
      root.querySelectorAll('[data-farmer-tab]').forEach(node=>{const active=node.dataset.farmerTab===next;node.classList.toggle('active',active);node.setAttribute('aria-selected',String(active))});
      if(next==='messages' && !demo && (!state.farmerInboxLoaded || Date.now()-lastInboxCheck>300_000)){
        lastInboxCheck=Date.now();void refreshFarmerInbox();
      }
      updateUnreadBadge();window.scrollTo?.(0,0);
    }
    root.querySelectorAll('[data-farmer-tab]').forEach(el=>el.onclick=()=>switchTab(el.dataset.farmerTab));
    root.querySelectorAll('[data-go-tab]').forEach(el=>el.onclick=()=>switchTab(el.dataset.goTab));
    root.querySelector('#farmerBell').onclick=()=>{
      switchTab('messages');
      // This is a user gesture; browsers do not allow silent compulsory permission.
      if(!demo&&'Notification' in window&&Notification.permission==='default'&&!sessionStorage.getItem('dairyai-fcm-asked')){
        sessionStorage.setItem('dairyai-fcm-asked','1');
        void Notification.requestPermission().then(permission=>{if(permission==='granted')void initFarmerPush();
          else{const status=document.getElementById('farmerPushStatus');if(status)status.textContent='फोनच्या सेटिंगमध्ये सूचना परवानगी दिल्यास push मिळेल. अ‍ॅपमधील संदेश कायम दिसतील.';}});
      }
    };
    root.querySelector('#farmerUnreadAction').onclick=()=>switchTab('messages');
    root.querySelector('#farmerEnablePush')?.addEventListener('click',async()=>{if('Notification' in window){const permission=await Notification.requestPermission();if(permission==='granted')void initFarmerPush();else document.getElementById('farmerPushStatus').textContent='सूचना परवानगी दिलेली नाही.'}});
    root.querySelector('#farmerRefresh').onclick=()=>{if(!demo)void loadRole()};
    const refresh=root.querySelector('#farmerRefreshInbox');if(refresh)refresh.onclick=()=>{lastInboxCheck=Date.now();void refreshFarmerInbox()};
    const filter=root.querySelector('#farmerDateForm');if(filter)filter.onsubmit=async e=>{
      e.preventDefault();const start=root.querySelector('#start').value,end=root.querySelector('#end').value;
      if(!start||!end||end<start||((new Date(end)-new Date(start))/86400000)>34){
        state.error='कृपया योग्य तारीख निवडा (कमाल ३५ दिवस).';farmerPage();return;}
      state.start=start;state.end=end;state.farmerTab='records';state.error='';await loadRole();
    };
    root.querySelector('#farmerBillsPdf')?.addEventListener('click',farmerBillsPrint);
    root.querySelector('#farmerAdvancePdf')?.addEventListener('click',farmerAdvancePrint);
    root.querySelector('#farmerNoticesList')?.addEventListener('click',e=>{const b=e.target.closest('[data-message-uid]');if(b)void openNoticeEntry(b.dataset.messageUid)});
    const print=root.querySelector('#printStatement');if(print)print.onclick=printStatement;
    const logout=root.querySelector('#farmerLogout');if(logout)logout.onclick=async()=>{
      if(!demo)await fetch('/api/v3/onboarding/session/logout',{method:'POST',credentials:'same-origin'}).catch(()=>{});
      state.token=null;sessionStorage.removeItem('dairyai-v3-token');state.farmerInboxLoaded=false;loginPage();
    };
    const install=root.querySelector('#farmerInstall');if(install)install.onclick=async()=>{
      if(farmerInstallPrompt){const prompt=farmerInstallPrompt;farmerInstallPrompt=null;await prompt.prompt();return;}
      const help=root.querySelector('#farmerInstallHelp');if(!help)return;
      help.hidden=false;
      help.textContent=!window.isSecureContext
        ? 'हा स्थानिक HTTP पत्ता आहे. अ‍ॅप म्हणून जोडण्यासाठी HTTPS लिंक वापरा. तोपर्यंत Chrome/Safari मध्ये हिशोब पाहता येईल.'
        : /iPhone|iPad|iPod/i.test(navigator.userAgent)
          ? 'iPhone: Safari मध्ये उघडा → Share (↑) → Add to Home Screen. WhatsApp मधील ब्राउझरऐवजी Safari वापरा.'
          : 'Chrome मध्ये उघडा → मेनू (⋮) → Install app / Add to Home screen. WhatsApp मधील ब्राउझरऐवजी Chrome वापरा.';
    };
    const dismiss=root.querySelector('#farmerDismissInstall');if(dismiss)dismiss.onclick=()=>{
      localStorage.setItem('dairyai-farmer-install-dismissed','1');root.querySelector('.farmer-install')?.remove();
    };
    switchTab(state.farmerTab);
  }
  function showError(error){state.error=String(error.message||error);state.message='';if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else farmerPage()}
  function farmerOtpLogin(){
    root.innerHTML=`<div class="panel login"><div class="logo"><i>◒</i><span>माझी डेअरी</span></div>
       <h2>तुमचा दूध हिशोब</h2><p class="sub">मोबाईल नंबर टाका. ईमेल किंवा पासवर्ड लागत नाही.</p>
       <p class="sub">नवीन खाते असेल तर डेअरीकडून आलेली संपूर्ण WhatsApp आमंत्रण लिंक उघडा. फक्त या लॉगिन पानावर आल्यास आमंत्रण सुरू होत नाही.</p>
       <form id="mobileLogin"><div class="field"><label>मोबाईल नंबर</label><input name="phone" type="tel" pattern="[6-9][0-9]{9}" maxlength="10" autocomplete="tel" inputmode="numeric" required></div>
       <details class="field"><summary>अनेक डेअरी असल्यास डेअरी कोड टाका</summary><input name="dairy_code" type="text" maxlength="40" placeholder="डेअरी कोड (ऐच्छिक)"></details>
       <button class="primary" type="submit">कोड पाठवा →</button></form>
       <form id="mobileCode" hidden><div class="field"><label>६ अंकी OTP कोड</label><input name="code" type="text" pattern="[0-9]{6}" maxlength="6" autocomplete="one-time-code" inputmode="numeric" required></div>
       <button class="primary" type="submit">माझा हिशोब पाहा →</button></form><p id="otpError" class="sub" role="status"></p></div>`;
    let challenge=null;
    const error=msg=>{root.querySelector('#otpError').textContent=msg};
    root.querySelector('#mobileLogin').onsubmit=async e=>{
      e.preventDefault();const btn=e.target.querySelector('button');btn.disabled=true;
      try{const r=await fetch('/api/v3/onboarding/otp/start',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({phone:e.target.elements.phone.value,dairy_code:e.target.elements.dairy_code.value||null})});
        const data=await r.json();if(!r.ok)throw Error(data.detail||'मोबाईल तपासा');
        challenge=data.challenge_id;root.querySelector('#mobileLogin').hidden=true;root.querySelector('#mobileCode').hidden=false;
        error(data.dev_otp?'Development OTP: '+data.dev_otp:'कोड पाठवला आहे. कोड टाका.');
      }catch(ex){error(ex.message)}finally{btn.disabled=false}
    };
    root.querySelector('#mobileCode').onsubmit=async e=>{
      e.preventDefault();const btn=e.target.querySelector('button');btn.disabled=true;
      try{const r=await fetch('/api/v3/onboarding/otp/verify',{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({challenge_id:challenge,code:e.target.elements.code.value})});
        const data=await r.json();if(!r.ok)throw Error(data.detail||'कोड चुकीचा आहे');
        state.token=data.access_token;sessionStorage.setItem('dairyai-v3-token',state.token);await loadRole();
      }catch(ex){error(ex.message)}finally{btn.disabled=false}
    };
  }
  function loginPage(){if(role==='farmer'&&!demo){
    root.innerHTML='<div class="panel login"><h2>माझी डेअरी</h2><p>खाते तपासत आहे…</p></div>';
    fetch('/api/v3/onboarding/login-mode',{cache:'no-store'}).then(async response=>{
      if(!response.ok)throw Error('लॉगिन प्रकार तपासता आला नाही');return response.json();
    }).then(config=>{
      if(state.token)return;
      if(config.mode!=='invite'){farmerOtpLogin();return;}
      root.innerHTML=`<div class="panel login"><div class="logo"><i>◒</i><span>माझी डेअरी</span></div>
        <h2>तुमचा दूध हिशोब</h2>
        <p class="sub">OTP किंवा पासवर्ड टाकायची गरज नाही.</p>
        <p>तुमच्या डेअरीकडून मिळालेली खासगी WhatsApp निमंत्रण लिंक उघडा आणि “खाते सुरू करा” दाबा.</p>
        <p class="sub">लिंक आधी वापरली, हरवली किंवा नवीन फोन घेतला असल्यास डेअरी व्यवस्थापकाकडून नवीन निमंत्रण मागा.</p>
        <p class="sub">आवृत्ती: authlog-v2</p></div>`;
    }).catch(()=>{if(!state.token)root.innerHTML='<div class="panel login"><h2>कनेक्शन उपलब्ध नाही</h2><p>डेअरीची लॉगिन माहिती उघडता आली नाही. इंटरनेट चालू असल्यावर पान पुन्हा उघडा.</p></div>';});
    return;}root.innerHTML=`<div class="panel login"><div class="logo"><i>◒</i><span>DairyAI</span></div><h2 style="margin-top:32px">${role==='collector'?'Collector':role==='owner'?'Dairy owner / Tester':'Farmer'} login</h2><p class="sub">Use a pilot account created by the dairy owner.</p>${state.error?`<div class="alert error">${esc(state.error)}</div>`:""}<form id="login"><div class="field"><label>Email</label><input name="identifier" required type="email" autocomplete="username"></div><div class="field"><label>Password</label><input name="password" required type="password" autocomplete="current-password"></div><button type="submit" class="primary">Sign in</button><div class="alert error" id="login-error" hidden></div></form><div class="sep"></div><a class="link" href="${role}.html?demo=1">Preview sample interface →</a></div>`;
    root.querySelector('#login').onsubmit=async e=>{
      e.preventDefault();const data=Object.fromEntries(new FormData(e.target));try{
        const resp=await fetch('/api/auth/login',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data)});
        const val=await resp.json();if(!resp.ok)throw new Error(typeof val.detail==='string'?val.detail:'Login failed');
        state.token=val.access_token;sessionStorage.setItem('dairyai-v3-token',state.token);
        await loadRole();
      }catch(err){const el=root.querySelector('#login-error');el.hidden=false;el.textContent=err.message}
    };
  }
  async function loadRole(){
    if(demo){state.session={role:role.toUpperCase()};state.farmers=sampleFarmers;state.rows=role==='farmer'?sampleRows.filter(r=>r.farmer_id===105):sampleRows;state.pending=sampleRows.filter(r=>r.status==='RECEIVED');state.pendingCursor=null;state.daySummary={litres:'24.450',confirmed_amount:'327.25',pending_quality:2};state.farmerId=105;state.notifications=demoNotes;state.profile={name:'सुनिता पाटील',code:'105',milk_category:'COW1',bachat_per_litre:'1.00',government_farmer_id:'MH-SAMPLE-105',cow_ids:['COW-SAMPLE-01'],verified:true};state.summary={litres:'23.700',milk_earnings:'908.85'};state.finance={available:false,advance_rates:[]};
    } else {
      if(!state.token && role==='farmer'){
        try{const r=await fetch('/api/v3/onboarding/session/refresh',{method:'POST',credentials:'same-origin',cache:'no-store'});
          if(r.ok){const data=await r.json();state.token=data.access_token;sessionStorage.setItem('dairyai-v3-token',state.token)}
        }catch(_ignored){} // Offline or expired session: show a real sign-in form.
      }
      if(!state.token){loginPage();return}
      try{
        try{state.session=await api('/api/v3/me')}
        catch(err){
          if(role!=='farmer')throw err;
          const r=await fetch('/api/v3/onboarding/session/refresh',{method:'POST',credentials:'same-origin',cache:'no-store'});
          if(!r.ok){state.token=null;sessionStorage.removeItem('dairyai-v3-token');loginPage();return}
          const data=await r.json();state.token=data.access_token;sessionStorage.setItem('dairyai-v3-token',state.token);
          state.session=await api('/api/v3/me');
        }
        const allowed=role==='collector'?['COLLECTOR','OWNER','MANAGER']:role==='owner'?['OWNER','MANAGER','TESTER']:['FARMER'];
        if(!allowed.includes(state.session.role))throw new Error(`Your ${state.session.role} account cannot open the ${role} interface`);
        if(role!=='farmer'){
          const farmers=await api('/api/v3/farmers?limit=50');state.farmers=farmers.farmers;
          state.farmerId=state.farmerId||state.farmers[0]?.id;
        }else state.farmerId=state.session.farmer_id;
        if(role==='collector')state.rows=state.farmerId?(await api(`/api/v3/recent/${state.farmerId}?days=3`)).rows:[];
        else if(role==='owner'){
          const date=dateOffset(0);
          const [summary,pending,recent]=await Promise.all([
            api(`/api/v3/day-summary?collection_date=${date}`),
            api(`/api/v3/quality/pending?collection_date=${date}&limit=40`),
            api(`/api/v3/collections?start=${date}&end=${date}&limit=40`),
          ]);
          state.daySummary=summary;state.pending=pending.rows;state.pendingCursor=pending.next_cursor;
          state.rows=recent.rows;
        }
        else{
          const qs=`start=${state.start}&end=${state.end}`;
          const [collections,summary,profile,finance]=await Promise.all([
            api('/api/v3/collections?'+qs+'&limit=500'),
            api('/api/v3/farmer/summary?'+qs),
            api('/api/v3/farmer/profile-summary'),
            api('/api/v2/finance/farmer-self/term?'+qs).catch(()=>({available:false,advance_rates:[]}))
          ]);
          state.rows=collections.rows;state.summary=summary;state.profile=profile;state.finance=finance;
          // Inbox is lazy loaded when its tab is opened, not on every visit.
        }
        state.error='';
      }catch(err){
        if(String(err.message||err).includes('cannot open')){
          state.token=null;sessionStorage.removeItem('dairyai-v3-token');
          state.error=String(err.message||err);loginPage();return;
        }
        showError(err);return
      }
    }
    if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else {farmerPage();if(!demo)void refreshFarmerInbox();}
  }
  loadRole();
})();
