/* One small, role-aware install invitation. Never auto-installs or redirects.
 * The browser owns install consent; iOS/manual installs receive clear help. */
(()=>{'use strict';
  const choices={
    owner:{path:'/owner/',label:'डेअरी मालक',name:'DairyAI मालक'},
    collector:{path:'/collector/',label:'दूध संकलक',name:'DairyAI संकलक'},
    farmer:{path:'/farmer/',label:'शेतकरी',name:'माझी डेअरी'}
  };
  const path=location.pathname;
  const role=path.startsWith('/owner/')||path==='/'?'owner':
    path.startsWith('/collector/')||path==='/ecosystem/collector.html'?'collector':
    path.startsWith('/farmer/')||path==='/ecosystem/farmer.html'?'farmer':null;
  if(!role)return;
  const choice=choices[role],canonical=path===choice.path;
  const installed=()=>!!(window.matchMedia?.('(display-mode: standalone)').matches||
      window.matchMedia?.('(display-mode: fullscreen)').matches||navigator.standalone===true);
  if(installed()){if(role==='farmer')localStorage.setItem('dairyai-farmer-installed','1');return;}
  const params=new URLSearchParams(location.search);
  const force=params.has('welcome')||params.has('install');
  // An activated farmer never receives a manual reinstall banner. Only an
  // actual browser install event (first install) or explicit install request.
  const farmerFirst=role==='farmer'&&!params.has('install');
  if(farmerFirst&&localStorage.getItem('dairyai-farmer-installed')==='1')return;
  const dismissKey='dairyai-install-dismissed-'+role;
  if(!force&&localStorage.getItem(dismissKey)==='1')return;
  let installEvent=null,card=null;
  if(canonical){
    window.addEventListener('beforeinstallprompt',event=>{
      event.preventDefault();installEvent=event;
      if(farmerFirst&&!card)show();
      if(card){const b=card.querySelector('[data-pwa-install]');if(b)b.textContent='✓ ॲप इन्स्टॉल करा';}
    });
  }
  window.addEventListener('appinstalled',()=>{
    installEvent=null;
    localStorage.removeItem(dismissKey);
    if(role==='farmer')localStorage.setItem('dairyai-farmer-installed','1');
    card?.remove();card=null;
  });

  function manualHelp(){
    if(!window.isSecureContext)return 'ॲप इन्स्टॉल करण्यासाठी HTTPS पत्ता वापरा.';
    if(/iPhone|iPad|iPod/i.test(navigator.userAgent))
      return 'iPhone/iPad: ही लिंक Safari मध्ये उघडा → Share (↑) → Add to Home Screen. WhatsApp मधील ब्राउझरमधून आधी Safari उघडा.';
    if(/Android/i.test(navigator.userAgent))
      return 'Android: Chrome मध्ये उघडा → ⋮ मेनू → Install app / Add to Home screen. WhatsApp मधील ब्राउझरमधून Chrome उघडा.';
    return 'Windows/Mac/Linux: Chrome किंवा Edge मधील ॲप इन्स्टॉल चिन्ह / ⋮ मेनू वापरा. Edge मध्ये Apps → Install this site as an app उपलब्ध असू शकते.';
  }
  function target(){
    const url=new URL(choice.path,location.origin);
    url.searchParams.set('install','1');
    const dairy=params.get('dairy_code');
    if(dairy)url.searchParams.set('dairy_code',dairy);
    // A WhatsApp activation may carry a non-secret account handoff. Preserve
    // it when redirecting to the installable role-specific path.
    if(String(location.hash||'').startsWith('#dairyai_account='))url.hash=location.hash;
    return url.pathname+url.search+url.hash;
  }
  async function tryInstall(button,help){
    if(!canonical){location.assign(target());return;}
    if(installEvent){
      const event=installEvent;installEvent=null;
      button.disabled=true;
      try{
        await event.prompt();
        const choiceResult=await event.userChoice;
        if(choiceResult?.outcome==='accepted'){
          card?.remove();card=null;return;
        }
      }catch(_error){/* Installation can be unavailable after a browser update. */}
      finally{button.disabled=false;}
    }
    help.hidden=false;help.textContent=manualHelp();
  }
  function show(){
    if(installed()||card||!document.body)return;
    card=document.createElement('aside');
    card.id='dairyai-role-install';
    card.setAttribute('role','region');
    card.setAttribute('aria-label','ॲप इन्स्टॉल करा');
    card.style.cssText='position:fixed;z-index:2147483000;bottom:calc(14px + env(safe-area-inset-bottom,0px));right:12px;left:12px;max-width:420px;margin-left:auto;background:#fff;color:#173e28;border:1px solid #b8dbc5;border-radius:15px;padding:15px;box-shadow:0 9px 36px #09251a36;font:14px/1.5 system-ui,sans-serif';
    const title=document.createElement('strong');title.textContent='📲 '+choice.name+' — मोबाइल / डेस्कटॉपवर ठेवा';
    const detail=document.createElement('p');detail.style.margin='6px 0 11px';
    detail.textContent='एकदाच इन्स्टॉल करा. '+choice.label+' ॲप स्वतंत्र उघडेल; इतर DairyAI ॲप्सही याच डिव्हाइसवर ठेवता येतात.';
    const actions=document.createElement('div');actions.style.cssText='display:flex;gap:8px;align-items:center;flex-wrap:wrap';
    const button=document.createElement('button');button.type='button';button.dataset.pwaInstall='1';
    button.textContent=canonical?'ॲप इन्स्टॉल करा':'इन्स्टॉल पान उघडा';
    button.style.cssText='border:0;background:#09693e;color:#fff;border-radius:9px;padding:10px 13px;font:inherit;font-weight:700;cursor:pointer';
    const later=document.createElement('button');later.type='button';later.textContent='नंतर';
    later.style.cssText='border:1px solid #c8dbcf;background:#fff;color:#375b46;border-radius:9px;padding:10px 13px;font:inherit;cursor:pointer';
    const help=document.createElement('p');help.hidden=true;help.setAttribute('role','status');
    help.style.cssText='background:#f0f7f2;padding:10px;border-radius:9px;margin:11px 0 0';
    button.addEventListener('click',()=>{void tryInstall(button,help);});
    later.addEventListener('click',()=>{localStorage.setItem(dismissKey,'1');card?.remove();card=null;});
    actions.append(button,later);card.append(title,detail,actions,help);document.body.append(card);
  }
  if(farmerFirst&&!(params.has('welcome')&&/iPhone|iPad|iPod/i.test(navigator.userAgent)))return;
  if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',show,{once:true});
  else show();
})();
