(() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const invite=new URLSearchParams(location.search).get('invite')||'';
  let challenge=null;
  const message=(text,bad=false)=>{el('message').hidden=false;el('message').textContent=text;el('message').style.background=bad?'#ffeded':''};
  const api=async(path,body)=>{
    const res=await fetch('/api/v3/onboarding'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
    const data=await res.json().catch(()=>({}));
    if(!res.ok){const rid=res.headers.get('x-request-id');throw Error((typeof data.detail==='string'?data.detail:'पुन्हा प्रयत्न करा')+(rid?' · Ref '+rid:''));}
    return data;
  };
  if(!invite){message('डेअरीकडून आलेली लिंक उघडा. ही लिंक उपलब्ध नाही.',true);el('phoneForm').hidden=true;return}
  function signedIn(result){
    sessionStorage.setItem('dairyai-v3-token',result.access_token);
    // Drop the one-use secret from browser history before entering the app.
    history.replaceState(null,'','/onboarding/join.html');
    location.replace('/ecosystem/farmer.html?welcome=1');
  }
  fetch('/api/v3/onboarding/invite/preview?invite='+encodeURIComponent(invite),{cache:'no-store'})
    .then(async r=>{if(!r.ok)throw Error('ही लिंक बंद किंवा जुनी आहे. डेअरीकडून नवीन लिंक मागा.'+(r.headers.get('x-request-id')?' · Ref '+r.headers.get('x-request-id'):''));return r.json()})
    .then(data=>{
      el('welcome').textContent=`नमस्कार, ${data.farmer_name}!`;
      el('description').textContent=`${data.dairy} · तुमचा मोबाईल नंबर (${data.phone_last4} ने संपणारा) टाका.`;
      if(data.magic_link_activation||data.local_link_activation){
        el('phoneForm').hidden=true;el('localActivate').hidden=false;
        el('claimLink').dataset.endpoint=data.magic_link_activation?'/invite/activate':'/invite/local-claim';
        el('description').textContent=`${data.dairy} · ${data.farmer_name} यांचे खाते एका क्लिकमध्ये उघडा.`;
      }
    })
    .catch(err=>{message(err.message,true);el('phoneForm').hidden=true});
  el('claimLink').addEventListener('click',async e=>{
    const btn=e.currentTarget;btn.disabled=true;
    try{signedIn(await api(btn.dataset.endpoint||'/invite/activate',{invite}));}
    catch(err){message(err.message,true);btn.disabled=false;}
  });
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
      signedIn(result);}
    catch(err){message(err.message,true)}finally{btn.disabled=false}
  });
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
})();
