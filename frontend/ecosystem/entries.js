/* Three role-specific preview apps sharing the real /api/v3 backend.
   Add ?demo=1 for fictional layouts without credentials. No fake success in live mode. */
(() => {
  'use strict';
  const role = document.body.dataset.view;
  const demo = new URLSearchParams(location.search).get('demo') === '1' || document.body.dataset.demo === '1';
  const uuid=()=>{if(globalThis.crypto&&typeof crypto.randomUUID==='function')return crypto.randomUUID();const bytes=new Uint8Array(16);if(globalThis.crypto&&typeof crypto.getRandomValues==='function')crypto.getRandomValues(bytes);else for(let i=0;i<bytes.length;i++)bytes[i]=Math.floor(Math.random()*256);return Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('')};
  const state = { session: null, token: demo ? null : sessionStorage.getItem('dairyai-v3-token'), shift:'morning',
    farmerId:null, rows:[], pending:[], pendingCursor:null, daySummary:null, farmers:[], notifications:[], start:dateOffset(-9),end:dateOffset(0),profile:null,error:'',message:'' };
  const root = document.getElementById('app');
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
    if(!r.ok)throw new Error(typeof out.detail==='string'?out.detail:JSON.stringify(out.detail||r.status));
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
        client_request_id:uuid(),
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
  function farmerPage(){
    const myRows=state.rows;
    const litre=myRows.reduce((s,r)=>s+Number(r.litres),0), earnings=myRows.reduce((s,r)=>s+Number(r.amount||0),0);
    const sum=state.summary||{litres:String(litre),milk_earnings:earnings};const profile=state.profile||{};const category=({COW1:'गाय 1',COW2:'गाय 2',BUFFALO:'म्हैस'})[profile.milk_category]||'—';
    const markup=`<section class="headline"><div class="row"><strong>माझे दूध · चालू कालावधी</strong><span class="pill">${demo?'Sample farmer':'Private account'}</span></div><div class="metric">${currency(sum.milk_earnings)}</div><p>तपासणी पूर्ण झालेल्या दूध नोंदींची कमाई</p><div class="hero-grid" style="margin-top:20px"><div class="hero-tile"><div style="font-size:12px;opacity:.8">एकूण दूध</div><div style="font-size:20px;font-weight:800">${Number(sum.litres||0).toFixed(2)} L</div></div><div class="hero-tile"><div style="font-size:12px;opacity:.8">नोंदी</div><div style="font-size:20px;font-weight:800">${myRows.length}</div></div></div></section><div class="farmer-identity"><div><div class="small">शेतकरी · रोल ${esc(profile.code||'—')} ${profile.verified?'✓ पडताळलेले':'· पडताळणी बाकी'}</div><strong>${esc(profile.name||'माझी माहिती')}</strong></div><div class="farmer-chip">${esc(category)} · बचत ₹${esc(profile.bachat_per_litre||'0')}/लि.</div></div><div class="farmer-facts"><span>शासकीय Farmer ID: <strong>${esc(profile.government_farmer_id||'नोंद उपलब्ध नाही')}</strong></span><span>Cow ID: <strong>${profile.cow_ids?.length?esc(profile.cow_ids.join(', ')):'नोंद उपलब्ध नाही'}</strong></span></div><div class="layout"><section class="panel"><h2>माझ्या दूध नोंदी</h2><p class="sub">सकाळ / संध्याकाळ · FAT / SNF · कमाई</p><div class="datebar"><input id="start" type="date" value="${esc(state.start)}"><input id="end" type="date" value="${esc(state.end)}"><button class="ghost" id="filter">पाहा</button></div><div class="sep"></div>${myRows.map(r=>`<div class="entry"><div class="row"><div><strong>${r.shift==='morning'?'☀ सकाळ':'☾ संध्याकाळ'} · ${esc(r.collection_date)}</strong><div class="small">${esc(r.litres)} L${r.fat!==null?' · FAT '+esc(r.fat)+' · SNF '+esc(r.snf):''}</div></div><div style="text-align:right"><strong>${r.amount!==null?currency(r.amount):'तपासणी बाकी'}</strong><div class="small">${r.status==='RECEIVED'?'Pending quality':'Confirmed'}</div></div></div></div>`).join('')||'<p class="small">नोंदी उपलब्ध नाहीत.</p>'}<div class="sep"></div><div class="row"><span class="small">माझा कालावधी अहवाल</span><button class="ghost" id="printStatement">प्रिंट / PDF</button></div><p class="tiny">हा दूध कमाईचा अहवाल आहे. १० दिवसांचे अधिकृत अंतिम बिल व कपाती यात समाविष्ट नाहीत.</p></section><section class="panel"><div class="row"><h2>नवीन सूचना</h2><span class="pill">${state.notifications.length}</span></div><p class="sub">दूध मिळाले · FAT/SNF तपासले · कमाई</p>${state.notifications.map(n=>`<div class="notify"><div class="notify-icon">${n.kind==='MILK_COLLECTED'?'◔':'✓'}</div><div><strong>${esc(n.title)}</strong><p>${esc(n.message)}</p></div></div>`).join('')||'<p class="small">नवीन सूचना नाहीत.</p>'}</section></div>`;
    root.innerHTML=shell('Farmer Account','माझे दूध आणि कमाई',markup);
    root.querySelector('#filter').onclick=async()=>{state.start=root.querySelector('#start').value;state.end=root.querySelector('#end').value;await loadRole()};root.querySelector('#printStatement').onclick=printStatement;
  }
  function showError(error){state.error=String(error.message||error);state.message='';if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else farmerPage()}
  function loginPage(){root.innerHTML=`<div class="panel login"><div class="logo"><i>◒</i><span>DairyAI</span></div><h2 style="margin-top:32px">${role==='collector'?'Collector':role==='owner'?'Dairy owner / Tester':'Farmer'} login</h2><p class="sub">Use a pilot account created by the dairy owner.</p>${state.error?`<div class="alert error">${esc(state.error)}</div>`:""}<form id="login"><div class="field"><label>Email</label><input name="identifier" required type="email" autocomplete="username"></div><div class="field"><label>Password</label><input name="password" required type="password" autocomplete="current-password"></div><button type="submit" class="primary">Sign in</button><div class="alert error" id="login-error" hidden></div></form><div class="sep"></div><a class="link" href="${role}.html?demo=1">Preview sample interface →</a></div>`;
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
    if(demo){state.session={role:role.toUpperCase()};state.farmers=sampleFarmers;state.rows=role==='farmer'?sampleRows.filter(r=>r.farmer_id===105):sampleRows;state.pending=sampleRows.filter(r=>r.status==='RECEIVED');state.pendingCursor=null;state.daySummary={litres:'24.450',confirmed_amount:'327.25',pending_quality:2};state.farmerId=105;state.notifications=demoNotes;state.profile={name:'सुनिता पाटील',code:'105',milk_category:'COW1',bachat_per_litre:'1.00',government_farmer_id:'MH-SAMPLE-105',cow_ids:['COW-SAMPLE-01'],verified:true};state.summary={litres:'23.700',milk_earnings:'908.85'};
    } else {
      if(!state.token){loginPage();return}
      try{
        state.session=await api('/api/v3/me');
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
          state.rows=(await api('/api/v3/collections?'+qs+'&limit=500')).rows;
          state.summary=await api('/api/v3/farmer/summary?'+qs);
          state.notifications=(await api('/api/v3/notifications')).notifications;state.profile=await api('/api/v3/farmer/profile-summary');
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
    if(role==='collector')collectorPage();else if(role==='owner')ownerPage();else farmerPage();
  }
  loadRole();
})();