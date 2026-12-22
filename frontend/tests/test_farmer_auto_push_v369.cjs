const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

async function activateWithNotification(available) {
  const log=[],store=new Map();let destination='';
  const error={hidden:true},button={disabled:false},pin={value:'6492',focus(){}},confirm={value:'6492'};
  const form={querySelector(q){return ({'[role=alert]':error,button,'#d459Pin':pin,'#d459Confirm':confirm})[q]},reset(){}};
  const host={querySelector(q){return q==='form'?form:{}}};
  const notification={permission:'default',requestPermission(){log.push('permission');return Promise.resolve('granted')}};
  const window={isSecureContext:true,Notification:available?notification:undefined};
  vm.runInNewContext(read('frontend/install-flow.js'),{window,Notification:notification,
    navigator:{},location:{replace(url){destination=url}},sessionStorage:{setItem(k,v){store.set(k,v)},removeItem(){}},
    localStorage:{setItem(){},removeItem(){}},fetch:async url=>{assert.equal(url,'/api/auth/install/farmer/activate');log.push('activate');return {ok:true,json:async()=>({access_token:'test-token'})}}});
  window.DairyAIActivation.pinForm(host,'farmer',{name:'Farmer'},'TEST-CODE');
  await form.onsubmit({preventDefault(){}});
  assert.equal(destination,'/farmer/?welcome=1');assert.equal(store.get('dairyai-farmer-token'),'test-token');return log;
}
test('farmer activation requests notification permission on the actual PIN submission gesture',async()=>{
  assert.deepEqual(await activateWithNotification(true),['permission','activate']);
});
test('activation still succeeds when notification API is unavailable',async()=>{
  assert.deepEqual(await activateWithNotification(false),['activate']);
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
  const listeners=new Map(),cached=[];
  const worker={addEventListener(name,callback){listeners.set(name,callback)}};
  vm.runInNewContext(read('frontend/service-worker.js'),{
    self:worker,Promise,console:{warn(){}},
    caches:{open:async()=>({put:async(url)=>cached.push(url)})},
    fetch:async(url)=>{
      if(url==='/icons/icon-512.png')throw Error('optional offline asset unavailable');
      return {ok:true};
    }
  });
  let installation;
  listeners.get('install')({waitUntil(promise){installation=promise}});
  await installation;
  assert.ok(cached.includes('/farmer/'));
  assert.ok(cached.length>20);
});
