/* Shared owner/admin migration. Files and preview data stay in memory, never offline storage. */
(() => {
 'use strict';
 const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
 const detailsMR={
  'Skipped by reviewer':'तपासून वगळले','Name missing; no farmer created':'नाव नाही; नोंद जोडली नाही',
  'Review the farmer name':'शेतकऱ्याचे नाव तपासा','Select a collection centre':'संकलन केंद्र निवडा',
  'Invalid roll number':'रोल नंबर तपासा','Same roll occurs more than once in this centre':'या केंद्रात रोल नंबर पुन्हा आला आहे',
  'Existing farmer kept unchanged':'जुनी नोंद बदलली नाही','Roll belongs to a different or inactive farmer':'हा रोल दुसऱ्या किंवा बंद शेतकऱ्याचा आहे',
  'Use the existing farmer roll and exact name':'विद्यमान रोल व अचूक नाव वापरा',
  'Matching farmer has no centre; assign their centre first':'जुळणाऱ्या जुन्या शेतकऱ्याचे केंद्र आधी नेमा',
  'Same name in this centre or unassigned; skip or explicitly add a different farmer':'समान नाव आहे; वगळा किंवा वेगळा शेतकरी असल्यास जोडा',
  'Fill missing fields only':'फक्त रिकामी माहिती भरली जाईल',
  'Existing mobile kept':'जुना मोबाईल कायम','Invalid or shared mobile omitted':'चुकीचा किंवा सामायिक मोबाईल वगळला',
  'Existing WhatsApp kept':'जुना WhatsApp कायम','Invalid WhatsApp omitted':'चुकीचा WhatsApp वगळला',
  'Existing village kept':'जुने गाव कायम','Village name too long; omitted':'गावाचे नाव मोठे असल्याने वगळले',
  'Existing bank account kept':'जुने बँक खाते कायम','Incomplete or invalid bank details omitted':'अपूर्ण किंवा चुकीचे बँक तपशील वगळले',
  'Existing identity information kept':'जुने ओळख तपशील कायम','Complete identity in farmer profile':'शेतकरी माहितीमध्ये ओळख तपशील भरा',
  'Invalid identity number omitted':'चुकीचा ओळख क्रमांक वगळला',
  phone:'मोबाईल',whatsapp_phone:'WhatsApp',village:'गाव',bank:'बँक खाते',aadhaar:'आधार',pan:'PAN'
 };
 const statusNames={ready:['नवीन','New'],update:['माहिती जोडणार','Fill missing details'],existing:['आधीच आहे','Already exists'],blocked:['तपासा','Review'],duplicate:['समान नाव','Same name'],unmapped:['केंद्र निवडा','Choose centre'],skipped:['वगळले','Skipped']};
 function open({request,centers:initialCenters=[],language='mr',onDone=()=>{},isCurrent=()=>true}){
  if(document.querySelector('#farmerMigration544'))return;
  const t=(mr,en)=>language==='en'?en:mr;
  let centers=initialCenters, mode='names', preview=null, busy=false, done=false, decisions={}, mapping=Object.create(null), source=null;
  const dialog=document.createElement('dialog');dialog.id='farmerMigration544';dialog.className='fm544';dialog.setAttribute('aria-labelledby','fm544Title');
  dialog.innerHTML=`<header><h2 id="fm544Title">${t('शेतकरी आयात','Import farmers')}</h2><button class="fm-close" type="button" aria-label="${t('बंद करा','Close')}">✕</button></header>
  <div class="fm-body">
   <div class="fm-modes" role="group" aria-label="${t('आयातीचा प्रकार','Import mode')}">
   <button type="button" data-mode="names" aria-pressed="true">${t('फक्त नावे','Names only')}</button>
   <button type="button" data-mode="full" aria-pressed="false">${t('संपूर्ण माहिती','Additional details')}</button>
   <button type="button" data-mode="complete" aria-pressed="false">${t('रिकामी माहिती भरा','Complete existing')}</button></div>
   <p class="fm-description"></p>
   <div class="fm-fields">
    <label>${t('Excel / CSV फाईल','Excel / CSV file')}<input type="file" accept=".xlsx,.xls,.csv" data-file></label>
    <label>${t('केंद्र','Collection centre')}<select data-default></select><input data-new data-marathi-phonetic="off" data-marathi-suggestions="off" placeholder="${t('नवीन केंद्राचे नाव','New centre name')}" maxlength="120" hidden></label>
    <label data-category-label>${t('दुधाचा प्रकार','Milk category')}<select data-category><option value="COW1">${t('गाय','Cow')}</option><option value="COW2">${t('गाय २','Cow 2')}</option><option value="BUFFALO">${t('म्हैस','Buffalo')}</option></select></label>
   </div>
   <label data-paste-label>${t('किंवा नावे लिहा (प्रत्येक ओळीत एक नाव)','Or paste names (one per line)')}<textarea data-paste data-marathi-phonetic="off" data-marathi-suggestions="off" rows="3" placeholder="${t('उदा. गणेश पाटील','e.g. Ganesh Patil')}"></textarea></label>
   <div class="fm-checks" hidden><label><input type="checkbox" data-bank> ${t('पडताळलेले बँक तपशील जोडा','Include verified bank details')}</label><label><input type="checkbox" data-identity> ${t('संमती घेतलेले आधार / PAN जोडा','Include Aadhaar / PAN with consent')}</label></div>
   <div class="fm-actions"><button type="button" data-template>${t('CSV नमुना','CSV template')}</button><button type="button" class="fm-primary" data-preview>${t('पूर्वावलोकन करा','Preview')}</button></div>
   <div role="status" aria-live="polite" class="fm-status"></div>
   <div data-review></div>
  </div><footer><label><input type="checkbox" data-confirm disabled> ${t('नावे, केंद्र आणि रोल तपासले','I reviewed names, centres and rolls')}</label><button type="button" class="fm-primary" data-commit disabled>${t('आयात करा','Confirm import')}</button></footer>`;
  document.body.append(dialog);
  const $=s=>dialog.querySelector(s), $$=s=>[...dialog.querySelectorAll(s)];
  const notice=(msg,bad=false)=>{const n=$('.fm-status');n.textContent=msg;n.classList.toggle('fm-error',bad);};
  const guard=()=>{if(!isCurrent())throw Error(t('खाते बदलले. पुन्हा उघडा.','Account changed. Reopen import.'));};
  function centreOptions(){return '<option value="">'+t('केंद्र निवडा','Select centre')+'</option>'+centers.map(c=>'<option value="'+Number(c.id)+'">'+esc(c.name)+'</option>').join('')+(mode==='complete'?'':'<option value="new">'+t('नवीन केंद्र','New centre')+'</option>');}
  function setDefault(reset=false){const el=$('[data-default]'),value=el.value;el.innerHTML=centreOptions();el.value=!reset&&[...el.options].some(o=>o.value===value)?value:centers.length===1?String(centers[0].id):centers.length===0&&mode!=='complete'?'new':'';$('[data-new]').hidden=el.value!=='new';}
  function spec(select,input){return select.value==='new'?(input.value.trim()?{name:input.value.trim()}:null):select.value?{id:Number(select.value)}:null;}
  function ready(){const c=preview?.counts||{};return !!preview&&!preview.already_imported&&!c.blocked&&!c.unmapped&&!c.duplicate&&((c.ready||0)+(c.update||0)>0);}
  function controls(){for(const el of $$('button,input,select,textarea'))el.disabled=busy||done;
   $('.fm-close').disabled=busy; $('[data-confirm]').disabled=busy||done||!ready();$('[data-commit]').disabled=busy||done||!ready()||!$('[data-confirm]').checked;}
  function dirty(clear=false){preview=null;$('[data-confirm]').checked=false;if(clear){mapping=Object.create(null);decisions={};$('[data-review]').replaceChildren();}notice(t('पुन्हा पूर्वावलोकन करा.','Preview again before confirming.'));controls();}
  function setMode(next){mode=next;$$('[data-mode]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mode===mode)));
   $('.fm-description').textContent=mode==='names'?t('फक्त नाव आवश्यक. रोल नसेल तर आपोआप दिला जाईल.','Only a name is required. Missing roll numbers are assigned automatically.'):mode==='full'?t('नाव आवश्यक. उपलब्ध मोबाईल व इतर तपशील जोडा; जुने शेतकरी बदलले जाणार नाहीत.','Name is required. Add optional details; existing farmers are not changed.'):t('विद्यमान केंद्र, रोल आणि नाव जुळणे आवश्यक. फक्त रिकामी माहिती भरली जाईल.','Match existing centre, roll and name. Only blank details are filled.');
   $('[data-paste-label]').hidden=mode!=='names'; $('.fm-checks').hidden=mode==='names';$('[data-category-label]').hidden=mode==='complete';setDefault(true);dirty(true);}
  function buildFile(){const f=$('[data-file]').files[0];if(f)return f;const names=$('[data-paste]').value.split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
   if(mode!=='names'||!names.length)throw Error(t('फाईल निवडा किंवा नावे लिहा.','Choose a file or paste names.'));
   return new File(['name\n'+names.map(n=>'"'+n.replace(/"/g,'""')+'"').join('\n')],'names.csv',{type:'text/csv'});}
  function options(){return {mode,default_center:spec($('[data-default]'),$('[data-new]')),mapping,decisions,milk_category:$('[data-category]').value,include_bank:$('[data-bank]').checked,include_identity:$('[data-identity]').checked};}
  const detail=text=>language==='en'?text:detailsMR[text]||text;
  const rowLabel=r=>{const s=statusNames[r.status]||[r.status,r.status];return t(...s);};
  function paint(result){
   centers=result.centers||centers;const wrapper=$('[data-review]'); const c=result.counts||{};
   const mappings=result.source_centers.length>1?`<h3>${t('फाईलमधील केंद्रे','Map source centres')}</h3><div class="fm-map">${result.source_centers.map((s,i)=>`<label>${esc(s.code||t('केंद्र नसलेले','No source centre'))} · ${s.count}<select data-map="${i}">${centreOptions()}</select><input data-marathi-phonetic="off" data-marathi-suggestions="off" data-map-new="${i}" placeholder="${t('नवीन केंद्राचे नाव','New centre name')}" maxlength="120" hidden></label>`).join('')}</div>`:'';
   const totals=Object.entries(c).map(([k,n])=>`<div><span>${esc(rowLabel({status:k}))}</span><b>${n}</b></div>`).join('');
   const rows=result.rows.map(r=>`<tr data-line="${r.line}"><td data-label="${t('ओळ','Row')}">${r.line}</td><td data-label="${t('शेतकरी','Farmer')}"><strong>${esc(r.name||'—')}</strong><small>${esc(r.center||r.source_center||'')}</small></td><td data-label="${t('रोल','Roll')}">${esc(r.roll||'—')}</td><td data-label="${t('स्थिती','Status')}"><span class="fm-tag fm-${esc(r.status)}">${esc(rowLabel(r))}</span><small>${esc(detail(r.reason))}${r.fields.length?' · '+esc(r.fields.map(detail).join(', ')):''}${r.warnings.length?' · '+esc(r.warnings.map(detail).join('; ')):''}</small></td><td data-label="${t('निर्णय','Decision')}"><select data-decision="${r.line}" aria-label="${t('ओळ','Row')} ${r.line}"><option value="">${t('जसे आहे','Keep plan')}</option><option value="skip">${t('वगळा','Skip')}</option>${r.can_add?'<option value="add">'+t('वेगळा शेतकरी जोडा','Add distinct farmer')+'</option>':''}</select></td></tr>`).join('');
   wrapper.innerHTML=mappings+`<div class="fm-totals">${totals}</div><div class="fm-table"><table><thead><tr><th>${t('ओळ','Row')}</th><th>${t('शेतकरी','Farmer')}</th><th>${t('रोल','Roll')}</th><th>${t('स्थिती','Status')}</th><th>${t('निर्णय','Decision')}</th></tr></thead><tbody>${rows}</tbody></table></div>`;
   $$('[data-map]').forEach(el=>{const code=result.source_centers[Number(el.dataset.map)].code,input=$('[data-map-new="'+el.dataset.map+'"]'),dest=mapping[code];
    if(dest?.id)el.value=String(dest.id);if(dest?.name){el.value='new';input.value=dest.name;}input.hidden=el.value!=='new';
    const changed=()=>{const target=spec(el,input);if(target)mapping[code]=target;else delete mapping[code];input.hidden=el.value!=='new';dirty();};el.onchange=changed;input.oninput=changed;});
   $$('[data-decision]').forEach(el=>{el.value=decisions[el.dataset.decision]||'';el.onchange=()=>{if(el.value)decisions[el.dataset.decision]=el.value;else delete decisions[el.dataset.decision];dirty();};});
   notice(result.already_imported?t('ही आयात आधी पूर्ण झाली आहे.','This import has already completed.'):ready()?t('पूर्वावलोकन तपासून आयात करा.','Review the preview, then confirm.'):t('पिवळ्या नोंदी तपासा किंवा वगळा.','Resolve or skip highlighted rows.'));
  }
  async function send(commit){if(busy||done||(commit&&(!ready()||!$('[data-confirm]').checked)))return;busy=true;controls();notice(t('कृपया थांबा…','Please wait…'));
   try{guard();const f=commit?source:buildFile();source=f;const fd=new FormData();fd.append('file',f);fd.append('options',JSON.stringify(options()));fd.append('commit',String(commit));if(commit)fd.append('expected_digest',preview.digest);
    const r=await request(fd);guard();
    if(commit){done=true;preview=null;$('[data-review]').replaceChildren();notice(r.already_imported?t('आयात आधीच पूर्ण झाली.','Import already completed.'):`${r.imported||0} ${t('नवीन शेतकरी','new farmers')} · ${r.updated||0} ${t('माहिती पूर्ण','completed')} · ${r.skipped||0} ${t('वगळले','skipped')}`);try{await onDone(r);}catch{notice(t('आयात पूर्ण. यादी पुन्हा उघडा.','Import completed. Reopen the list to refresh.'));}}
    else{preview=r;$('[data-confirm]').checked=false;paint(r);}
   }catch(e){if(commit)preview=null;notice(e.message||String(e),true);}finally{busy=false;controls();}
  }
  $$('[data-mode]').forEach(b=>b.onclick=()=>setMode(b.dataset.mode));
  $('[data-file]').onchange=()=>{$('[data-paste]').value='';dirty(true);};$('[data-paste]').oninput=()=>{$('[data-file]').value='';dirty(true);};
  $('[data-default]').onchange=()=>{$('[data-new]').hidden=$('[data-default]').value!=='new';dirty();};
  for(const selector of ['[data-new]','[data-category]','[data-bank]','[data-identity]'])$(selector).addEventListener('change',()=>dirty());
  $('[data-new]').addEventListener('input',()=>dirty());
  $('[data-preview]').onclick=()=>send(false);$('[data-commit]').onclick=()=>send(true);$('[data-confirm]').onchange=controls;
  $('[data-template]').onclick=()=>{const header=mode==='names'?'name\n':'center,code,name,phone,whatsapp,village,english name,A/c No,bank,ifsc,adhar,pan\n';const url=URL.createObjectURL(new Blob(['\ufeff'+header],{type:'text/csv;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='DairyAI_farmer_'+mode+'.csv';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);};
  $('.fm-close').onclick=()=>{if(!busy)dialog.close();};dialog.addEventListener('cancel',e=>{if(busy)e.preventDefault();});
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});dialog.addEventListener('keydown',e=>e.stopPropagation());
  setMode('names');notice('');dialog.showModal();
 }
 window.DairyAIFarmerMigration={open};
})();
