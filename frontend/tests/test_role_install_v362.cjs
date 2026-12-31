'use strict';
const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const read=name=>fs.readFileSync(path.resolve(__dirname,'..',name),'utf8');

test('all three install manifests have stable, distinct IDs and disjoint launch scopes',()=>{
  const entries=[
    ['manifest.json','/owner/','/'],
    ['ecosystem/collector-manifest.json','/collector/','/ecosystem/collector.html'],
    ['ecosystem/farmer-manifest.json','/farmer/','/ecosystem/farmer.html']
  ];
  const manifests=entries.map(([file,scope,id])=>{
    const m=JSON.parse(read(file));
    assert.equal(m.id,id);
    assert.equal(m.scope,scope);
    assert.equal(m.start_url,scope);
    assert.equal(m.display,'standalone');
    assert.ok(m.icons.some(x=>x.sizes==='192x192'));
    assert.ok(m.icons.some(x=>x.sizes==='512x512'));
    return m;
  });
  assert.equal(new Set(manifests.map(m=>m.id)).size,3);
  assert.equal(new Set(manifests.map(m=>m.scope)).size,3);
  const [owner,collector,farmer]=['index.html','ecosystem/collector.html','ecosystem/farmer.html'].map(read);
  assert.match(owner,/href="\/owner\/manifest\.webmanifest"/);
  assert.match(collector,/href="\/collector\/manifest\.webmanifest"/);
  assert.match(farmer,/href="\/farmer\/manifest\.webmanifest"/);
  assert.match(collector,/<base href="\/ecosystem\/">/);
  assert.match(farmer,/<base href="\/ecosystem\/">/);
  for(const html of [owner,collector,farmer])assert.match(html,asset('pwa-install.js'));
});

function installPage(pathname,options={}){
  const handlers={},store=new Map(),created=[];
  const element=tag=>{
    const listeners={};
    return {tag,children:[],dataset:{},style:{},hidden:false,
      setAttribute(){},addEventListener:(event,fn)=>{listeners[event]=fn;},
      trigger:(name)=>listeners[name]?.(),
      append(...items){this.children.push(...items);},
      querySelector(selector){return selector==='[data-pwa-install]'?this.children.find(x=>x.dataset?.pwaInstall==='1'):null;},
      showModal(){this.open=true;},close(){this.open=false;},
      remove(){this.removed=true;}};
  };
  const body={append(el){created.push(el);}};
  const document={readyState:'complete',body,head:{querySelector:()=>null,append(){}},createElement:element,addEventListener(){}};
  const pathnameOnly=pathname.split('?')[0];
  const location={pathname:pathnameOnly,search:pathname.includes('?')?'?'+pathname.split('?')[1]:'',
    origin:'https://dairy.example',assign(value){this.navigated=value;}};
  const window={isSecureContext:true,matchMedia:()=>({matches:!!options.standalone}),
    addEventListener:(name,handler)=>{handlers[name]=handler;}};
  const localStorage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v),removeItem:k=>store.delete(k)};
  const ctx=vm.createContext({document,window,location,localStorage,sessionStorage:localStorage,navigator:{
    userAgent:options.userAgent||'Mozilla/5.0 (Windows NT 10.0)',standalone:false},URL,URLSearchParams});
  vm.runInContext(read('ecosystem/pwa-dialog.js'),ctx);
  vm.runInContext(read('pwa-install.js'),ctx);
  return {handlers,created,location,window,store};
}

test('owner install button calls browser install prompt from user action',async()=>{
  const view=installPage('/owner/?welcome=1');
  assert.equal(view.created.length,0);
  view.window.DairyAIInstall.ready();
  assert.equal(view.created.length,1);
  let prevented=false,prompted=false;
  view.handlers.beforeinstallprompt({preventDefault(){prevented=true;},
    async prompt(){prompted=true;},userChoice:Promise.resolve({outcome:'accepted'})});
  assert.equal(prevented,true);
  const button=view.created[0].querySelector('[data-pwa-install]');
  assert.ok(button);
  button.trigger('click');
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(prompted,true);
  assert.notEqual(view.created[0].removed,true);
  view.handlers.appinstalled();assert.ok(view.created[0].children.some(x=>String(x.textContent).includes('यशस्वीपणे')));
});

test('legacy app points to its own canonical install URL',()=>{
  const view=installPage('/ecosystem/collector.html?dairy_code=DC1');
  assert.equal(view.created.length,1);
  view.created[0].querySelector('[data-pwa-install]').trigger('click');
  assert.match(view.location.navigated,/^\/collector\/\?install=1&dairy_code=DC1$/);
});

test('installed app receives no duplicate banner',()=>{
  assert.equal(installPage('/farmer/',{standalone:true}).created.length,0);
});

test('collector and farmer tokens do not share the owner integration key',()=>{
  assert.match(read('ecosystem/collector-fast.js'),/dairyai-collector-token/);
  assert.match(read('ecosystem/app.js'),/dairyai-farmer-token/);
  assert.doesNotMatch(read('ecosystem/collector-fast.js'),/dairyai-v3-token/);
  assert.doesNotMatch(read('ecosystem/app.js'),/dairyai-v3-token/);
});

test('first visit farmer and collector always see an install action, even without a native prompt',()=>{
 for(const role of ['farmer','collector']){
  const v=installPage('/'+role+'/');
  assert.equal(v.created.length,1);
  const dialog=v.created[0];assert.equal(dialog.tag,'dialog');
  dialog.querySelector('[data-pwa-install]').trigger('click');
  assert.ok(dialog.children.some(n=>String(n.textContent).includes('Install')));
 }
});
test('iPhone gets Safari instructions instead of a missing native prompt',()=>{
 const v=installPage('/farmer/',{userAgent:'iPhone'});
 assert.equal(v.created.length,1);
 assert.ok(v.created[0].children.some(el=>String(el.textContent).includes('Add to Home Screen')));
});
test('private activation only prompts after verified role/account information',()=>{
 const v=installPage('/farmer/activate?invite=test');
 assert.equal(v.created.length,0);
 v.window.DairyAIInstall.activationReady('farmer');
 assert.equal(v.created.length,1);
});
