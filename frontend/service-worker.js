const CACHE_NAME = "dairyai-shell-v544-safe-update";
const RELEASE = "544";
const SHELL_ASSETS = [
  "/farmer-migration.js", "/farmer-migration.css",
  "/device-session.js", "/install-flow.js", "/ecosystem/milk-decimal.js", "/ecosystem/entry-keypad.js", "/ecosystem/entry-keypad.css", "/ecosystem/activation-v459.css",
  "/ecosystem/branding.css",
  "/ecosystem/input-controls.css",
  "/ecosystem/bill-layout.css",
  "/ecosystem/bill-layout.js", "/ecosystem/offline-pricing.js",
  "/ecosystem/business-rules.js",
  "/ecosystem/business-rules.css",
  "/ecosystem/pwa-dialog.css",
  "/ecosystem/pwa-dialog.js",
  "/icons/brand.svg",
  "/icons/ui.svg",
  "/icons/owner-192.png",
  "/icons/owner-512.png",
  "/icons/collector-192.png",
  "/icons/collector-512.png",
  "/icons/farmer-192.png",
  "/icons/farmer-512.png",
  "/",
  "/owner/",
  "/collector/",
  "/farmer/",
  "/pwa-install.js",
  "/offline-status.js",
  "/pwa-update.js",
  "/owner/manifest.webmanifest",
  "/collector/manifest.webmanifest",
  "/farmer/manifest.webmanifest",
  "/app.js",
  "/remembered-login.js",
  "/owner-offline.js", "/finalized-bills.js", "/payout-workspace.js", "/payout-workspace.css", "/ecosystem/sync-policy.js",
  "/owner-keyboard-navigation.js",
  "/remembered-login.css",
  "/owner-mobile-v364.css",
  "/owner-adaptive.css",
  "/print-bills.js",
  "/i18n.js",
  "/styles.css",
  "/scan-review-v328.css",
  "/manifest.json",
  "/farmer-manifest.json",
  "/ecosystem/farmer.html",
  "/ecosystem/farmers.html",
  "/ecosystem/entries.html",
  "/ecosystem/owner-keyboard.js",
  "/ecosystem/entries.js",
  "/ecosystem/entries.css",
  "/ecosystem/owner.html",
  "/ecosystem/owner-desktop.js",
  "/ecosystem/owner-desktop.css",
  "/ecosystem/farmers.css",
  "/ecosystem/farmers.js",
  "/ecosystem/farmer-experience.css",
  "/ecosystem/benefits.css",
  "/ecosystem/benefits.js", "/ecosystem/report-download.js",
  "/ecosystem/farmer-landscape.svg",
  "/ecosystem/app.js",
  "/ecosystem/farmer-offline.js",
  "/onboarding/join.js",
  "/onboarding/staff.js",
  "/ecosystem/marathi-typing.js",
  "/ecosystem/styles.css",
  "/icons/icon-192.png",
  "/icons/icon-512.png",
  "/ecosystem/collector.html",
  "/ecosystem/collector-manifest.json",
  "/ecosystem/collector-fast.css",
  "/ecosystem/collector-offline.js",
  "/ecosystem/register-v486.js", "/ecosystem/register-v486.css", "/ecosystem/collector-fast.js"
];

// The new worker must have all three role shells and their startup code before
// it can activate. A failed update keeps the previous worker and cache usable.
const REQUIRED_SHELL_ASSETS = [
  "/farmer-migration.js", "/farmer-migration.css",
  "/device-session.js", "/install-flow.js", "/ecosystem/milk-decimal.js", "/ecosystem/entry-keypad.js", "/ecosystem/entry-keypad.css", "/ecosystem/activation-v459.css",
  "/ecosystem/branding.css",
  "/ecosystem/input-controls.css",
  "/ecosystem/bill-layout.css",
  "/ecosystem/bill-layout.js", "/ecosystem/offline-pricing.js",
  "/ecosystem/business-rules.js",
  "/ecosystem/business-rules.css",
  "/ecosystem/pwa-dialog.css",
  "/ecosystem/pwa-dialog.js",
  "/icons/brand.svg",
  "/icons/ui.svg",
  "/icons/owner-192.png",
  "/icons/owner-512.png",
  "/icons/collector-192.png",
  "/icons/collector-512.png",
  "/icons/farmer-192.png",
  "/icons/farmer-512.png",
  "/owner/", "/collector/", "/farmer/",
  "/owner/manifest.webmanifest", "/collector/manifest.webmanifest", "/farmer/manifest.webmanifest",
  "/app.js", "/owner-offline.js", "/finalized-bills.js", "/payout-workspace.js", "/payout-workspace.css", "/ecosystem/sync-policy.js", "/styles.css", "/pwa-update.js",
  "/owner-adaptive.css", "/owner-mobile-v364.css", "/owner-keyboard-navigation.js",
  "/remembered-login.css", "/print-bills.js", "/scan-review-v328.css", "/pwa-install.js",
  "/ecosystem/styles.css", "/ecosystem/farmer-experience.css", "/ecosystem/benefits.css", "/ecosystem/benefits.js", "/ecosystem/report-download.js", "/ecosystem/collector-fast.css",
  "/ecosystem/marathi-typing.js", "/remembered-login.js", "/offline-status.js",
  "/ecosystem/farmer.html", "/ecosystem/collector.html",
  "/ecosystem/farmers.html", "/ecosystem/farmers.css", "/ecosystem/farmers.js",
  "/ecosystem/app.js", "/ecosystem/farmer-offline.js",
  "/ecosystem/collector-offline.js", "/ecosystem/register-v486.js", "/ecosystem/register-v486.css", "/ecosystem/collector-fast.js"
];

// An interrupted connection must not leave a worker installing forever.
// Keep the deadline alive until the body has been read and verified.
async function boundedShellRequest(work,ms=25000){
  if(typeof AbortController!=='function')return work(undefined);
  const controller=new AbortController();
  const timer=setTimeout(()=>controller.abort(),ms);
  try{return await work(controller.signal);}finally{clearTimeout(timer);}
}
async function deploymentReady() {
  const version = await boundedShellRequest(async signal=>{
    const response=await fetch('/api/version',{cache:'no-store',signal});
    return response.ok?await response.json():null;
  });
  if (String(version?.pwa_release) !== RELEASE || version?.schema_ready !== true ||
      !version.offline_payload_versions?.includes(1)||!version.offline_payload_versions?.includes(2))
    throw Error('DairyAI release or database migration not yet ready');
  if(version.shell_ready!==true || !version.shell_assets)
    throw Error('DairyAI role shells not yet ready');
  return version.shell_assets;
}
async function verifyAsset(url,response,manifest){
  const expected=manifest[url];
  if(!expected)throw Error('Missing DairyAI asset digest: '+url);
  const bytes=await response.clone().arrayBuffer();
  const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('').slice(0,12);
  if(hash!==expected)throw Error('Mixed or incomplete DairyAI asset: '+url);
}

self.addEventListener("install", event => {
  // One missing optional file must not abort service-worker installation;
  // otherwise navigator.serviceWorker.ready never resolves and Firebase cannot
  // obtain a device token. Keep the other verified shell assets offline.
  event.waitUntil((async () => {
    const cache = await caches.open(CACHE_NAME);
    try {
      const manifest=await deploymentReady();
      const staged=[];
      // Bound concurrent downloads. Wait for all requests in a batch to settle
      // before rejecting an installation, so no late writes survive cleanup.
      async function stage(url,required){
        try{
          if(!required&&!manifest[url])return;
          await boundedShellRequest(async signal=>{
            const response=await fetch(url,{cache:'no-store',signal});
            if(!response.ok)throw Error('Offline shell failed: '+url+' ('+response.status+')');
            await verifyAsset(url,response,manifest);
            if(['/owner/','/collector/','/farmer/'].includes(url)&&
               !(await response.clone().text()).includes('/pwa-update.js?v='+RELEASE))
              throw Error('Mixed DairyAI role shell: '+url);
            if(url==='/pwa-update.js'&&!(await response.clone().text()).includes("const RELEASE='"+RELEASE+"'"))
              throw Error('Mixed DairyAI update manager');
            await cache.put(url,response);staged.push(url);
          });
        }catch(error){if(required)throw error;console.warn('DairyAI optional offline asset unavailable:',url,error);}
      }
      async function batches(urls,required){
        for(let i=0;i<urls.length;i+=6){
          const results=await Promise.allSettled(urls.slice(i,i+6).map(url=>stage(url,required)));
          const failure=results.find(r=>r.status==='rejected');
          if(failure)throw failure.reason;
        }
      }
      await batches(REQUIRED_SHELL_ASSETS,true);
      await batches(SHELL_ASSETS.filter(url=>!REQUIRED_SHELL_ASSETS.includes(url)),false);
      const finalManifest=await deploymentReady();
      if(staged.some(url=>finalManifest[url]!==manifest[url]))throw Error('Deployment changed during shell download');

    } catch (error) {
      await caches.delete(CACHE_NAME);
      throw error;
    }
  })());
  // Wait for all live clients to approve, or for the normal browser lifecycle.
});

async function prunePriorShells(){
  const version=key=>Number(key.match(/-v(\d+)(?:-|$)/)?.[1]||0);
  const older=(await caches.keys()).filter(key=>key.startsWith("dairyai-shell-")&&version(key)<Number(RELEASE))
    .sort((a,b)=>version(b)-version(a));
  // Only delete static shell caches, never IndexedDB or any other app cache.
  await Promise.all(older.slice(3).map(key=>caches.delete(key)));
}
self.addEventListener("activate", event => {
  event.waitUntil((async()=>{
    // A legacy tab may still need its original assets until its own controllerchange
    // guard permits reload. Retain all prior shells until clients report the new release.
    const live=await self.clients.matchAll({type:'window',includeUncontrolled:true});
    if(!live.length)await prunePriorShells();
  })());
  // Do not claim uncontrolled windows: they may be editing an older shell.
});

// Role application routes are navigation entry points, not server-rendered
// sub-pages. When offline, any in-app URL under a role scope must reopen that
// role's cached application shell so the client-side navigation can render it.
const ROLE_SHELLS = [
  { test: path => path === "/" || path === "/owner" || path.startsWith("/owner/"), shell: "/owner/" },
  { test: path => path === "/collector" || path.startsWith("/collector/"), shell: "/collector/" },
  { test: path => path === "/farmer" || path.startsWith("/farmer/"), shell: "/farmer/" },
  { test: path => path === "/ecosystem/entries.html", shell: "/ecosystem/entries.html" },
  { test: path => path === "/ecosystem/owner.html", shell: "/ecosystem/owner.html" },
  { test: path => path === "/index.html", shell: "/owner/" },
  { test: path => path === "/ecosystem/farmers.html", shell: "/ecosystem/farmers.html" },
  { test: path => path === "/ecosystem/collector.html", shell: "/ecosystem/collector.html" },
  { test: path => path === "/ecosystem/farmer.html", shell: "/ecosystem/farmer.html" }
];

function roleShellFor(path) {
  return ROLE_SHELLS.find(item => item.test(path))?.shell || null;
}

self.addEventListener("fetch", event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== "GET" || url.origin !== self.location.origin ||
      request.headers.has("Authorization")) return;

  // Release-pinned navigations: preserve a consistent installed app shell
  // online and offline. Never cache API
  // responses or authenticated data as HTML navigation documents.
  if (request.mode === "navigate") {
    // A private invitation must always be fetched, never replaced by a cached shell.
    if (["/farmer/activate","/owner/activate","/collector/activate","/onboarding/staff.html","/onboarding/join.html"].includes(url.pathname) || url.searchParams.has("invite")) return;
    const shellPath = roleShellFor(url.pathname);
    if (!shellPath) return;
    event.respondWith((async () => {
      const cache = await caches.open(CACHE_NAME);
      // Keep the HTML and scripts from the same installed release. Update only
      // through the service worker install/activate lifecycle.
      const cached = await cache.match(shellPath) || await cache.match(url.pathname);
      if (cached) return cached;
      try { return await fetch(request, {cache:'no-store'}); }
      catch (_) {
        return new Response("हे पान ऑफलाइन उपलब्ध नाही. इंटरनेट जोडून पुन्हा प्रयत्न करा.", {
          status: 503, headers: { "Content-Type": "text/plain; charset=utf-8" }
        });
      }
    })());
    return;
  }

  if (!SHELL_ASSETS.includes(url.pathname)) return;
  event.respondWith((async()=>{
    const requested=url.searchParams.get('v');
    if(requested && /^\d+$/.test(requested) && requested!==RELEASE && Number(requested)<Number(RELEASE)){
      // An old window must not receive newer code just because its worker changed.
      const prior=(await caches.keys()).find(key=>key.startsWith('dairyai-shell-v'+requested+'-')||key==='dairyai-shell-v'+requested);
      if(prior){
        const old=await caches.open(prior);
        const hit=await old.match(request)||await old.match(url.pathname);
        if(hit)return hit;
      }
      return new Response('Reopen DairyAI to load this version.',{status:503});
    }
    // A newer versioned asset must not be served out of this older shell.
    if(requested&&/^\d+$/.test(requested)&&Number(requested)>Number(RELEASE)){
      try{return await fetch(request,{cache:'no-store'});}
      catch{return new Response('New DairyAI shell not available yet.',{status:503});}
    }
    const cache=await caches.open(CACHE_NAME);
    const hit=await cache.match(request) || await cache.match(url.pathname);
    if(hit)return hit;
    return fetch(request, {cache: "no-cache"}).then(response => {
    if (response.status>=500) throw new Error("Asset unavailable");
    if (response.ok && response.type === "basic") {
      const copy = response.clone();
      event.waitUntil(caches.open(CACHE_NAME).then(cache => cache.put(request, copy)));
    }
    return response;
  }).catch(async () => {
    const cached = await (await caches.open(CACHE_NAME)).match(request);
    if (cached) return cached;
    return new Response("DairyAI लोड करण्यासाठी इंटरनेटशी पुन्हा जोडणी करा.", {
      status: 503, headers: {"Content-Type": "text/plain; charset=utf-8"}
    });
  });})());
});

// Firebase must be configured synchronously during service-worker evaluation.
// The previous asynchronous fetch() initialized messaging after the worker had
// already started, which could miss background push delivery.
try {
  importScripts('/api/v3/push/sw-config.js');
  if (self.DAIRYAI_FIREBASE_CONFIG && self.DAIRYAI_FIREBASE_CONFIG.appId) {
    importScripts('https://www.gstatic.com/firebasejs/10.14.1/firebase-app-compat.js',
                  'https://www.gstatic.com/firebasejs/10.14.1/firebase-messaging-compat.js');
    firebase.initializeApp(self.DAIRYAI_FIREBASE_CONFIG);
    firebase.messaging();
  }
} catch (err) {
  console.warn('Firebase web push not initialized: check config/HTTPS/SDK connection', err);
}
self.addEventListener('notificationclick', event => {
  event.notification.close();
  const id=String(event.notification.data?.notice_id||'');
  const notice=/^\d+$/.test(id)?id:'';
  const url='/farmer/?inbox=1'+(notice?'&notice='+encodeURIComponent(notice):'');
  event.waitUntil(clients.matchAll({type:'window',includeUncontrolled:true}).then(async windows=>{
    const existing=windows.find(w=>w.url.includes('/farmer/')||w.url.includes('/ecosystem/farmer.html'));
    if(existing){await existing.focus();existing.postMessage({type:'DAIRYAI_OPEN_INBOX',notice_id:notice});return;}
    return clients.openWindow(url);
  }));
});

// A stopped, editing or unknown client is a veto (no reply = no approval).
// v453-v464 have no PREPARE_UPDATE listener. Their explicit guarded activation
// message is a vote from that one window only; never assume other tabs are safe.
let coordinating = false;
function askClient(client,id) {
  return new Promise(resolve=>{
    const channel=new MessageChannel();
    const done=ok=>{clearTimeout(timer);channel.port1.close();resolve(ok);};
    const timer=setTimeout(()=>done(false),6000);
    channel.port1.onmessage=e=>done(e.data?.id===id&&e.data?.ok===true);
    try{client.postMessage({type:'DAIRYAI_PREPARE_UPDATE',protocol:1,id},[channel.port2]);}
    catch{done(false);}
  });
}
function participatesInUpdate(client){
  // The version/health JSON tabs have no app state or update listener. They
  // must not veto a role update. Unknown windows remain conservative vetoes.
  try{
    const url=new URL(client.url);
    if(url.origin!==self.location.origin)return true;
    // These network-only screens never load the role update manager or use
    // its durable entry registers. They cannot vote and must not veto an
    // otherwise safe activation. They are not navigated/reloaded by the update.
    const networkOnly=['/api/version','/api/health','/healthz','/docs','/redoc','/openapi.json',
      '/platform-admin','/platform-admin/','/platform-admin/index.html',
      '/owner/activate','/collector/activate','/farmer/activate',
      '/onboarding/staff.html','/onboarding/join.html'];
    return !networkOnly.includes(url.pathname);
  }catch{return true;}
}
async function coordinateUpdate(legacySource=null){
  if(coordinating)return;
  coordinating=true;
  let windows=[],approved=false;
  const id=Date.now()+'-'+Math.random();
  const live=async()=>(await self.clients.matchAll({type:'window',includeUncontrolled:true})).filter(participatesInUpdate);
  try{
    windows=await live();
    if(!windows.length)return;
    // Only an actual live same-origin legacy role window can use this bridge.
    // Keep it single-window: unlike modern clients it cannot freeze its input
    // by protocol or attest that another old window is idle.
    if(legacySource && (windows.length!==1 || windows[0].id!==legacySource.id ||
        windows[0].url!==legacySource.url))return;
    const votes=await Promise.all(windows.map(client=>
      legacySource&&client.id===legacySource.id ? true : askClient(client,id)));
    if(!votes.every(Boolean))return;
    const current=await live();
    const original=new Set(windows.map(w=>w.id));
    if(current.length!==windows.length||current.some(w=>!original.has(w.id)))return;
    if(legacySource&&current[0].url!==legacySource.url)return;
    // Clients have frozen new input and rechecked their durable stores.
    await self.skipWaiting();approved=true;
  }finally{
    if(!approved)for(const client of windows)try{client.postMessage({type:'DAIRYAI_RELEASE_UPDATE',id});}catch{}
    coordinating=false;
  }
}
function legacyRoleClient(source){
  if(source?.type!=='window'||!source.id||!source.url)return false;
  try{
    const url=new URL(source.url);
    const shell=roleShellFor(url.pathname);
    return url.origin===self.location.origin && !url.searchParams.has('invite') &&
      !/\/activate\/?$/.test(url.pathname) &&
      ['/owner/','/farmer/','/collector/','/ecosystem/farmer.html','/ecosystem/collector.html'].includes(shell);
  }catch{return false;}
}
// Once every living window has loaded the new release, old static caches can
// be bounded again. A missing report is deliberately treated as an old window.
const currentClients=new Set();
async function confirmCurrentClient(source){
  currentClients.add(source.id);
  const windows=(await self.clients.matchAll({type:'window',includeUncontrolled:true})).filter(participatesInUpdate);
  const live=new Set(windows.map(w=>w.id));
  for(const id of currentClients)if(!live.has(id))currentClients.delete(id);
  if(windows.length&&windows.every(w=>currentClients.has(w.id)))await prunePriorShells();
}
self.addEventListener('message',event=>{
  if(event.data?.type==='DAIRYAI_ACTIVE_RELEASE'){
    event.ports?.[0]?.postMessage({release:RELEASE});
    return;
  }
  if(event.data?.type==='DAIRYAI_REQUEST_SAFE_UPDATE'&&event.data.protocol===1)
    event.waitUntil(coordinateUpdate());
  else if(event.data?.type==='DAIRYAI_ACTIVATE_UPDATE'&&legacyRoleClient(event.source))
    event.waitUntil(coordinateUpdate(event.source));
  else if(event.data?.type==='DAIRYAI_CLIENT_READY'&&String(event.data.release)===RELEASE&&legacyRoleClient(event.source))
    event.waitUntil(confirmCurrentClient(event.source));
});
