(() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const invite=new URLSearchParams(location.search).get('invite')||'';
  const message=(text,bad=false)=>{el('message').hidden=false;el('message').textContent=text;el('message').style.background=bad?'#ffeded':''};
  const api=async(path,body)=>{
    const res=await fetch('/api/v3/onboarding'+path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
    const data=await res.json().catch(()=>({}));
    if(!res.ok){const rid=res.headers.get('x-request-id');throw Error((typeof data.detail==='string'?data.detail:'पुन्हा प्रयत्न करा')+(rid?' · Ref '+rid:''));}
    return data;
  };
  if(!invite){message('डेअरीकडून आलेली वैयक्तिक लिंक उघडा. ही लिंक उपलब्ध नाही.',true);return}
  function signedIn(result){
    localStorage.removeItem('dairyai-farmer-offline-session');
    sessionStorage.removeItem('dairyai-farmer-offline-session');
    sessionStorage.setItem('dairyai-farmer-token',result.access_token);
    // Drop the one-use secret from browser history before entering the app.
    history.replaceState(null,'','/onboarding/join.html');
    location.replace('/farmer/?welcome=1');
  }
  fetch('/api/v3/onboarding/invite/preview?invite='+encodeURIComponent(invite),{cache:'no-store'})
    .then(async r=>{if(!r.ok)throw Error('ही लिंक बंद किंवा जुनी आहे. डेअरीकडून नवीन लिंक मागा.'+(r.headers.get('x-request-id')?' · Ref '+r.headers.get('x-request-id'):''));return r.json()})
    .then(data=>{
      el('welcome').textContent=`नमस्कार, ${data.farmer_name}!`;
      if(!data.magic_link_activation&&!data.local_link_activation)
        throw Error('WhatsApp लिंक सक्रियता सर्व्हरवर उपलब्ध नाही. PUBLIC_APP_BASE_URL हा HTTPS पत्ता आहे का ते डेअरीला तपासायला सांगा.');
      el('localActivate').hidden=false;
      el('claimLink').dataset.endpoint=data.magic_link_activation?'/invite/activate':'/invite/local-claim';
      el('description').textContent=`${data.dairy} · ${data.farmer_name} यांचे खाते एका क्लिकमध्ये उघडा. दूध नोंदींच्या फोनवरील सूचनांसाठी Android एकदाच परवानगी विचारेल.`;
    })
    .catch(err=>{message(err.message,true);el('localActivate').hidden=true});
  el('claimLink').addEventListener('click',async e=>{
    const btn=e.currentTarget;btn.disabled=true;
    // Android/Chrome only permits a notification prompt from a real user gesture.
    // The existing "activate account" tap is that gesture: no separate push button.
    // Installing a PWA never grants notification permission automatically.
    let notificationPermission=Promise.resolve('unavailable');
    if(window.isSecureContext&&'Notification' in window&&Notification.permission==='default'){
      try{notificationPermission=Promise.resolve(Notification.requestPermission()).catch(()=> 'default')}
      catch(_error){notificationPermission=Promise.resolve('default')}
    }
    try{
      const result=await api(btn.dataset.endpoint||'/invite/activate',{invite});
      // Give the one-time Android prompt a chance to finish before navigating.
      // A dismissed prompt must never stop the farmer from activating the account.
      let waitTimer;
      try{await Promise.race([notificationPermission,new Promise(resolve=>{waitTimer=setTimeout(resolve,12000)})]);}
      finally{clearTimeout(waitTimer)}
      signedIn(result);
    }
    catch(err){message(err.message,true);btn.disabled=false;}
  });
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
})();
