/* Administrator sends a secure, single-use link to EXISTING dairy staff.
 * Does not create a dairy, collector, membership or centre. */
(()=>{'use strict';
  let current=null,seq=0;
  const $=id=>document.getElementById(id);
  const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  function token(){return sessionStorage.getItem('dairyai-platform-token')||'';}
  async function api(path,method='GET',data){
    const controller=new AbortController();const deadline=setTimeout(()=>controller.abort(),15000);
    let r;try{r=await fetch(path,{method,headers:{'Authorization':'Bearer '+token(),...(data?{'Content-Type':'application/json'}:{})},
      body:data?JSON.stringify(data):undefined,cache:'no-store',signal:controller.signal});}
    catch(error){throw Error(error.name==='AbortError'?'१५ सेकंदांत सर्व्हर प्रतिसाद नाही.':'सर्व्हरशी संपर्क होत नाही. इंटरनेट तपासा.');}
    finally{clearTimeout(deadline);}
    const body=await r.json().catch(()=>({detail:'HTTP '+r.status}));
    if(!r.ok){let reason=r.status===401||r.status===403?'प्रशासकाचे सत्र संपले आहे किंवा परवानगी नाही. पुन्हा लॉगिन करा.':
      r.status===404?'निमंत्रण API उपलब्ध नाही. नवीन backend deploy करा.':
      r.status>=500?'सर्व्हर त्रुटी. backend logs आणि migrations तपासा.':
      (typeof body.detail==='string'?body.detail:'Request failed ('+r.status+')');
      const ref=r.headers.get('x-request-id');throw Error(reason+(ref?' · Ref '+ref:''));}
    return body;
  }
  const statusText=s=>s==='ACTIVE'?'✓ PIN सक्रिय':s==='PENDING'?'◷ निमंत्रण प्रलंबित':'निमंत्रण बाकी';
  function notice(text,isError=false){const el=$('staffInviteNotice');if(!el)return;el.hidden=false;el.className=isError?'bad':'good';el.textContent=text;}
  function renderRow(user){
    const el=document.createElement('article');el.className='staff-entry';
    el.innerHTML=`<div class="staff-person"><div class="staff-initial">${esc((user.name||'U').slice(0,1))}</div><div class="staff-person-data"><strong>${esc(user.name)}</strong><div class="hint">${esc(user.phone||'मोबाईल क्रमांक नाही')}${user.center_id?' · केंद्र नेमलेले':''}</div><span class="staff-status ${esc(user.activation.toLowerCase())}">${statusText(user.activation)}</span></div></div><div class="staff-actions"><button type="button" class="staff-send dai-whatsapp" ${user.phone?'':'disabled'}>${user.role==='OWNER'?'WhatsApp नवीन PIN लिंक':user.activation==='ACTIVE'?'WhatsApp PIN रीसेट लिंक':'WhatsApp लिंक पाठवा'}</button><button type="button" class="secondary staff-phone">${user.phone?'मोबाईल बदला':'मोबाईल जोडा'}</button></div>`;
    el.querySelector('.staff-phone').addEventListener('click',()=>editPhone(user));
    el.querySelector('.staff-send').addEventListener('click',()=>invite(user));
    return el;
  }
  function fillGroup(id,items){const el=$(id);el.replaceChildren();if(!items?.length){const p=document.createElement('p');p.className='hint';p.textContent='या डेअरीमध्ये नोंदणीकृत व्यक्ती नाहीत.';el.append(p);return;}
    items.forEach(item=>el.append(renderRow(item)));
  }
  async function reload(id,which){
    const number=++seq;try{const data=await api(`/api/platform/dairies/${id}/staff`);if(number!==seq||current!==id)return;
      $('staffDairyTitle').textContent=`${data.dairy_name} · ${data.dairy_code}`;
      $('ownerCount').textContent=String(data.owners.length);$('collectorCount').textContent=String(data.collectors.length);
      fillGroup('ownerInviteRows',data.owners);fillGroup('collectorInviteRows',data.collectors);
      const setup=$('staffSetupPending');if(setup){setup.hidden=!data.setup_pending;$('staffRepairSetup').hidden=!data.setup_repairable;const status=$('staffSetupMessage');if(status)status.textContent=data.setup_repairable?'आधीची मंजुरी सापडली. लिंक पाठवताना ती पुनर्संचयित होईल.':'कपात सेटअप बाकी आहे. नियम नसल्यास कोणतीही कपात निवडू नका; मालकाचे खाते वापरता येते.';}
    }catch(ex){if(number===seq)notice('यादी उघडता आली नाही: '+ex.message,true)}
  }
  async function editPhone(user){
    const newPhone=prompt(`${user.name}: योग्य WhatsApp/नोंदणीकृत मोबाईल (१० अंक)`,user.phone||'');
    if(newPhone===null)return;
    const phone=newPhone.trim();if(!/^[6-9]\d{9}$/.test(phone)){notice('१० अंकी भारतीय मोबाईल क्रमांक प्रविष्ट करा.',true);return;}
    if(!confirm('या खात्याचा नोंदणीकृत मोबाइल बदलेल आणि आधीचे न वापरलेले निमंत्रण रद्द होईल. सुरू ठेवायचे?'))return;
    try{await api(`/api/platform/dairies/${current}/staff/${user.user_id}/phone`,'PUT',{phone});notice('मोबाईल क्रमांक जतन केला. आता लिंक पाठवू शकता.');await reload(current);}
    catch(ex){notice(ex.message,true)}
  }
  function openShare(user,data){
    const panel=$('staffShare');panel.hidden=false;panel.replaceChildren();
    const heading=document.createElement('strong');heading.textContent=`${user.name} · ${user.role==='OWNER'?'WhatsApp PIN सेट / रीसेट':'WhatsApp निमंत्रण'}`;
    const desc=document.createElement('p');desc.className='hint';desc.textContent=(user.role==='OWNER'?'नवीन फोनवरही ही लिंक चालेल. आधी ॲप इन्स्टॉल करण्याची गरज नाही. ':'')+'फक्त वैयक्तिक, एकदाच वापरता येणारी लिंक पाठवा. कोणताही OTP किंवा सक्रियता कोड लागत नाही. WhatsApp मध्ये Send स्वतः दाबावे लागेल.';
    const textarea=document.createElement('textarea');textarea.readOnly=true;textarea.rows=9;textarea.value=data.message;
    const controls=document.createElement('div');controls.className='staff-actions';
    const a=document.createElement('a');a.className='staff-wa dai-whatsapp';a.target='_blank';a.rel='noopener noreferrer';
    a.href=`https://wa.me/91${encodeURIComponent(data.phone)}?text=${encodeURIComponent(data.message)}`;a.textContent='WhatsApp उघडा आणि पाठवा';
    const copy=document.createElement('button');copy.type='button';copy.className='secondary';copy.textContent='संदेश कॉपी करा';
    copy.onclick=async()=>{try{await navigator.clipboard.writeText(data.message);notice('संदेश कॉपी झाला.')}catch{textarea.select();document.execCommand('copy');notice('संदेश कॉपी करण्याचा प्रयत्न केला.')}};
    controls.append(a,copy);panel.append(heading,desc,textarea,controls);panel.scrollIntoView({behavior:'smooth',block:'nearest'});return a.href;
  }
  async function invite(user){
    if(['ACTIVE','PENDING'].includes(user.activation)&&!confirm(`${user.name} (${user.phone}) यांना नवीन WhatsApp निमंत्रण तयार करायचे? आधीचा न वापरलेला दुवा रद्द होईल.`))return;
    const dairyId=current,tab=window.DairyAIWhatsApp?.reserveShare();
    try{const data=await api(`/api/platform/dairies/${dairyId}/staff/${user.user_id}/invite`,'POST');
      if(dairyId!==current){window.DairyAIWhatsApp?.cancelShare(tab);return;}
      const share=openShare(user,data);
      if(!window.DairyAIWhatsApp?.launchShare(tab,share))window.DairyAIWhatsApp?.cancelShare(tab);notice('नवीन एक-वेळ लिंक तयार झाली. WhatsApp उघडून Send दाबा.');await reload(current);
    }catch(ex){window.DairyAIWhatsApp?.cancelShare(tab);notice(ex.message,true)}
  }
  function render(dairyId){
    current=dairyId;seq++;const root=$('platformStaff');if(!root)return;
    root.innerHTML=`<div class="staff-head"><div><h2>मालक व संकलक · WhatsApp निमंत्रणे</h2><p class="hint" id="staffDairyTitle">निवडलेली डेअरी</p></div><button type="button" class="secondary" id="staffRefresh">↻ यादी ताजी करा</button></div>
      <p class="hint">नोंदणीकृत मालक किंवा संकलकासमोरचे बटण दाबा. मालकाने WhatsApp लिंक उघडून फक्त नवीन PIN तयार करावा. आधी ॲप इन्स्टॉल करण्याची गरज नाही. OTP किंवा अतिरिक्त कोड नाही.</p>
      <div id="staffSetupPending" class="hint" hidden><span id="staffSetupMessage">डेअरी सेटअपची अंतिम मंजुरी बाकी आहे.</span> <button class="secondary" id="staffOpenRules" type="button">कपात नियम उघडा</button> <button class="secondary" id="staffRepairSetup" type="button" hidden>आधीची मंजुरी पुनर्संचयित करा</button></div><div id="staffInviteNotice" class="hint" role="status" aria-live="polite" hidden></div>
      <section class="staff-group"><h3>डेअरी मालक <span class="staff-count" id="ownerCount">—</span></h3><div id="ownerInviteRows">लोड होत आहे…</div></section>
      <section class="staff-group"><h3>दूध संकलक <span class="staff-count" id="collectorCount">—</span></h3><div id="collectorInviteRows">लोड होत आहे…</div></section>
      <section id="staffShare" class="staff-share" hidden></section>`;
    $('staffRefresh').onclick=()=>reload(dairyId);$('staffOpenRules').onclick=()=>window.DairyAIAdminOpenSetup?window.DairyAIAdminOpenSetup(dairyId):document.querySelector('[data-admin-tab=rules]')?.click();
    $('staffRepairSetup').onclick=async()=>{const b=$('staffRepairSetup');b.disabled=true;try{await api('/api/platform/dairies/'+dairyId+'/staff/repair-setup','POST');if(current===dairyId){notice('आधीची मंजुरी पुनर्संचयित झाली. आता निमंत्रण पाठवा.');await reload(dairyId);}}catch(e){if(current===dairyId)notice(e.message,true);}finally{b.disabled=false;}};
    reload(dairyId);
  }
  window.DairyAIStaffInvites={render};
})();
