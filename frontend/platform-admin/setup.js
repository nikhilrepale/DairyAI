/* Platform-admin only onboarding: never uses dairy membership tokens. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  let current = null, rows = [], offset = 0, total = 0, centers = [], sequence = 0, searchTimeout;
  const endpoint = path => `/api/platform/dairies/${current}/setup${path}`;
  async function call(path, method='GET', data, asForm=false) {
    const token = sessionStorage.getItem('dairyai-platform-token');
    if(!token) throw Error('प्रशासक लॉगिन आवश्यक');
    const response = await fetch(endpoint(path), {method,cache:'no-store',
      headers:{Authorization:`Bearer ${token}`,...(data && !asForm?{'Content-Type':'application/json'}:{})},
      body:data?(asForm?data:JSON.stringify(data)):undefined});
    const value = await response.json().catch(()=>({}));
    if(!response.ok){const rid=response.headers.get('x-request-id');throw Error((typeof value.detail==='string'?value.detail:'विनंती अयशस्वी')+(rid?' · Ref '+rid:''));}
    return value;
  }
  function notice(msg, bad=false) {
    const n = $('setupNotice'); if(!n)return;
    n.textContent = msg; n.hidden = false; n.className = bad?'bad':'good';
  }
  function normalizePhone(phone) {
    const digits = String(phone||'').replace(/\D/g,'');
    const local = digits.length===12 && digits.startsWith('91') ? digits.slice(2) : digits;
    if(!/^[6-9]\d{9}$/.test(local))throw Error('शेतकऱ्याचा १० अंकी मोबाईल नंबर तपासा');
    return '91'+local;
  }
  // Sending through a personal/business WhatsApp account requires an explicit
  // click in a logged-in WhatsApp client. A wa.me URL does NOT send automatically.
  // A browser also cannot open localhost URLs on a farmer's remote phone.
  function whatsappComposer(f, body, localOnly=false, lanOnly=false) {
    const host=$('setupShare');
    if(!host)return;
    host.replaceChildren();host.hidden=false;
    const heading=document.createElement('h3');heading.textContent=`${f.code} · ${f.name} — WhatsApp`;
    const info=document.createElement('p');info.className='hint';
    info.textContent=localOnly
      ? 'localhost लिंक फोनवर चालणार नाही. स्थानिक चाचणीसाठी PUBLIC_APP_BASE_URL मध्ये तुमचा Wi-Fi IP द्या किंवा HTTPS डिप्लॉय करा.'
      : lanOnly
        ? 'स्थानिक चाचणी: फोन आणि संगणक एकाच Wi-Fi वर असणे आवश्यक आहे. फक्त farmer.html नव्हे तर पूर्ण /onboarding/join.html?invite=… लिंक उघडा. आधी संगणकावर खाते सक्रिय केले असल्यास नवीन लिंक तयार करा. WhatsApp मध्ये Send स्वतः दाबा.'
        : 'आपल्या WhatsApp Web / WhatsApp अ‍ॅपमध्ये लॉगिन करा. संदेश तयार होईल; तो पाठवण्यासाठी Send तुम्हाला दाबावा लागेल.';
    const textarea=document.createElement('textarea');textarea.rows=5;textarea.readOnly=true;textarea.style.width='100%';
    textarea.value=body;textarea.setAttribute('aria-label','WhatsApp निमंत्रण संदेश');
    const actions=document.createElement('div');actions.className='setupActions';
    actions.append(button('संदेश कॉपी','secondary',()=>{
      // Clipboard interaction occurs on an actual user click, not after async API calls.
      if(navigator.clipboard?.writeText)navigator.clipboard.writeText(textarea.value).then(()=>notice('संदेश कॉपी केला.')).catch(()=>{
        textarea.focus();textarea.select();notice('कॉपीसाठी मजकूर निवडला आहे. Ctrl+C दाबा.');
      });
      else{textarea.focus();textarea.select();notice('कॉपीसाठी मजकूर निवडला आहे. Ctrl+C दाबा.');}
    }));
    if(!localOnly){
      const number=normalizePhone(f.whatsapp_phone||f.phone);
      const link=document.createElement('a');link.className='setupWhatsappLink';link.target='_blank';link.rel='noopener noreferrer';
      link.href=`https://wa.me/${number}?text=${encodeURIComponent(body)}`;
      link.textContent='WhatsApp मध्ये उघडा ↗';
      actions.append(link);
    }
    const close=button('बंद करा','secondary',()=>{host.hidden=true;host.replaceChildren();});
    actions.append(close);host.append(heading,info,textarea,actions);
    host.scrollIntoView({block:'nearest',behavior:'smooth'});
  }
  function openMessage(f) {
    try {
      normalizePhone(f.whatsapp_phone||f.phone);
      const body=$('setupMessage').value.trim();
      if(!body||body.length>1000)throw Error('१ ते १००० अक्षरांचा संदेश लिहा');
      whatsappComposer(f,`नमस्कार ${f.name},\n${body}`);
    } catch(err){notice(err.message,true)}
  }
  async function invite(f) {
    try {
      normalizePhone(f.phone); // Farmer identity maps to the registered number; admins verify WhatsApp recipient.
      normalizePhone(f.whatsapp_phone||f.phone);
      const result=await call(`/farmers/${f.id}/invite`,'POST');
      const message=`नमस्कार ${f.name},\nDairyAI अ‍ॅपवर खाते सुरू करण्यासाठी ही लिंक उघडा:\n${result.url}\nही लिंक ${result.expires_in_hours} तास वैध आहे आणि एकदाच वापरता येते.\nWhatsApp मधील लिंक Chrome/Safari ब्राउझरमध्ये उघडा. अ‍ॅपमध्ये 'अ‍ॅप जोडा' हा पर्याय दिसेल.\n${result.magic_link_activation?'कोड/OTP लागत नाही. ही खासगी लिंक इतरांना फॉरवर्ड करू नका.':result.local_link_activation?'फक्त स्थानिक चाचणी — मोबाईल आणि संगणक एकाच Wi-Fi वर असणे आवश्यक. लिंक दुसऱ्याला पाठवू नका.':'सर्व्हरवर PUBLIC_APP_BASE_URL HTTPS आणि FARMER_MAGIC_LINK_ENABLED=1 तपासा. OTP हा पर्याय नाही.'}`;
      whatsappComposer(f,message,Boolean(result.local_only),Boolean(result.lan_only));
      if(result.local_only)notice('localhost लिंक फोनवर चालणार नाही. स्थानिक चाचणीसाठी LAN IP वापरा; त्यानंतर नवीन निमंत्रण तयार करा.',true);
      else notice('निमंत्रण तयार आहे. आपल्या WhatsApp मधून संदेश पाठवा; आपोआप पाठवलेला नाही.');
    }catch(err){notice(err.message,true)}
  }
  async function revoke(f) {
    if(!confirm(`${f.name} यांना पाठवलेल्या सर्व न वापरलेल्या लिंक रद्द करायच्या?`))return;
    try{const out=await call(`/farmers/${f.id}/revoke`,'POST');notice(`${out.revoked} लिंक रद्द झाल्या.`)}catch(err){notice(err.message,true)}
  }
  async function status(f) {
    if(!confirm(f.active?`${f.name} यांचे अ‍ॅप खाते बंद करायचे? दूध/हिशोब इतिहास सुरक्षित राहील.`:`${f.name} यांचे खाते सुरू करायचे? नवीन लिंक आवश्यक आहे.`))return;
    try{await call(`/farmers/${f.id}/status`,'PUT',{active:!f.active});notice('खात्याची स्थिती बदलली.');await load()}catch(err){notice(err.message,true)}
  }
  async function edit(f) {
    const name=prompt('शेतकऱ्याचे नाव',f.name);if(name===null)return;
    const phone=prompt('नोंदणीकृत मोबाईल (१० अंक)',f.phone);if(phone===null)return;
    const village=prompt('गाव',f.village||'');if(village===null)return;
    const whatsapp_phone=prompt('WhatsApp फोन (रिकामे = नोंदणीकृत नंबर)',f.whatsapp_phone||'');if(whatsapp_phone===null)return;
    if(!/^[6-9]\d{9}$/.test(phone.trim())){notice('मोबाईल नंबर चुकीचा',true);return}
    if(whatsapp_phone.trim()&&!/^[6-9]\d{9}$/.test(whatsapp_phone.trim())){notice('WhatsApp नंबर चुकीचा',true);return}
    try{await call(`/farmers/${f.id}`,'PUT',{name:name.trim(),phone:phone.trim(),whatsapp_phone:whatsapp_phone.trim()||null,village:village.trim()});notice('शेतकरी माहिती बदलली. नंबर बदलल्यास आधीची सत्रे रद्द होतील.');await load()}catch(err){notice(err.message,true)}
  }
  function button(label,cls,action) {
    const b=document.createElement('button');b.type='button';b.textContent=label;
    b.className=cls;b.addEventListener('click',action);return b;
  }
  async function load() {
    const id=current, seq=++sequence;
    try {
      const q=encodeURIComponent($('setupSearch').value.trim());
      const data=await call(`/farmers?limit=30&offset=${offset}&q=${q}`);
      if(id!==current||seq!==sequence)return;
      rows=data.farmers;total=data.total;
      $('setupCount').textContent=`${total} शेतकरी`;
      $('setupPrev').disabled=offset===0;$('setupNext').disabled=offset+rows.length>=total;
      const body=$('setupRows');body.replaceChildren();
      if(!rows.length){body.textContent='शेतकरी नाहीत';return}
      rows.forEach(f=>{
        const div=document.createElement('div');div.className='setupFarmer';
        const title=document.createElement('div');title.className='setupDetails';
        const strong=document.createElement('strong');strong.textContent=`${f.code} · ${f.name}`;
        const small=document.createElement('small');small.textContent=`${f.phone||'फोन नाही'} · ${f.village||''} · ${f.active?'सक्रिय':'बंद'}`;
        title.append(strong,small);div.append(title);
        const buttons=document.createElement('div');buttons.className='setupActions';
        if(f.active){
          if(f.phone)buttons.append(button('WhatsApp लिंक','',()=>invite(f)),button('संदेश','secondary',()=>openMessage(f)));
          buttons.append(
            button('संपादन','secondary',()=>edit(f)),button('लिंक रद्द','secondary',()=>revoke(f)),
            button('बंद करा','secondary',()=>status(f)));
        }else buttons.append(button('सुरू करा','secondary',()=>status(f)));
        div.append(buttons);body.append(div);
      });
    }catch(err){notice(err.message,true)}
  }
  async function loadCollectors(){
    if(!current || !$('setupCollectorList'))return;
    try{const data=await call('/collectors');
      $('setupCollectorList').replaceChildren();
      const items=data.collectors||[];
      if(!items.length){$('setupCollectorList').textContent='संकलक नाहीत';return}
      for(const item of items){const line=document.createElement('div');line.textContent=`${item.name} · ${item.phone} · ${item.center_name} `;
        line.append(button('पासवर्ड बदला','secondary',async ()=>{
          const password=prompt(`${item.name}: नवीन पासवर्ड (किमान ८, अक्षर + अंक)`);
          if(password===null)return;
          try{await call(`/collectors/${item.id}/password`,'PUT',{password});notice('पासवर्ड बदलला. संकलकाला नवीन पासवर्ड द्या.')}
          catch(err){notice(err.message,true)}
        }));$('setupCollectorList').append(line)}
    }catch(err){notice(err.message,true)}
  }

  // Workbook migration remains platform-admin only. Keep edits in this form's
  // memory (not localStorage), validate the exact selections, then commit.
  function workbookCentreName(destination,centres){
    return destination?.id?centres.find(c=>Number(c.id)===Number(destination.id))?.name||'':destination?.name||'';
  }
  function updateWorkbookInheritedCentres(host,source,name){
    for(const row of host.querySelectorAll('[data-import-row]')){
      if(row.dataset.sourceCenter!==source)continue;
      const select=row.querySelector('[data-import-row-center]');
      // Keep value="default" (not a copied ID): subsequent group changes are inherited.
      const inherited=[...select.options].find(o=>o.value==='default');
      if(inherited)inherited.textContent=name||'वर केंद्र निवडा';
      if(select.value==='default'){const status=row.querySelector('[data-import-row-status]');if(status&&row.dataset.importStatus!=='skip_blank')status.textContent='पुन्हा तपासा';}
    }
  }
  function workbookCanCommit(preview,reviewed,busy,completed){
    const c=preview?.counts||{};
    return !busy&&!completed&&!!preview&&!preview.already_imported&&!c.blocked&&!c.unmapped&&((c.ready||0)+(c.bank_update||0))>0&&reviewed;
  }
  function bindWorkbookImport(){
    const form=$('setupWorkbook'),host=$('workbookReview'),status=$('workbookStatus');
    if(!form||!host||!status)return;
    const dairy=current,field=name=>form.elements.namedItem(name),file=field('file');
    let preview=null,busy=false,edits=Object.create(null),mapping=Object.create(null),rowCenters=Object.create(null),tab='issues',completed=false;
    const validateButton=$('workbookValidate'),commitButton=$('workbookCommit'),previewButton=$('workbookPreview');
    const setStatus=(message,bad=false)=>{status.textContent=message;status.className=bad?'bad':'hint';};
    const clear=()=>{preview=null;edits=Object.create(null);mapping=Object.create(null);rowCenters=Object.create(null);tab='issues';completed=false;host.replaceChildren();field('confirm_review').checked=false;};
    const mapValue=(select,input)=>select.value==='new'?(input.value.trim()?{name:input.value.trim()}:null):select.value&&select.value!=='default'?{id:Number(select.value)}:null;
    function collect(){
      host.querySelectorAll('[data-import-center]').forEach(select=>{
        const code=select.dataset.importCenter,v=mapValue(select,select.parentElement.querySelector('input'));
        if(v)mapping[code]=v;else delete mapping[code];
      });
      host.querySelectorAll('[data-import-row-center]').forEach(select=>{
        const code=select.dataset.importRowCenter,v=mapValue(select,select.parentElement.querySelector('input'));
        if(v)rowCenters[code]=v;else delete rowCenters[code];
      });
      host.querySelectorAll('[data-import-line]').forEach(input=>{
        const key=input.dataset.importLine;
        if(input.value.trim()!==input.dataset.original||Object.hasOwn(edits,key))edits[key]=input.value.trim();
      });
    }
    function invalidate(){
      preview=null;completed=false;field('confirm_review').checked=false;updateCommit();
      setStatus('बदल जतन झालेले नाहीत · पुन्हा तपासा',true);
    }
    function updateCommit(){
      previewButton.disabled=busy;
      validateButton.disabled=busy||!file.files[0]||completed;
      commitButton.disabled=!workbookCanCommit(preview,field('confirm_review').checked,busy,completed);
    }
    file.onchange=()=>{clear();setStatus('पूर्वावलोकन करा');updateCommit();};
    function showPreview(result){
      const c=result.counts||{},conf=result.conflicts||{},opts=centers.map(center=>`<option value="${Number(center.id)}">${esc(center.name)}</option>`).join('');
      const centreSelect=(attr,key,defaultLabel)=>`<div class="import-choice"><select ${attr}="${esc(key)}"><option value="${defaultLabel?'default':''}">${esc(defaultLabel||'केंद्र निवडा')}</option>${opts}<option value="new">＋ नवीन केंद्र</option></select><input type="text" maxlength="120" placeholder="नवीन केंद्राचे नाव" hidden></div>`;
      const cells=result.centers.map(source=>`<tr><td>${esc(source.code||'केंद्र नसलेल्या नोंदी')}</td><td>${source.count}</td><td>${centreSelect('data-import-center',source.code,'')}</td></tr>`).join('');
      const hasIssue=(r,issue)=>Array.isArray(r.issues)&&r.issues.includes(issue);
      const conflicts=result.rows.filter(r=>hasIssue(r,'roll_conflict')||hasIssue(r,'existing_roll_conflict'));
      const names=result.rows.filter(r=>hasIssue(r,'name'));
      const issues=result.rows.filter(r=>r.status==='blocked'||r.status==='unmapped');
      if(tab!=='all'&&!issues.length)tab='all';
      const translations={'Duplicate roll within destination centre':'एकाच केंद्रात रोल जुळतो','Existing roll belongs to a different farmer':'हा रोल दुसऱ्या शेतकऱ्याचा आहे','Review converted farmer name':'नाव दुरुस्त करा','Farmer name is missing; review identifying details':'नाव भरा','Centre and original roll are required':'मूळ केंद्र / रोल तपासा','Original roll is required':'मूळ रोल तपासा'};
      const rows=result.rows.map(r=>{
        const isConflict=hasIssue(r,'roll_conflict')||hasIssue(r,'existing_roll_conflict'),isName=hasIssue(r,'name'),isIssue=r.status==='blocked'||r.status==='unmapped';
        // Inherited destination is displayed directly in the row selector.
        const defaultName=workbookCentreName(mapping[r.center],centers);
        return `<tr data-import-row data-source-center="${esc(r.center)}" data-import-status="${esc(r.status)}" data-issue="${isIssue?1:0}" data-conflict="${isConflict?1:0}" data-name-issue="${isName?1:0}">
          <td>${esc(r.center||'—')} / ${esc(r.roll)}<small>ओळ ${r.line}</small></td>
          <td><input data-import-line="${r.line}" data-original="${esc(r.name)}" value="${esc(r.name)}" maxlength="120" aria-label="शेतकरी नाव ओळ ${r.line}"></td>
          <td>${centreSelect('data-import-row-center',r.line,defaultName||'वर केंद्र निवडा')}</td>
          <td class="${isIssue?'import-row-error':''}"><span data-import-row-status>${esc(({ready:'तयार',bank_update:'बँक खाते जोडायचे',existing:'आधीच आहे',blocked:'तपासा',unmapped:'केंद्र निवडा',skip_blank:'रिकामे वगळले'})[r.status]||r.status)}</span>
          ${r.errors?.length?'<small>'+esc(r.errors.map(e=>translations[e]||e).join(' · '))+'</small>':''}
          ${r.warnings?.length?'<small>'+esc(r.warnings.filter(w=>w!=='Legacy Marathi; verify spelling').join(' · '))+'</small>':''}</td></tr>`;
      }).join('');
      host.innerHTML=`<p><b>${result.rows.length} नोंदी</b> · ${result.centers.length} Excel केंद्रे</p>
        <div class="import-center-table"><table><thead><tr><th>Excel केंद्र</th><th>नोंदी</th><th>डेअरी केंद्र</th></tr></thead><tbody>${cells}</tbody></table></div>
        ${conf.rows?'<p class="import-conflict-alert">⚠ '+Number(conf.groups)+' रोल क्रमांक जुळतात · '+Number(conf.rows)+' शेतकरी<br><small>केंद्र बदला; मूळ रोल बदलला जाणार नाही.</small></p>':''}
        <p class="hint">${c.ready||0} तयार · ${c.bank_update||0} बँक खाते बाकी · ${c.existing||0} आधी आहेत · ${c.blocked||0} तपासा · ${c.unmapped||0} केंद्र बाकी · ${c.skip_blank||0} वगळले</p>
        <div class="import-tabs" role="group" aria-label="नोंदी फिल्टर">
          <button type="button" class="secondary" data-import-tab="issues">तपासा (${issues.length})</button>
          <button type="button" class="secondary" data-import-tab="conflicts">रोल (${conflicts.length})</button>
          <button type="button" class="secondary" data-import-tab="names">नावे (${names.length})</button>
          <button type="button" class="secondary" data-import-tab="all">सर्व (${result.rows.length})</button></div>
        <div class="import-scroll"><table><thead><tr><th>केंद्र / रोल</th><th>शेतकरी</th><th>डेअरी केंद्र</th><th>स्थिती</th></tr></thead><tbody>${rows}</tbody></table><p class="hint" data-import-empty hidden>तपासण्यासाठी नोंदी नाहीत.</p></div>`;
      const paintTab=()=>{
        let visible=0;
        host.querySelectorAll('[data-import-row]').forEach(row=>{
          const d=row.dataset;row.hidden=!(tab==='all'||(tab==='issues'&&d.issue==='1')||(tab==='conflicts'&&d.conflict==='1')||(tab==='names'&&d.nameIssue==='1'));
          if(!row.hidden)visible++;
        });
        host.querySelector('[data-import-empty]').hidden=visible>0;
        host.querySelectorAll('[data-import-tab]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.importTab===tab)));
      };
      host.querySelectorAll('[data-import-tab]').forEach(b=>b.onclick=()=>{tab=b.dataset.importTab;paintTab();});
      const bindChoice=(select,m,onEdit)=>{
        const input=select.parentElement.querySelector('input');
        if(m?.id)select.value=String(m.id);
        if(m?.name){select.value='new';input.value=m.name;}
        input.hidden=select.value!=='new';
        select.onchange=()=>{input.hidden=select.value!=='new';onEdit();invalidate();};
        input.oninput=()=>{onEdit();invalidate();};
      };
      host.querySelectorAll('[data-import-center]').forEach(select=>{
        const source=select.dataset.importCenter;
        bindChoice(select,mapping[source],()=>{
          const dest=mapValue(select,select.parentElement.querySelector('input'));
          if(dest)mapping[source]=dest;else delete mapping[source];
          // Update only rows in this source group; preserve deliberate per-row overrides.
          updateWorkbookInheritedCentres(host,source,workbookCentreName(dest,centers));
        });
      });
      host.querySelectorAll('[data-import-row-center]').forEach(select=>bindChoice(select,rowCenters[select.dataset.importRowCenter],()=>{}));
      host.querySelectorAll('[data-import-line]').forEach(input=>input.oninput=invalidate);
      paintTab();
      field('confirm_review').checked=false;
    }
    async function send(commit){
      if(busy||completed||current!==dairy||!file.files[0])return;
      if(!form.reportValidity())return;
      collect();
      if(commit&&commitButton.disabled)return;
      // Don't silently discard a partially entered new centre name.
      if([...host.querySelectorAll('.import-choice select')].some(s=>s.value==='new'&&!s.parentElement.querySelector('input').value.trim())){
        setStatus('नवीन केंद्राचे नाव भरा आणि पुन्हा तपासा',true);return;
      }
      const body=new FormData();
      body.append('file',file.files[0]);body.append('mapping',JSON.stringify(mapping));body.append('overrides',JSON.stringify(edits));body.append('row_centers',JSON.stringify(rowCenters));
      body.append('skip_blank',String(field('skip_blank').checked));body.append('milk_category',field('milk_category').value);
      body.append('include_bank',String(field('include_bank').checked));body.append('include_identity',String(field('include_identity').checked));
      body.append('commit',String(commit));body.append('expected_digest',commit?preview.digest:'');
      busy=true;updateCommit();
      const controls=[...form.querySelectorAll('input,select')].filter(c=>!c.disabled);
      controls.forEach(c=>c.disabled=true);
      setStatus(commit?'आयात करत आहे…':'पडताळणी करत आहे…');
      try{
        const result=await call('/farmers/workbook','POST',body,true);
        if(current!==dairy||!form.isConnected)return;
        if(commit){
          completed=true;preview=null;field('confirm_review').checked=false;
          const message=result.already_imported?'ही Excel फाइल आधीच आयात केली आहे. नवीन नोंदी नाहीत.':`${result.imported} शेतकरी जोडले · ${result.existing||0} आधीच आहेत · ${result.bank_updated||0} बँक खाती जोडली · ${result.skipped_blank||0} रिकामे वगळले`;
          host.replaceChildren();setStatus(message);notice(message);
          // A successful commit is not a failure if the subsequent directory refresh fails.
          try{
            const response=await call('/centers');if(current!==dairy)return;
            centers=response.centers;
            for(const id of ['setupCenters','setupCollectorCenters']){
              const select=$(id);if(!select)continue;
              const selected=select.value;
              for(const c of centers)if(![...select.options].some(o=>o.value===String(c.id))){const option=document.createElement('option');option.value=c.id;option.textContent=c.name;select.append(option);}
              select.value=selected;
            }
            offset=0;await load();
          }catch(err){if(current===dairy)notice(message+' · यादी पुन्हा उघडा');}
          return;
        }
        preview=result;showPreview(result);
        const c=result.counts||{};
        setStatus(result.already_imported?'फाइल आधीच आयात केली आहे.':c.blocked||c.unmapped?'दाखवलेल्या नोंदी तपासा आणि पुन्हा तपासा.':(c.ready||c.bank_update)?'पडताळणी पूर्ण · पुष्टी करून आयात करा':'नवीन शेतकरी नाहीत.',!!(c.blocked||c.unmapped));
      }catch(err){
        // Keep edits visible; revalidation is always possible after errors.
        if(current===dairy&&form.isConnected){preview=null;field('confirm_review').checked=false;setStatus(err.message,true);}
      }finally{
        busy=false;if(form.isConnected){controls.forEach(c=>c.disabled=false);updateCommit();}
      }
    }
    for(const name of ['skip_blank','milk_category','include_bank','include_identity'])field(name).onchange=invalidate;
    field('confirm_review').onchange=updateCommit;
    form.onsubmit=e=>{e.preventDefault();void send(false);};
    validateButton.onclick=()=>void send(false);
    commitButton.onclick=()=>void send(true);
    updateCommit();
  }

  async function render(dairyId) {
    current=dairyId;offset=0;sequence++;centers=[];let centersLoaded=false;
    const root=$('platformSetup');if(!root)return;
    root.innerHTML=`<h2>अ‍ॅप्स व शेतकरी ऑनबोर्डिंग</h2>
      <p class="hint">ही सुविधा फक्त प्लॅटफॉर्म प्रशासकासाठी आहे. डेअरी मालकाचा नियमित दूध व हिशोब विभाग बदललेला नाही.</p>
      <nav class="setupLinks" aria-label="डेअरीचे अ‍ॅप दुवे">
       <a href="/">मुख्य अ‍ॅप</a><a href="/ecosystem/owner.html">PC दूध नोंदवही</a>
       <a href="/ecosystem/farmers.html">PC शेतकरी नोंदवही</a><a href="/ecosystem/collector.html">संकलक अ‍ॅप</a>
       <a href="/ecosystem/farmer.html">शेतकरी अ‍ॅप</a></nav>
      <p class="hint">वरील अ‍ॅप्ससाठी त्या भूमिकेचा स्वतंत्र लॉगिन आवश्यक आहे. प्रशासक टोकन त्यांना प्रवेश देत नाही.</p>
      <div id="setupNotice" class="hint" role="status" aria-live="polite" hidden></div>
      <section id="setupShare" class="panel" style="padding:14px; margin:12px 0" hidden></section>
      <section class="panel" style="padding:14px;margin:12px 0">
       <h3>केंद्र आणि संकलक · सोपी नोंदणी</h3>
       <p class="hint">आधी केंद्र तयार करा. मग संकलकाचे नाव, मोबाईल व केंद्र निवडा. शेतकरी वेगळे नेमण्याची गरज नाही.</p>
       <form id="setupCreateCenter" class="setupForm"><input name="name" placeholder="नवीन केंद्राचे नाव" minlength="2" maxlength="120" required><input name="code" placeholder="केंद्र कोड" maxlength="32" required><button type="submit">＋ केंद्र तयार करा</button></form>
       <form id="setupCreateCollector" class="setupForm"><input name="name" minlength="2" maxlength="120" placeholder="संकलकाचे नाव" required><input name="phone" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" placeholder="संकलक मोबाईल" required><input name="password" type="password" minlength="8" maxlength="128" autocomplete="new-password" placeholder="पासवर्ड (८+ अक्षर + अंक)" data-marathi-phonetic="off" required><select name="center_id" id="setupCollectorCenters" required><option value="">केंद्र निवडा</option></select><button type="submit">＋ संकलक जोडा</button></form>
       <div id="setupCollectorList" class="hint">संकलक यादी लोड होत आहे…</div>
       <p class="hint">संकलक मोबाइल, डेअरी कोड आणि पासवर्ड वापरून लॉगिन करेल. त्याने जोडलेला नवीन शेतकरी त्याच्या केंद्राला आपोआप जोडला जातो.</p>
      </section>
      <form id="setupAdd" class="setupForm"><input name="name" required minlength="2" maxlength="120" placeholder="शेतकऱ्याचे नाव" aria-label="शेतकऱ्याचे नाव">
       <input name="phone" required inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" placeholder="नोंदणीकृत मोबाईल" aria-label="नोंदणीकृत मोबाईल">
       <input name="whatsapp_phone" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" placeholder="WhatsApp मोबाईल (वेगळा असल्यास)" aria-label="WhatsApp मोबाईल">
       <input name="village" maxlength="100" placeholder="गाव" aria-label="गाव">
       <select name="center_id" id="setupCenters"><option value="">केंद्र (पर्यायी)</option></select>
       <button type="submit">＋ शेतकरी जोडा</button></form>
      <div class="setupForm"><button id="setupMigration" type="button" disabled>शेतकरी आयात · फक्त नावे / संपूर्ण माहिती</button></div>
      <details class="onboard-action"><summary>जुनी Excel / CSV आयात पद्धत</summary>
      <form id="setupWorkbook" class="workbook-import">
       <label>Excel / CSV <input name="file" type="file" accept=".xls,.xlsx,.csv" required></label>
       <label>दुधाचा प्रकार <select name="milk_category" required><option value="" selected disabled>--</option><option value="COW1">गाय</option><option value="COW2">गाय २</option><option value="BUFFALO">म्हैस</option></select></label>
       <label><input type="checkbox" name="skip_blank"> नाव नसलेल्या रिकाम्या ओळी वगळा</label>
       <label><input type="checkbox" name="include_bank"> पडताळलेले बँक तपशील आयात करा (विद्यमान शेतकऱ्यांची रिकामी खातीही)</label>
       <label><input type="checkbox" name="include_identity"> संमती घेतलेले आधार / PAN तपशील आयात करा</label>
       <button id="workbookPreview" type="submit" class="secondary">पूर्वावलोकन करा</button>
       <div id="workbookReview"></div>
       <div class="import-footer">
        <p id="workbookStatus" class="hint" role="status" aria-live="polite">Excel निवडा आणि पूर्वावलोकन करा</p>
        <label><input type="checkbox" name="confirm_review"> केंद्र, रोल आणि नावे तपासली</label>
        <div class="import-footer-actions"><button id="workbookValidate" type="button" class="secondary">पुन्हा तपासा</button><button id="workbookCommit" type="button" disabled>शेतकरी आयात करा</button></div>
       </div>
      </form></details>
      <details class="onboard-action"><summary>जुनी CSV आयात पद्धत</summary><form id="setupCsv" class="setupForm"><label>CSV आयात (name,phone,village,code,center_id)
       <input name="file" type="file" accept=".csv,text/csv" required></label><button type="submit" class="secondary">CSV आयात</button></form></details>
      <label class="setupCompose">WhatsApp संदेश <textarea id="setupMessage" rows="2" maxlength="1000" placeholder="डेअरीकडून सूचना...">आपल्या डेअरीचे नवीन अ‍ॅप सुरू झाले आहे. अधिक माहितीसाठी डेअरीशी संपर्क साधा.</textarea></label>
      <div class="setupForm"><input id="setupSearch" placeholder="रोल / नाव / मोबाईल" aria-label="शेतकरी शोधा"><button id="setupReload" class="secondary" type="button">↻</button><span id="setupCount" class="hint"></span></div>
      <div id="setupRows" class="setupList"></div><div class="setupPages"><button id="setupPrev" type="button" class="secondary">मागील</button><button id="setupNext" type="button" class="secondary">पुढील</button></div>
      <p class="hint">WhatsApp संदेश तुमच्या लॉगिन केलेल्या WhatsApp खात्यात तयार होतो; Send स्वतः दाबावे लागेल. नोंदणीकृत नंबर आणि WhatsApp नंबर वेगळे ठेवता येतात; योग्य प्राप्तकर्ता तपासा. सार्वजनिक HTTPS URL आणि FARMER_MAGIC_LINK_ENABLED=1 वापरल्यास शेतकरी एक-वेळ WhatsApp लिंकने OTP शिवाय खाते सुरू करू शकतो.</p>
      <p class="hint">निमंत्रण २४ तास वैध, एका शेतकऱ्याच्या नोंदणीकृत मोबाईलशी जोडलेले आणि एकदाच वापरता येणारे आहे. लिंक ज्याच्याकडे जाईल त्याला खाते उघडता येईल. योग्य WhatsApp क्रमांक पडताळा. Send स्वतः दाबा.</p>`;
    try {
      const response=await call('/centers');if(current!==dairyId)return;
      centers=response.centers;centersLoaded=true;
      const select=$('setupCenters'),collectorSelect=$('setupCollectorCenters');
      centers.forEach(c=>{for(const target of [select,collectorSelect]){const o=document.createElement('option');o.value=c.id;o.textContent=c.name;target.append(o)}});
      await loadCollectors();
    }catch(err){notice(err.message,true)}
    $('setupCreateCenter').onsubmit=async e=>{e.preventDefault();const form=e.target;
      try{const center=await call('/centers','POST',Object.fromEntries(new FormData(form)));
        centers.push(center);for(const id of ['setupCenters','setupCollectorCenters']){
          const opt=document.createElement('option');opt.value=center.id;opt.textContent=center.name;$(id).append(opt)}
        $('setupCollectorCenters').value=String(center.id);form.reset();notice('केंद्र तयार झाले. आता संकलक जोडा.');
      }catch(err){notice(err.message,true)}};
    $('setupCreateCollector').onsubmit=async e=>{e.preventDefault();const form=e.target;
      try{const data=Object.fromEntries(new FormData(form));data.center_id=Number(data.center_id);
        await call('/collectors','POST',data);notice('संकलक तयार झाला. मोबाईल + डेअरी कोड + पासवर्ड वापरून लॉगिन होईल.');
        form.reset();await loadCollectors();
      }catch(err){notice(err.message,true)}};
    $('setupAdd').onsubmit=async e=>{
      e.preventDefault();const form=e.target;
      const data=Object.fromEntries(new FormData(form));data.center_id=data.center_id?Number(data.center_id):null;
      try{await call('/farmers','POST',data);form.reset();notice('शेतकरी जोडला. आता WhatsApp लिंक पाठवू शकता.');await load()}
      catch(err){notice(err.message,true)}
    };
    if(current!==dairyId)return;
    $('setupMigration').disabled=!centersLoaded;
    $('setupMigration').onclick=()=>{const id=current,token=sessionStorage.getItem('dairyai-platform-token');const valid=()=>id===current&&token===sessionStorage.getItem('dairyai-platform-token');window.DairyAIFarmerMigration.open({centers,isCurrent:valid,request:fd=>{if(!valid())throw Error('Account changed');return call('/farmers/migration','POST',fd,true);},onDone:async()=>{if(valid())await render(id);}});};
    bindWorkbookImport();
    $('setupCsv').onsubmit=async e=>{
      e.preventDefault();const fd=new FormData(e.target);
      try{const result=await call('/farmers/import','POST',fd,true);
        if(result.total_errors)throw Error(JSON.stringify(result.errors));
        notice(`${result.imported} शेतकरी जोडले`);e.target.reset();await load()}
      catch(err){notice(err.message,true)}
    };
    $('setupReload').onclick=()=>load();
    $('setupPrev').onclick=()=>{offset=Math.max(0,offset-30);load()};
    $('setupNext').onclick=()=>{offset+=30;load()};
    $('setupSearch').oninput=()=>{clearTimeout(searchTimeout);offset=0;searchTimeout=setTimeout(load,220)};
    await load();
  }
  window.DairyAIPlatformSetup={render};
})();
