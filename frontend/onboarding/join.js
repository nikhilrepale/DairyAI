(() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const invite=new URLSearchParams(location.search).get('invite')||'';
  let challenge=null;
  const message=(text,bad=false)=>{el('message').hidden=false;el('message').textContent=text;el('message').style.background=bad?'#ffeded':''};
  const api=async(path,body)=>{
    const res=await fetch('/api/v3/onboarding'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
    const data=await res.json().catch(()=>({}));
    if(!res.ok) throw Error(typeof data.detail==='string'?data.detail:'पुन्हा प्रयत्न करा');
    return data;
  };
  if(!invite){message('डेअरीकडून आलेली लिंक उघडा. ही लिंक उपलब्ध नाही.',true);el('phoneForm').hidden=true;return}
  fetch('/api/v3/onboarding/invite/preview?invite='+encodeURIComponent(invite),{cache:'no-store'})
    .then(async r=>{if(!r.ok)throw Error('ही लिंक बंद किंवा जुनी आहे. डेअरीकडून नवीन लिंक मागा.');return r.json()})
    .then(data=>{el('welcome').textContent=`नमस्कार, ${data.farmer_name}!`;el('description').textContent=`${data.dairy} · तुमचा मोबाईल नंबर (${data.phone_last4} ने संपणारा) टाका.`})
    .catch(err=>{message(err.message,true);el('phoneForm').hidden=true});
  el('phoneForm').addEventListener('submit',async e=>{
    e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;
    try{const data=await api('/otp/start',{invite,phone:el('phone').value});challenge=data.challenge_id;
      el('phoneForm').hidden=true;el('codeForm').hidden=false;
      message('तुमच्या मोबाईलवर ६ अंकी कोड पाठवला आहे.');
      if(data.dev_otp)message('Development OTP: '+data.dev_otp);
      el('code').focus();}
    catch(err){message(err.message,true)}finally{btn.disabled=false}
  });
  el('back').addEventListener('click',()=>{el('codeForm').hidden=true;el('phoneForm').hidden=false});
  el('codeForm').addEventListener('submit',async e=>{
    e.preventDefault();const btn=e.target.querySelector('[type=submit]');btn.disabled=true;
    try{const result=await api('/otp/verify',{challenge_id:challenge,code:el('code').value});
      sessionStorage.setItem('dairyai-v3-token',result.access_token);
      // Redirect to the actual farmer dashboard. Installing from the one-time
      // invitation URL can create a broken Home Screen shortcut on some iPhones.
      history.replaceState(null,'','/onboarding/join.html');
      location.replace('/ecosystem/farmer.html?welcome=1');}
    catch(err){message(err.message,true)}finally{btn.disabled=false}
  });
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
})();
