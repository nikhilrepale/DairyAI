const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

test('farmer activation uses the existing user tap to ask Android notification permission',async()=>{
  const source=read('frontend/onboarding/join.js');
  let activationHandler,permissionRequested=0,redirected='';
  const eventLog=[];
  const nodes=new Map();
  const el=id=>{
    if(!nodes.has(id))nodes.set(id,{hidden:false,style:{},dataset:{},addEventListener(name,handler){
      if(id==='claimLink'&&name==='click')activationHandler=handler;
    }});
    return nodes.get(id);
  };
  const store=new Map();
  const context={
    URLSearchParams,Promise,setTimeout,clearTimeout,
    location:{search:'?invite=test-invite',replace(url){redirected=url}},
    history:{replaceState(){}},
    window:{isSecureContext:true,Notification:null},
    Notification:{permission:'default',requestPermission(){permissionRequested++;eventLog.push('permission');return Promise.resolve('granted')}},
    localStorage:{removeItem(){}},sessionStorage:{removeItem(){},setItem(key,value){store.set(key,value)}},
    navigator:{},
    document:{getElementById:el},
    fetch:async(url)=>{
      if(url.startsWith('/api/v3/onboarding/invite/preview'))return {
        ok:true,json:async()=>({farmer_name:'Farmer',dairy:'Demo',magic_link_activation:true})
      };
      eventLog.push('activate');
      return {ok:true,json:async()=>({access_token:'fake-test-token'})};
    }
  };
  context.window.Notification=context.Notification;
  vm.runInNewContext(source,context);
  await Promise.resolve();await Promise.resolve();
  await activationHandler({currentTarget:el('claimLink')});
  assert.equal(permissionRequested,1);
  assert.deepEqual(eventLog,['permission','activate']);
  assert.equal(redirected,'/farmer/?welcome=1');
  assert.equal(store.get('dairyai-farmer-token'),'fake-test-token');
});

test('activation still succeeds when notification API is unavailable',async()=>{
  const source=read('frontend/onboarding/join.js');
  const els=new Map();let activate,redirected='';
  const el=id=>{if(!els.has(id))els.set(id,{dataset:{},style:{},addEventListener(_type,fn){if(id==='claimLink')activate=fn}});return els.get(id)};
  const context={URLSearchParams,Promise,setTimeout,clearTimeout,
    location:{search:'?invite=abc',replace(url){redirected=url}},history:{replaceState(){}},
    window:{isSecureContext:true},navigator:{},document:{getElementById:el},
    localStorage:{removeItem(){}},sessionStorage:{setItem(){},removeItem(){}},fetch:async(url)=>({ok:true,json:async()=>
      url.includes('/invite/preview')?{farmer_name:'F',dairy:'D',magic_link_activation:true}:{access_token:'token'}})};
  vm.runInNewContext(source,context);
  await Promise.resolve();await Promise.resolve();
  await activate({currentTarget:el('claimLink')});
  assert.equal(redirected,'/farmer/?welcome=1');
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
