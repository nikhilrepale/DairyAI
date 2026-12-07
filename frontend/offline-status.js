/* DairyAI V392: one quiet offline warning; event-driven, no connectivity polling. */
(() => {
  'use strict';
  let banner;
  function ensureBanner() {
    if (!banner) {
      banner = document.createElement('div');
      banner.id = 'dairyai-offline-warning';
      banner.setAttribute('role', 'status');
      banner.setAttribute('aria-live', 'polite');
      banner.textContent = 'इंटरनेट उपलब्ध नाही. कृपया जोडणी परत आल्यावर पुन्हा प्रयत्न करा.';
      Object.assign(banner.style, {display:'none',position:'sticky',top:'0',zIndex:'10000',padding:'9px 14px',margin:'0',background:'#fff0d1',color:'#805000',borderBottom:'1px solid #e8c98a',font:'600 13px/1.45 system-ui,sans-serif',textAlign:'center'});
      document.body.prepend(banner);
    }
  }
  function update() { ensureBanner(); banner.style.display = navigator.onLine ? 'none' : 'block'; }
  window.addEventListener('offline', update);
  window.addEventListener('online', update);
  window.addEventListener('pageshow', update);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) update(); });
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', update, {once:true}); else update();
})();
