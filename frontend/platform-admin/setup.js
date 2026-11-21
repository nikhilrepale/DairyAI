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
    if(!response.ok) throw Error(typeof value.detail==='string'?value.detail:'विनंती अयशस्वी');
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
  function openMessage(f) {
    try {
      const number = normalizePhone(f.whatsapp_phone||f.phone);
      const body = $('setupMessage').value.trim();
      if(!body || body.length>1000)throw Error('१ ते १००० अक्षरांचा संदेश लिहा');
      const message = `नमस्कार ${f.name},\n${body}`;
      const win = window.open(`https://wa.me/${number}?text=${encodeURIComponent(message)}`,'_blank');
      if(win)win.opener=null;
      if(!win)notice('WhatsApp पॉपअप बंद झाला असेल तर ब्राउझरमध्ये पॉपअप सुरू करा.',true);
      else notice('WhatsApp उघडले. संदेश पाठवण्यासाठी Send दाबा.');
    } catch(err) {notice(err.message,true)}
  }
  async function invite(f) {
    // Open synchronously within the actual click so popup blockers do not break
    // the user-initiated WhatsApp flow after awaiting the API.
    const popup = window.open('about:blank','_blank');
    if(popup)popup.opener=null;
    try {
      normalizePhone(f.phone); // OTP always goes to registered mobile, not alternate WhatsApp number.
      const result = await call(`/farmers/${f.id}/invite`,'POST');
      const message = `${f.name}, ${result.expires_in_hours} तास वैध DairyAI लिंक:\n${result.url}\nही लिंक एकदाच वापरा. OTP कोणालाही सांगू नका.`;
      if(result.local_only) {
        popup?.close();
        if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(result.url).catch(()=>{});
        notice('ही localhost लिंक फक्त या संगणकावर चालेल. फोनसाठी सार्वजनिक HTTPS पत्ता वापरा. लिंक: '+result.url,true);
        return;
      }
      const url = `https://wa.me/${normalizePhone(f.whatsapp_phone||f.phone)}?text=${encodeURIComponent(message)}`;
      if(popup)popup.location.replace(url);
      else if(navigator.clipboard?.writeText)await navigator.clipboard.writeText(message).catch(()=>{});
      notice(popup?'WhatsApp उघडले; Send दाबा. लिंक २४ तासांत एकदाच वापरता येते.':'पॉपअप बंद आहे. संदेश कॉपी करून WhatsApp वर पाठवा.',!popup);
    }catch(err){popup?.close();notice(err.message,true)}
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
    const phone=prompt('OTP मोबाईल (१० अंक)',f.phone);if(phone===null)return;
    const village=prompt('गाव',f.village||'');if(village===null)return;
    if(!/^[6-9]\d{9}$/.test(phone.trim())){notice('मोबाईल नंबर चुकीचा',true);return}
    try{await call(`/farmers/${f.id}`,'PUT',{name:name.trim(),phone:phone.trim(),village:village.trim()});notice('शेतकरी माहिती बदलली. नंबर बदलल्यास आधीची सत्रे रद्द होतील.');await load()}catch(err){notice(err.message,true)}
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
          buttons.append(button('WhatsApp लिंक','',()=>invite(f)),button('संदेश','secondary',()=>openMessage(f)),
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
      for(const item of items){const line=document.createElement('div');line.textContent=
        `${item.name} · ${item.phone} · ${item.center_name}`;$('setupCollectorList').append(line)}
    }catch(err){notice(err.message,true)}
  }

  async function render(dairyId) {
    current=dairyId;offset=0;sequence++;
    const root=$('platformSetup');if(!root)return;
    root.innerHTML=`<h2>अ‍ॅप्स व शेतकरी ऑनबोर्डिंग</h2>
      <p class="hint">ही सुविधा फक्त प्लॅटफॉर्म प्रशासकासाठी आहे. डेअरी मालकाचा नियमित दूध व हिशोब विभाग बदललेला नाही.</p>
      <nav class="setupLinks" aria-label="डेअरीचे अ‍ॅप दुवे">
       <a href="/">मुख्य अ‍ॅप</a><a href="/ecosystem/owner.html">PC दूध नोंदवही</a>
       <a href="/ecosystem/farmers.html">PC शेतकरी नोंदवही</a><a href="/ecosystem/collector.html">संकलक अ‍ॅप</a>
       <a href="/ecosystem/farmer.html">शेतकरी अ‍ॅप</a></nav>
      <p class="hint">वरील अ‍ॅप्ससाठी त्या भूमिकेचा स्वतंत्र लॉगिन आवश्यक आहे. प्रशासक टोकन त्यांना प्रवेश देत नाही.</p>
      <div id="setupNotice" class="hint" role="status" aria-live="polite" hidden></div>
      <section class="panel" style="padding:14px;margin:12px 0">
       <h3>केंद्र आणि संकलक · सोपी नोंदणी</h3>
       <p class="hint">आधी केंद्र तयार करा. मग संकलकाचे नाव, मोबाईल व केंद्र निवडा. शेतकरी वेगळे नेमण्याची गरज नाही.</p>
       <form id="setupCreateCenter" class="setupForm"><input name="name" placeholder="नवीन केंद्राचे नाव" minlength="2" maxlength="120" required><input name="code" placeholder="केंद्र कोड" maxlength="32" required><button type="submit">＋ केंद्र तयार करा</button></form>
       <form id="setupCreateCollector" class="setupForm"><input name="name" minlength="2" maxlength="120" placeholder="संकलकाचे नाव" required><input name="phone" inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" placeholder="संकलक मोबाईल (OTP)" required><select name="center_id" id="setupCollectorCenters" required><option value="">केंद्र निवडा</option></select><button type="submit">＋ संकलक जोडा</button></form>
       <div id="setupCollectorList" class="hint">संकलक यादी लोड होत आहे…</div>
       <p class="hint">संकलक स्वतःच्या मोबाईलवर OTP वापरून लॉगिन करेल. त्याने जोडलेला नवीन शेतकरी त्याच्या केंद्राला आपोआप जोडला जातो.</p>
      </section>
      <form id="setupAdd" class="setupForm"><input name="name" required minlength="2" maxlength="120" placeholder="शेतकऱ्याचे नाव" aria-label="शेतकऱ्याचे नाव">
       <input name="phone" required inputmode="numeric" pattern="[6-9][0-9]{9}" maxlength="10" placeholder="OTP मोबाईल" aria-label="OTP मोबाईल">
       <input name="village" maxlength="100" placeholder="गाव" aria-label="गाव">
       <select name="center_id" id="setupCenters"><option value="">केंद्र (पर्यायी)</option></select>
       <button type="submit">＋ शेतकरी जोडा</button></form>
      <form id="setupCsv" class="setupForm"><label>CSV आयात (name,phone,village,code,center_id)
       <input name="file" type="file" accept=".csv,text/csv" required></label><button type="submit" class="secondary">CSV आयात</button></form>
      <label class="setupCompose">WhatsApp संदेश <textarea id="setupMessage" rows="2" maxlength="1000" placeholder="डेअरीकडून सूचना...">आपल्या डेअरीचे नवीन अ‍ॅप सुरू झाले आहे. अधिक माहितीसाठी डेअरीशी संपर्क साधा.</textarea></label>
      <div class="setupForm"><input id="setupSearch" placeholder="रोल / नाव / मोबाईल" aria-label="शेतकरी शोधा"><button id="setupReload" class="secondary" type="button">↻</button><span id="setupCount" class="hint"></span></div>
      <div id="setupRows" class="setupList"></div><div class="setupPages"><button id="setupPrev" type="button" class="secondary">मागील</button><button id="setupNext" type="button" class="secondary">पुढील</button></div>
      <p class="hint">निमंत्रण २४ तास वैध, एका शेतकऱ्याच्या नोंदणीकृत मोबाईलशी जोडलेले आणि एकदाच वापरता येणारे आहे. दुसऱ्या फोनवर OTP जात नाही. WhatsApp मध्ये Send तुम्हालाच दाबावे लागेल.</p>`;
    try {
      const response=await call('/centers');if(current!==dairyId)return;
      centers=response.centers;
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
        await call('/collectors','POST',data);notice('संकलक जोडला. आता तो मोबाईल + डेअरी कोड वापरून OTP लॉगिन करू शकतो.');
        form.reset();await loadCollectors();
      }catch(err){notice(err.message,true)}};
    $('setupAdd').onsubmit=async e=>{
      e.preventDefault();const form=e.target;
      const data=Object.fromEntries(new FormData(form));data.center_id=data.center_id?Number(data.center_id):null;
      try{await call('/farmers','POST',data);form.reset();notice('शेतकरी जोडला. आता WhatsApp लिंक पाठवू शकता.');await load()}
      catch(err){notice(err.message,true)}
    };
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
