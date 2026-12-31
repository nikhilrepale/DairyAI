/* A Platform Admin can register the FIRST dairy and owner without shell/SQL access.
 * Accounts are invitation-only: the admin sends the link from the existing staff panel. */
(()=>{'use strict';
  const esc=value=>String(value??'').replace(/[&<>"']/g,char=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));

  function ownerFields(){return `
    <div class="field"><label>मालकाचे नाव / Owner name</label><input name="owner_name" minlength="2" maxlength="120" required autocomplete="name"></div>
    <div class="field"><label>WhatsApp मोबाईल (१० अंक)</label><input name="owner_phone" type="tel" inputmode="numeric" pattern="[6-9][0-9]{9}" minlength="10" maxlength="10" placeholder="9876543210" required autocomplete="tel-national"></div>
    <div class="field"><label>ईमेल (ऐच्छिक) / Optional email</label><input name="owner_email" type="email" maxlength="255" autocomplete="email"></div>`;}

  function mount({api,dairies,selected,onCreated,show}){
    const panel=document.querySelector('.layout > section[data-admin-section="people"]');
    if(!panel)return;
    const table=panel.querySelector('.table-wrap');
    const container=document.createElement('div');
    container.id='dairyOnboarding';
    const first=dairies.length===0;
    if(table)table.hidden=first;
    container.innerHTML=`
      ${first?'<p class="onboard-empty">अजून एकही डेअरी नाही. खाली पहिली डेअरी आणि तिचा मालक नोंदवा.</p>':''}
      <details class="onboard-action" id="newDairyDetails" ${first?'open':''}>
        <summary>＋ नवीन डेअरी व पहिला मालक जोडा</summary>
        <form id="newDairyForm">
          <div class="field"><label>डेअरीचे नाव / Dairy name</label><input name="dairy_name" minlength="2" maxlength="160" placeholder="उदा. श्री गणेश दूध संस्था" required></div>
          <div class="field"><label>डेअरी कोड / Dairy code</label><input name="dairy_code" minlength="3" maxlength="40" pattern="[A-Za-z0-9][A-Za-z0-9_-]*" placeholder="SHREE01" style="text-transform:uppercase" required><span class="hint">फक्त A–Z, 0–9, - आणि _. नोंदवल्यानंतर हा लॉगिन कोड असेल.</span></div>
          ${ownerFields()}
          <div class="field"><label>बिलिंग कालावधी</label><select name="billing_cycle"><option value="TEN_DAY">१० दिवस (१–१०, ११–२०, २१–महिनाअखेर)</option><option value="HALF_MONTH">१५ दिवस (१–१५, १६–महिनाअखेर)</option><option value="MONTHLY">मासिक</option></select></div>
          <div class="field"><label>कोणाच्या शिफारसीने? (ऐच्छिक)</label><select name="referrer_id"><option value="">शिफारस नाही</option>${dairies.filter(d=>d.active).map(d=>`<option value="${d.id}">${esc(d.name)} · ${esc(d.code)}</option>`).join('')}</select></div>
          <button type="submit">डेअरी तयार करा व नियम निवडा →</button>
          <p class="hint">या पानावर पुढे कपात नियम मंजूर करा. मालक स्वतः सुरक्षित लिंकवर PIN तयार करेल.</p>
          <p class="onboard-feedback" role="status" aria-live="polite" hidden></p>
        </form>
      </details>
      ${selected?`<details class="onboard-action"><summary>＋ या डेअरीमध्ये दुसरा मालक जोडा</summary>
        <p class="hint">निवडलेली डेअरी: ${esc(dairies.find(d=>d.id===selected)?.name||'')}</p>
        <form id="additionalOwnerForm">${ownerFields()}<button type="submit">मालक जोडा</button>
          <p class="hint">WhatsApp निमंत्रण पाठवल्यानंतरच मालक PIN तयार करून लॉगिन करू शकेल.</p>
          <p class="onboard-feedback" role="status" aria-live="polite" hidden></p>
        </form></details>`:''}`;
    panel.insertBefore(container,table||null);

    if(first){
      const staff=document.getElementById('platformStaff');
      if(staff)staff.innerHTML='<h2>पहिले खाते तयार करा</h2><p class="hint">डेअरी आणि मालक तयार केल्यावर इथे WhatsApp निमंत्रण पाठवण्याचा पर्याय दिसेल.</p>';
      const advanced=document.getElementById('staffAdvanced');
      if(advanced)advanced.hidden=true;
      const feeTab=document.querySelector('[data-admin-tab="fees"]');
      if(feeTab)feeTab.disabled=true;
    }

    function bind(formId,url,successText){
      const form=document.getElementById(formId);
      if(!form)return;
      form.addEventListener('submit',async event=>{
        event.preventDefault();
        if(form.querySelector('button[type="submit"]').disabled)return;
        if(!form.reportValidity())return;
        const button=form.querySelector('button[type="submit"]');
        const feedback=form.querySelector('.onboard-feedback');
        const body=Object.fromEntries(new FormData(form));
        if (formId==='newDairyForm') body.referrer_id=body.referrer_id?Number(body.referrer_id):null;
        body.owner_phone=body.owner_phone.trim();
        body.owner_email=body.owner_email.trim();
        body.owner_name=body.owner_name.trim();
        button.disabled=true;
        feedback.hidden=false;
        feedback.className='onboard-feedback hint';
        feedback.textContent='नोंदणी होत आहे…';
        let saved;
        try{saved=await api(url,'POST',body);}
        catch(error){feedback.className='onboard-feedback bad';feedback.textContent=error.message;button.disabled=false;return;}
        try{
          await onCreated(saved.dairy?.id||selected,formId==='newDairyForm');
          show(formId==='newDairyForm'?successText+' खाली डेअरीचे नियम निवडा व मंजूर करा. नंतर WhatsApp लिंक पाठवा.':successText+' आता WhatsApp लिंक पाठवा.');
        }catch(error){
          // The POST committed successfully. Never encourage a duplicate POST.
          show(`${successText} यादी लोड झाली नाही; पान Refresh करा. ${error.message}`,true);
        }
      });
    }
    bind('newDairyForm','/api/platform/dairies','डेअरी आणि मालक नोंदवले.');
    if(selected)bind('additionalOwnerForm',`/api/platform/dairies/${selected}/owners`,'नवीन मालक नोंदवला.');
  }

  window.DairyAIPlatformOnboarding={mount};
})();
