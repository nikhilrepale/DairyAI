const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

async function activateWithoutPin({standalone=true,body={}}={}) {
  const log=[],store=new Map();let destination='';
  const window={matchMedia:()=>({matches:standalone})};
  vm.runInNewContext(read('frontend/install-flow.js'),{window,
    navigator:{onLine:true},location:{replace(url){destination=url}},sessionStorage:{setItem(k,v){store.set(k,v)},removeItem(){}},
    localStorage:{setItem(){},removeItem(){}},fetch:async (url,options)=>{assert.equal(url,'/api/auth/install/farmer/claim');assert.deepEqual(JSON.parse(options.body),body);log.push('claim');return {ok:true,json:async()=>({access_token:'test-token',role:'FARMER'})}}});
  const host={innerHTML:''};
  assert.equal(await window.DairyAIActivation.check(host,'farmer'),true);
  assert.equal(host.innerHTML,'');assert.equal(destination,'/farmer/?welcome=1');assert.equal(store.get('dairyai-farmer-token'),'test-token');return log;
}
test('installed farmer automatically claims the verified cookie without asking for PIN or notification permission',async()=>{
  assert.deepEqual(await activateWithoutPin(),['claim']);
});

test('farmer has no separate notification enable button, and registration is automatic after permission',()=>{
  const app=read('frontend/ecosystem/app.js');
  assert.doesNotMatch(app,/farmerEnablePush|dairyai-fcm-asked/);
  assert.match(app,/if\(!demo\)void initFarmerPush\(\)/);
  assert.match(app,/Notification\.permission==='granted'/);
  assert.match(app,/navigator\.serviceWorker\.ready,15000/);
  assert.match(app,/\.getToken\(\{/);
  assert.match(app,/api\('\/api\/v3\/push\/token','POST',\{token\}\)/);
  assert.match(app,/सूचना नोंदणी अयशस्वी/);
  assert.match(app,/Notification\.requestPermission\(\)/);
});

test('V386 advertises a new PWA version to installed clients',()=>{
  assert.match(read('backend/app/main.py'),/'pwa_release': RELEASE/);
  assert.match(read('frontend/pwa-update.js'),new RegExp("RELEASE='"+release+"'"));
  assert.match(read('frontend/service-worker.js'),new RegExp('dairyai-shell-v'+release+'-'));
  assert.doesNotMatch(read('frontend/service-worker.js'),/cache\.addAll\(SHELL_ASSETS\)/);
  assert.match(read('frontend/ecosystem/farmer.html'),asset('app.js'));
});

test('one missing optional cached asset does not prevent service worker from installing',async()=>{
  const listeners=new Map(),cached=[],{webcrypto,createHash}=require('node:crypto');
  const manifest={},files={'/owner/':'index.html','/collector/':'ecosystem/collector.html','/farmer/':'ecosystem/farmer.html'};
  const keys={'/owner/':'owner_html','/collector/':'collector_html','/farmer/':'farmer_html','/app.js':'owner_dashboard','/owner-offline.js':'owner_offline','/owner-adaptive.css':'owner_adaptive_css','/pwa-update.js':'update_manager','/ecosystem/collector-fast.js':'collector_login','/ecosystem/collector-offline.js':'collector_offline','/ecosystem/app.js':'farmer_dashboard','/ecosystem/sync-policy.js':'sync_policy'};
  const file=url=>read('frontend/'+(files[url]||url.slice(1)));
  for(const [url,key] of Object.entries(keys))manifest[key]=createHash('sha256').update(file(url)).digest('hex').slice(0,12);
  const worker={addEventListener(name,callback){listeners.set(name,callback)}};
  vm.runInNewContext(read('frontend/service-worker.js'),{
    self:worker,Promise,console:{warn(){}},crypto:webcrypto,Uint8Array,
    caches:{open:async()=>({put:async(url)=>cached.push(url)}),delete:async()=>{}},
    fetch:async(url)=>{
      if(url==='/api/version')return {ok:true,json:async()=>({pwa_release:release,schema_ready:true,offline_payload_versions:[1,2],assets:manifest})};
      if(url==='/icons/icon-512.png')throw Error('optional offline asset unavailable');
      return new Response(keys[url]?file(url):'test');
    }
  });
  let installation;
  listeners.get('install')({waitUntil(promise){installation=promise}});
  await installation;
  assert.ok(cached.includes('/farmer/'));
  assert.ok(cached.length>20);
});
