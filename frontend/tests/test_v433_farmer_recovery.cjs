'use strict';
const test=require('node:test'), assert=require('node:assert/strict'),fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
const read=file=>fs.readFileSync(path.resolve(__dirname,'..',file),'utf8');
const KEY='dairyai-farmer-auth-change',TOKEN='dairyai-farmer-token',OFFLINE='dairyai-farmer-offline-session';
const identity={role:'FARMER',dairy:'Fixture Dairy',dairy_id:1,user_id:2,farmer_id:3,name:'Farmer',dairy_phone:'9876543210'};
const store=(values=new Map())=>({getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k),values});
const settle=()=>new Promise(r=>setTimeout(r,20));
function fixture({local=store(),session=store(),refreshStatus=200,migrateStatus=401,online=true,logoutStatus=200,locks}={}){
  const elements=new Map(),calls=[],events={},docEvents={};let reloads=0,navigated='';
  const el=id=>{if(!elements.has(id))elements.set(id,{id,innerHTML:'',textContent:'',value:'',style:{},hidden:false,
    listeners:{},addEventListener(k,f){this.listeners[k]=f},setAttribute(){},classList:{add(){},remove(){},toggle(){}},
    querySelector:()=>null,querySelectorAll:()=>[],remove(){},append(){},isConnected:true});return elements.get(id)};
  const root=el('app');root.querySelector=sel=>el(sel.slice(1));
  const document={body:{dataset:{view:'farmer'}},visibilityState:'visible',readyState:'complete',hidden:false,
    getElementById:el,querySelector:()=>null,querySelectorAll:()=>[],addEventListener(k,f){docEvents[k]=f},createElement:()=>el('created')};
  const window={isSecureContext:false,addEventListener(k,f){events[k]=f},scrollTo(){},
    DairyAIFarmerOffline:{getFresh:async()=>undefined,get:async()=>undefined,put:async()=>true,clearScope:async()=>true}};
  let currentRefresh=refreshStatus;
  const res=(status,value)=>({ok:status>=200&&status<300,status,headers:{get:()=>null},json:async()=>value});
  const fetch=async url=>{calls.push(url);
    if(url==='/api/auth/device-session/farmer/logout')return res(200,{ok:true});
    if(url==='/api/auth/device-session/farmer/passwordless')return res(migrateStatus,{role:'FARMER',access_token:'migrated-test-token'});
    if(url.includes('/session/logout'))return res(logoutStatus,{ok:true});
    if(url.includes('/session/refresh'))return res(currentRefresh,{role:'FARMER',access_token:'fresh-test-token'});
    if(url==='/api/v3/me')return res(200,identity);
    if(url.startsWith('/api/v3/farmer/dashboard?'))return res(200,{collections:{rows:[]},summary:{litres:'0'},profile:{name:'Farmer',code:'3'},finance:{available:false},finalized_bills:[]});
    if(url==='/api/v3/farmer/bill-history')return res(200,{bills:[]});
    throw Error('Unexpected request '+url);
  };
  vm.runInNewContext(read('ecosystem/app.js'),{document,window,navigator:{onLine:online,userAgent:'test',locks},
    sessionStorage:session,localStorage:local,fetch,console,Intl,Date,Promise,URLSearchParams,URL,location:{search:'',pathname:'/farmer/',origin:'https://example.test',reload(){reloads++},assign(url){navigated=url}},
    history:{replaceState(){}},confirm:()=>true,setTimeout,clearTimeout});
  return {root,el,local,session,calls,events,docEvents,get reloads(){return reloads},get navigated(){return navigated},setRefresh:v=>currentRefresh=v};
}
test('expired cookie: actionable link request, no raw 401 or futile retry',async()=>{
  const f=fixture({refreshStatus:401});await settle();
  assert.deepEqual(f.calls,['/api/v3/onboarding/session/refresh','/api/auth/device-session/farmer/passwordless']);
  assert.match(f.root.innerHTML,/WhatsApp वर नवीन लिंक मागवा/);
  assert.doesNotMatch(f.root.innerHTML,/401|Ref |farmerRetry|PIN|type="password"/);
});
test('old v459 device session upgrades automatically, no PIN screen',async()=>{
  const f=fixture({refreshStatus:401,migrateStatus:200});await settle();
  assert.equal(f.session.getItem(TOKEN),'migrated-test-token');
  assert.match(f.root.innerHTML,/Farmer/);
  assert.doesNotMatch(f.root.innerHTML,/PIN|type="password"/);
});
test('temporary outage: retry restores shared-cookie session',async()=>{
  const f=fixture({refreshStatus:503});await settle();
  assert.match(f.root.innerHTML,/farmerRetry/);
  f.setRefresh(200);f.el('farmerRetry').listeners.click();await settle();
  assert.match(f.root.innerHTML,/Farmer/);
  assert.equal(f.calls.filter(u=>u.includes('/session/refresh')).length,2);
});
test('logout writes durable marker, removes local session, prevents refresh loop; new link wakes existing app',async()=>{
  const local=store(),session=store(new Map([[TOKEN,'old-token']]));
  const f=fixture({local,session});await settle();
  await f.el('farmerLogout').onclick();
  assert.ok(local.getItem(KEY).startsWith('logout:'));
  assert.equal(session.getItem(TOKEN),null);assert.equal(local.getItem(OFFLINE),null);
  assert.match(f.root.innerHTML,/https:\/\/wa\.me\/919876543210/);
  assert.equal(f.calls.filter(u=>u.includes('/session/logout')).length,1);
  const reopen=fixture({local,session});await settle();assert.deepEqual(reopen.calls,[]);
  local.setItem(KEY,'activation:next');
  reopen.events.storage({key:KEY});
  assert.equal(reopen.reloads,1);
  session.setItem(TOKEN,'obsolete-token');
  session.setItem(KEY,'logout:prior');
  const restored=fixture({local,session});await settle();
  assert.equal(restored.calls[0],'/api/v3/onboarding/session/refresh');
  assert.equal(session.getItem(TOKEN),'fresh-test-token');
});
test('failed server logout still closes locally, does not claim server confirmation',async()=>{
  const f=fixture({session:store(new Map([[TOKEN,'old-token']])),logoutStatus:503});await settle();
  await f.el('farmerLogout').onclick();
  assert.match(f.el('farmerLogoutNotice').textContent,/पुष्टी झाली नाही/);
  assert.ok(f.local.getItem(KEY).startsWith('logout:'));
  const again=fixture({local:f.local,session:f.session});await settle();assert.deepEqual(again.calls,[]);
});
test('queued logout never revokes a cookie obtained by a newer activation',async()=>{
  let release;const locks={request:(_name,work)=>new Promise(resolve=>{release=async()=>resolve(await work())})};
  const f=fixture({session:store(new Map([[TOKEN,'old-token']])),locks});await settle();
  const logout=f.el('farmerLogout').onclick();
  f.local.setItem(KEY,'activation:newer');f.events.storage({key:KEY});
  assert.equal(f.reloads,1);await release();await logout;
  assert.ok(!f.calls.some(u=>u.includes('/session/logout')));
});
test('new invitation delegates to the common installed-app flow and resets the account revision',async()=>{
 const local=store(new Map([[KEY,'logout:old']])),session=store();let target;
 const window={DairyAIActivation:{invitation(role,invite){target=[role,invite]}}};
 vm.runInNewContext(read('onboarding/join.js'),{window,URLSearchParams,location:{pathname:'/farmer/activate',search:'?invite=fixture'}});
 assert.deepEqual(target,['farmer','fixture']);
 const win={};vm.runInNewContext(read('install-flow.js'),{window:win,localStorage:local,sessionStorage:session});
 win.DairyAIActivation.save('farmer',{access_token:'fresh-test-token'});
 assert.equal(session.getItem(TOKEN),'fresh-test-token');assert.ok(local.getItem(KEY).startsWith('activation:'));
 assert.equal(session.getItem(KEY),local.getItem(KEY));
 const manifest=JSON.parse(read('ecosystem/farmer-manifest.json'));
 assert.equal(manifest.id,'/ecosystem/farmer.html');assert.equal(manifest.start_url,'/farmer/');
});
test('installed farmer should not receive an install dialog after new invite',()=>{
  let shown=0;
  vm.runInNewContext(read('pwa-install.js'),{
    document:{readyState:'complete',body:{}},
    localStorage:store(),
    navigator:{userAgent:'Android'},window:{matchMedia:()=>({matches:true}),addEventListener(){},DairyAIPrompt:{roleFor:()=> 'farmer',open(){shown++;}}},
    location:{pathname:'/farmer/',search:'?welcome=1'},URLSearchParams
  });
  assert.equal(shown,0);
});

test('existing icon can activate a pasted link without switching browser or accepting another origin',async()=>{
 const f=fixture({local:store(new Map([[KEY,'logout:old']]))});await settle();
 const submit=()=>f.el('farmerRecoveryLink').onsubmit({preventDefault(){}});
 f.el('farmerInviteInput').value='https://other.test/farmer/activate?invite=ABCDEFGHIJKLMNOPQRST';submit();
 assert.equal(f.navigated,'');assert.equal(f.el('farmerInviteError').hidden,false);
 f.el('farmerInviteInput').value='https://example.test/onboarding/join.html?invite=ABCDEFGHIJKLMNOPQRST';submit();
 assert.equal(f.navigated,'/farmer/activate?invite=1#invite=ABCDEFGHIJKLMNOPQRST');
 f.el('farmerInviteInput').value='https://example.test/farmer/activate?invite=1#invite=ZYXWVUTSRQPONMLKJIHG';submit();
 assert.equal(f.navigated,'/farmer/activate?invite=1#invite=ZYXWVUTSRQPONMLKJIHG');
});
test('service worker never intercepts private activation navigations or new public referral assets',async()=>{
 const listeners={};
 vm.runInNewContext(read('service-worker.js'),{URL,console,importScripts(){},
   self:{location:{origin:'https://example.test'},addEventListener(k,f){listeners[k]=f}},
   caches:{open:async()=>({match:async()=>({status:200})})}});
 function intercept(path,mode='navigate'){
   let hit=null;listeners.fetch({request:{url:'https://example.test'+path,method:'GET',mode,headers:{has:()=>false}},respondWith:p=>hit=p});
   return hit;
 }
 assert.equal(intercept('/farmer/activate?invite=secret'),null);
 assert.equal(intercept('/farmer/?invite=secret'),null);
 assert.equal(intercept('/owner/activate'),null);
 assert.equal(intercept('/collector/activate'),null);
 assert.equal(intercept('/onboarding/staff.html'),null);
 assert.equal(intercept('/onboarding/pwa-install.js','cors'),null);
 assert.equal(intercept('/onboarding/join.html?invite=secret'),null);
 assert.equal(intercept('/ref-assets/benefits-v433.js','cors'),null);
 assert.equal((await intercept('/farmer/')).status,200);
});
