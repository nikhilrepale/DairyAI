(() => {
  'use strict';
  const el=id=>document.getElementById(id);
  const invite=new URLSearchParams(location.search).get('invite')||'';
  const message=(text,bad=false)=>{el('message').hidden=false;el('message').textContent=text;el('message').style.background=bad?'#ffeded':''};
  const api=async(path,body)=>{
    const res=await fetch('/api/v3/onboarding'+path,{method:'POST',credentials:'same-origin',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),cache:'no-store'});
    const data=await res.json().catch(()=>({}));
    if(!res.ok)throw Object.assign(Error(res.status===401||res.status===403||res.status===404?'ही लिंक जुनी आहे. डेअरीकडून नवीन लिंक मागा.':'खाते उघडता आले नाही. पुन्हा प्रयत्न करा.'),{status:res.status});
    return data;
  };
  if(invite&&location.pathname==='/onboarding/join.html'&&typeof location.replace==='function'){location.replace('/farmer/activate?invite='+encodeURIComponent(invite));return;}
  if(!invite){message('डेअरीकडून आलेली वैयक्तिक लिंक उघडा. ही लिंक उपलब्ध नाही.',true);return}
  function signedIn(result){
    const key='dairyai-farmer-auth-change';
    const returning=!!(localStorage.getItem?.(key)||localStorage.getItem?.('dairyai-farmer-offline-session')||localStorage.getItem?.('dairyai-farmer-installed'));
    localStorage.removeItem('dairyai-farmer-offline-session');
    sessionStorage.removeItem('dairyai-farmer-offline-session');
    sessionStorage.setItem('dairyai-farmer-token',result.access_token);
    // Drop the one-use secret from browser history before entering the app.
    const revision='activation:'+Date.now()+':'+Math.random().toString(36).slice(2);
    sessionStorage.setItem(key,revision);localStorage.setItem?.(key,revision);
    history.replaceState(null,'','/farmer/');
    return returning?'/farmer/':'/farmer/?welcome=1';
  }
  fetch('/api/v3/onboarding/invite/preview?invite='+encodeURIComponent(invite),{cache:'no-store'})
    .then(async r=>{if(!r.ok)throw Error(r.status===404||r.status===401?'ही लिंक बंद किंवा जुनी आहे. डेअरीकडून नवीन लिंक मागा.':'इंटरनेट तपासून ही लिंक पुन्हा उघडा.');return r.json()})
    .then(data=>{
      el('welcome').textContent=`नमस्कार, ${data.farmer_name}!`;
      if(!data.magic_link_activation&&!data.local_link_activation)
        throw Error('खाते सुरू करण्यासाठी डेअरीशी संपर्क साधा.');
      el('localActivate').hidden=false;
      window.DairyAIInstall?.activationReady('farmer');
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
      const activate=async()=>{const result=await api(btn.dataset.endpoint||'/invite/activate',{invite});
        if(!result.access_token)throw Error('खाते सुरू झाले नाही. पुन्हा प्रयत्न करा.');
        return result;};
      // Give the one-time Android prompt a chance to finish before navigating.
      // A dismissed prompt must never stop the farmer from activating the account.
      const complete=async()=>{
        const destination=signedIn(await activate());
        let waitTimer;
        try{await Promise.race([notificationPermission,new Promise(resolve=>{waitTimer=setTimeout(resolve,12000)})]);}
        finally{clearTimeout(waitTimer)}
        location.replace(destination);
      };
      if(navigator.locks?.request)await navigator.locks.request('dairyai-farmer-refresh',complete);else await complete();
    }
    catch(err){message(err.message,true);btn.disabled=false;}
  });
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/service-worker.js').catch(()=>{});
})();
