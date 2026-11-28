/* DairyAI safe PWA updates. This does not require Firebase. */
(() => {
  'use strict';
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  let pending = null;
  let activating = false;
  let lastCheck = 0;
  const collector = location.pathname === '/collector/' || location.pathname.includes('/collector.html');
  function show(worker) {
    if (!worker || !navigator.serviceWorker.controller) return;
    pending = worker;
    if (document.getElementById('dairyai-update-banner')) return;
    const banner = document.createElement('aside');
    banner.id = 'dairyai-update-banner';
    banner.setAttribute('role', 'status');
    banner.style.cssText = 'position:fixed;z-index:2147483647;bottom:calc(14px + env(safe-area-inset-bottom,0px));left:12px;right:12px;max-width:520px;margin:auto;background:#fff;color:#183629;border:2px solid #14724b;border-radius:14px;padding:14px;box-shadow:0 5px 30px #0004;font:15px system-ui,sans-serif';
    const message = document.createElement('div');
    message.textContent = 'DairyAI ची नवीन आवृत्ती उपलब्ध आहे. आधी अपूर्ण नोंदी जतन करा.';
    const button = document.createElement('button');
    button.type = 'button'; button.textContent = 'अपडेट करा';
    button.style.cssText = 'margin-top:10px;background:#14724b;color:white;border:0;border-radius:9px;padding:10px 18px;font:inherit;cursor:pointer';
    button.addEventListener('click', () => {
      if (!pending) return;
      // Collector drafts and offline submissions may be in IndexedDB. Never silently reload.
      if (collector && !confirm('अपूर्ण / ऑफलाइन दूध नोंदी आधी समक्रमित केल्या आहेत का? अपडेट केल्यावर स्क्रीन पुन्हा उघडेल.')) return;
      const active = document.activeElement;
      const editing = active && /^(INPUT|TEXTAREA|SELECT)$/.test(active.tagName) && active.value && active.value !== active.defaultValue;
      if (editing && !confirm('सध्या भरलेली माहिती जतन झाली आहे का?')) return;
      activating = true;
      button.disabled = true; button.textContent = 'अपडेट सुरू आहे…';
      pending.postMessage({type:'DAIRYAI_ACTIVATE_UPDATE'});
    });
    banner.append(message,button);
    document.body.appendChild(banner);
  }
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (activating) location.reload();
  });
  navigator.serviceWorker.ready.then(reg => {
    if (reg.waiting) show(reg.waiting);
    reg.addEventListener('updatefound', () => {
      const worker = reg.installing;
      if (!worker) return;
      worker.addEventListener('statechange', () => {
        if (worker.state === 'installed' && navigator.serviceWorker.controller) show(reg.waiting || worker);
      });
    });
    function check() {
      if (!navigator.onLine || Date.now()-lastCheck < 60000) return;
      lastCheck=Date.now();
      reg.update().catch(() => {});
      if (reg.waiting) show(reg.waiting);
    }
    check();
    window.addEventListener('focus',check);
    document.addEventListener('visibilitychange', () => {if (!document.hidden) check();});
    setInterval(check, 30*60*1000);
  }).catch(() => {});
})();
