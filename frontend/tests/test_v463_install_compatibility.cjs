'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),vm=require('node:vm'),fs=require('node:fs'),path=require('node:path');
const read=f=>fs.readFileSync(path.join(__dirname,'..',f),'utf8');
function setup(role, ua, {activation=true,store=new Map(),worker=false}={}){
 const events={},opened=[],requests=[],destinations=[];
 const ui={roleFor:()=>role,names:{[role]:role},open(opts){
   const h={title:{},detail:{},button:{},later:{},secondary:{},showHelp(text){this.help=text},close(){this.closed=true}};
   opened.push({opts,h});return h;
 }};
 const window={DairyAIPrompt:ui,isSecureContext:true,matchMedia:()=>({matches:false}),addEventListener:(k,f)=>events[k]=f};
 const storage={getItem:k=>store.get(k)||null,setItem:(k,v)=>store.set(k,v)};
 let manifest=false;
 const document={head:{querySelector:s=>s.includes('manifest')&&manifest?{href:''}:null,append(){manifest=true}},createElement:()=>({}),body:{},readyState:'complete'};
 const navigator={userAgent:ua,onLine:true,...(worker?{serviceWorker:{register:()=>Promise.reject(new Error('unsupported'))}}:{})};
 vm.runInNewContext(read('pwa-install.js'),{window,navigator,document,location:{pathname:'/'+role+(activation?'/activate':'/'),search:'?invite=1',assign:p=>destinations.push(p)},URLSearchParams,localStorage:storage,sessionStorage:storage,fetch:async(_url,options)=>requests.push(JSON.parse(options.body))});
 let proceeds=0;
 const claim=()=>{proceeds++};
 if(activation)window.DairyAIInstall.activationReady(role,role==='owner'?{code:'ABCD-EFGH-JKLM'}:{link:'https://dairy.example/activate#invite=PRIVATE'},claim);
 return {window,events,opened,requests,proceeds:()=>proceeds,destinations,store};
}
for(const role of ['owner','collector','farmer']){
 for(const [browser,ua,help] of [
  ['older Android','Mozilla/5.0 (Linux; Android 8.1.0) Chrome/87.0.0.0 Mobile Safari/537.36',/Add to Home screen/],
  ['Samsung','Mozilla/5.0 (Linux; Android 10) Chrome/99.0 SamsungBrowser/18.0 Mobile Safari/537.36',/Samsung Internet/],
  ['WhatsApp WebView','Mozilla/5.0 (Linux; Android 9; wv) Version/4.0 Chrome/89.0.0.0',/Open in browser/],
  ['iPhone','Mozilla/5.0 (iPhone; CPU iPhone OS 14_8 like Mac OS X) Version/14.1 Mobile Safari/604.1',/Add to Home Screen/]
 ])test(role+' '+browser+' can continue without native install event',async()=>{
   const v=setup(role,ua),{opts,h}=v.opened[0];
   assert.match(h.button.textContent,/इन्स्टॉल करा/);assert.match(h.help,help);
   assert.equal(h.later.hidden,false);
   await opts.onAction(h);assert.equal(v.proceeds(),0);opts.onDismiss();assert.equal(v.proceeds(),1);assert.equal(h.closed,true);
   v.events.appinstalled();assert.equal(v.opened.length,1);
   if(role==='farmer')assert.doesNotMatch(h.help,/PIN|ABCD-EFGH-JKLM/);
   assert.doesNotMatch(JSON.stringify(v.requests),/PRIVATE|ABCD-EFGH-JKLM/);
 });
 test(role+' native accepted without appinstalled never blocks continuation',async()=>{
   const v=setup(role,'Android 9 Chrome/88.0'),{h,opts}=v.opened[0];
   v.events.beforeinstallprompt({preventDefault(){},prompt:async()=>{},userChoice:Promise.resolve({outcome:'accepted'})});
   assert.match(h.button.textContent,/इन्स्टॉल करा/);
   await opts.onAction(h);assert.match(h.title.textContent,/जोडले जात/);assert.equal(h.later.hidden,false);
   opts.onDismiss();assert.equal(v.proceeds(),1);assert.equal(h.closed,true);
   v.events.appinstalled();assert.equal(v.opened.length,1);
 });
 test(role+' native declined or throws falls back to account start',async()=>{
   for(const error of [false,true]){
     const v=setup(role,'Android 10 Chrome/90.0'),{h,opts}=v.opened[0];
     v.events.beforeinstallprompt({preventDefault(){},prompt:async()=>{if(error)throw Error('not allowed')},userChoice:Promise.resolve({outcome:'dismissed'})});
     await opts.onAction(h);assert.match(h.button.textContent,/इन्स्टॉल करा/);await opts.onAction(h);assert.equal(v.proceeds(),0);opts.onDismiss();assert.equal(v.proceeds(),1);
   }
 });
}
test('dismissal is remembered across browser launches, explicit installation still works',()=>{
 const a=setup('farmer','Android',{activation:false});a.opened[0].opts.onDismiss();
 const b=setup('farmer','Android',{activation:false,store:a.store});assert.equal(b.opened.length,0);
 b.window.DairyAIInstall.show();assert.equal(b.opened.length,1);
});
test('service-worker errors do not block account and diagnostics contain only coarse fields',async()=>{
 const v=setup('farmer','Mozilla/5.0 (Linux; Android 9) Chrome/88.0',{worker:true});
 await Promise.resolve();assert.equal(v.window.DairyAIInstall.diagnostics().service_worker,'failed');
 await v.opened[0].opts.onAction(v.opened[0].h);v.opened[0].opts.onDismiss();assert.equal(v.proceeds(),1);
 assert.equal(v.requests[0].os_major,9);assert.equal(v.requests[0].browser_major,88);assert.equal(v.requests[0].manifest,true);
});
function activationFixture(role,{standalone=false,failOnce=false}={}){
 const requests=[],paths=[],controls={},replies=[];
 let callback,attempt=0;
 const pin={value:'6492',focus(){}},confirm={value:'6492'},button={disabled:false};
 const form={querySelector:q=>({'button':button,'[role=alert]':{},'#d459Pin':pin,'#d459Confirm':confirm}[q]),reset(){}};
 const host={innerHTML:'',querySelector:q=>q==='form'?form:(controls[q]||=( {} ))};
 const window={matchMedia:()=>({matches:standalone}),DairyAIInstall:{activationReady(r,data,cb){callback=cb},suppress(){}},DairyAIRememberedLogin:{remember(){}}};
 const fetch=async(url,options)=>{
   requests.push([url,JSON.parse(options.body)]);
   if(url.endsWith('/prepare'))return {ok:true,json:async()=>({name:'User',dairy_name:'Dairy',...(role==='farmer'?{}:{code:'ABCD-EFGH-JKLM'})})};
   if(failOnce&&attempt++===0)return {ok:false,status:503,json:async()=>({detail:'Unavailable'})};
   return {ok:true,json:async()=>({access_token:'session',role:role.toUpperCase()})};
 };
 vm.runInNewContext(read('install-flow.js'),{window,navigator:{onLine:true},document:{querySelector:()=>host},location:{origin:'https://dairy.example',replace:url=>paths.push(url)},URLSearchParams,sessionStorage:{setItem(){},removeItem(){}},localStorage:{setItem(){},removeItem(){}},fetch});
 return {host,controls,requests,paths,form,activation:window.DairyAIActivation,callback:()=>callback()};
}
test('farmer browser-first claim is retriable and never renders a PIN or code',async()=>{
 const f=activationFixture('farmer',{failOnce:true});
 await f.activation.invitation('farmer','private-invite');assert.doesNotMatch(f.host.innerHTML,/PIN|<input/);
 await f.callback();assert.equal(f.paths.length,0);assert.equal(f.controls['[role=alert]'].hidden,false);
 await f.controls['#d463Continue'].onclick();assert.deepEqual(f.paths,['/farmer/?welcome=1']);
 assert.deepEqual(f.requests.map(r=>r[0]),['/api/auth/install/farmer/prepare','/api/auth/install/farmer/claim','/api/auth/install/farmer/claim']);
});
for(const role of ['owner','collector'])test(role+' browser continuation still requires a PIN and validated handoff',async()=>{
 const f=activationFixture(role);await f.activation.invitation(role,'private-invite');if(role==='collector')f.callback();
 assert.match(f.host.innerHTML,/नवीन PIN/);await f.form.onsubmit({preventDefault(){}});
 assert.deepEqual(f.requests[1],['/api/auth/install/'+role+'/activate',{code:'ABCD-EFGH-JKLM',pin:'6492',confirm_pin:'6492'}]);
 assert.deepEqual(f.paths,['/'+role+'/?welcome=1']);
});
test('older browser-mode farmer shortcut claims existing secure handoff without PIN',async()=>{
 const f=activationFixture('farmer');
 assert.equal(await f.activation.check(f.host,'farmer'),true);
 assert.deepEqual(f.requests,[['/api/auth/install/farmer/claim',{}]]);
 assert.deepEqual(f.paths,['/farmer/?welcome=1']);
});
test('farmer legacy query and private fragment both activate, empty installed shortcut opens home',()=>{
 for(const [search,hash,expected] of [['?invite=oldsecret','','oldsecret'],['?invite=1','#invite=newsecret','newsecret'],['','','']]){
  const paths=[],received=[];
  vm.runInNewContext(read('onboarding/join.js'),{window:{DairyAIActivation:{invitation:(role,invite)=>received.push(invite)}},URLSearchParams,location:{pathname:'/farmer/activate',search,hash,replace:p=>paths.push(p)}});
  if(expected)assert.deepEqual(received,[expected]);else assert.deepEqual(paths,['/farmer/']);
 }
});
test('temporary verified farmer handoff failure can be retried automatically in the same launch',async()=>{
 const f=activationFixture('farmer',{failOnce:true});
 await assert.rejects(f.activation.check(f.host,'farmer'),/Unavailable/);
 assert.equal(await f.activation.check(f.host,'farmer'),true);
 assert.deepEqual(f.requests,[['/api/auth/install/farmer/claim',{}],['/api/auth/install/farmer/claim',{}]]);
 assert.deepEqual(f.paths,['/farmer/?welcome=1']);
});

test('installed owner and browser owner both use verified handoff directly, never installation modal',async()=>{
 for(const standalone of [false,true]){
  const f=activationFixture('owner',{standalone});
  await f.activation.invitation('owner','private-invite');
  assert.match(f.host.innerHTML,/नवीन PIN/);
  assert.doesNotMatch(f.host.innerHTML,/d459Install|d463Continue/);
  await f.form.onsubmit({preventDefault(){}});
  assert.deepEqual(f.requests[1],['/api/auth/install/owner/activate',{code:'ABCD-EFGH-JKLM',pin:'6492',confirm_pin:'6492'}]);
  assert.deepEqual(f.paths,['/owner/?welcome=1']);
 }
});

for(const role of ['owner','collector','farmer'])test(role+' v542 suppression is not a permanent install choice; direct login reoffers exactly once',()=>{
 const old=new Map([['dairyai-install-choice-v463-'+role,'later']]);
 const v=setup(role,'Windows NT 10.0 Chrome/131.0',{activation:false,store:old});
 assert.equal(v.opened.length,1);
 v.window.DairyAIInstall.suppress();
 assert.equal(old.has('dairyai-install-choice-v543-'+role),false);
 v.window.DairyAIInstall.ready();assert.equal(v.opened.length,2);
 v.opened[1].opts.onDismiss();assert.equal(old.get('dairyai-install-choice-v543-'+role),'later');
 v.window.DairyAIInstall.ready();assert.equal(v.opened.length,2);
 assert.match(v.window.DairyAIInstall.entryMarkup(),/data-dai-install-entry/);
 v.window.DairyAIInstall.show();assert.equal(v.opened.length,3);
});
