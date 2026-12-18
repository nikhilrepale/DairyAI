const {release,asset}=require('./release_contract.js');
const test=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const vm=require('node:vm');
const root=path.resolve(__dirname,'../..');
const read=file=>fs.readFileSync(path.join(root,file),'utf8');

test('WhatsApp onboarding can hand off only account identity to PIN login',()=>{
  const values=new Map(), history=[];
  const window={localStorage:{getItem:k=>values.get(k)||null,setItem:(k,v)=>values.set(k,v),removeItem:k=>values.delete(k)},
    location:{hash:'',pathname:'/owner/',search:'?welcome=1'},history:{replaceState(...args){history.push(args)}}};
  vm.runInNewContext(read('frontend/remembered-login.js'),{window,URLSearchParams});
  const helper=window.DairyAIRememberedLogin;
  const fragment=helper.handoff('owner',{identifier:'9876543210',dairy_code:'DC1',dairy_name:'चाचणी',display_name:'सरिका',pin:'4826',access_token:'secret'});
  assert.ok(fragment.startsWith('dairyai_account='));
  assert.ok(!fragment.includes('4826')&&!fragment.includes('secret'));
  window.location.hash='#'+fragment;
  const saved=helper.consumeHandoff('owner');
  assert.equal(saved.identifier,'9876543210');
  assert.equal(saved.dairy_code,'DC1');
  assert.equal(history.length,1);
  assert.equal(helper.get('collector'),null);
  assert.ok(![...values.values()].join('').includes('4826'));
  window.location.hash='#'+helper.handoff('collector',{identifier:'9876543210',dairy_code:'OTHER'});
  assert.equal(helper.consumeHandoff('owner'),null,'a collector hint must not override owner');
  assert.equal(helper.get('owner').dairy_code,'DC1');
});

test('owner PIN-only screen is restored from both activation and existing login sessions',()=>{
  const owner=read('frontend/app.js'),auth=read('backend/app/routes/auth.py');
  const activation=read('frontend/onboarding/staff.js'),html=read('frontend/index.html');
  assert.match(owner,/consumeHandoff\('owner'\)/);
  assert.match(owner,/DairyAIRememberedLogin\?\.get\('owner'\)/);
  assert.match(owner,/user\.phone\|\|user\.email/);
  assert.match(owner,/quickLogin\?'':input\('identifier'/);
  assert.match(owner,/quickLogin\?'':input\('loginDairy'/);
  assert.match(owner,/ownerQuickLogin/);
  assert.match(auth,/"phone": context\.user\.phone, "email": context\.user\.email/);
  assert.match(activation,/destination\.hash=identity/);
  assert.match(activation,/staffLoginLink'\);link\.href=destination\.pathname\+destination\.search\+destination\.hash/);
  assert.match(activation,/staffInstallLink'\)\.href=destination\.pathname\+destination\.search\+destination\.hash/);
  assert.match(html,asset('app.js'));
});

test('owner return screen actually renders one PIN field with a remembered device',()=>{
  const elements=new Map();
  const el=selector=>{
    if(!elements.has(selector))elements.set(selector,{
      innerHTML:'',hidden:false,focus(){},addEventListener(){},querySelector(){return null}
    });
    return elements.get(selector);
  };
  const context={document:{querySelector:el,querySelectorAll:()=>[],
      addEventListener(){}},window:{matchMedia:()=>({matches:true}),addEventListener(){},
      DairyAIRememberedLogin:{consumeHandoff(){},get:()=>({identifier:'9876543210',dairy_code:'DC1',
        dairy_name:'चाचणी',display_name:'सरिका'}),hint:()=> '98••••3210'}},
    sessionStorage:{getItem:()=>null},localStorage:{getItem:()=>null},
    Intl,Date,URLSearchParams,location:{search:'',protocol:'https:',hostname:'example.test'},
    navigator:{},crypto:{},setTimeout,clearTimeout};
  vm.runInNewContext(read('frontend/app.js'),context);
  const rendered=el('#auth').innerHTML;
  assert.match(rendered,/तुमचा PIN टाका/);
  assert.match(rendered,/id="password"/);
  assert.doesNotMatch(rendered,/id="identifier"/);
  assert.doesNotMatch(rendered,/id="loginDairy"/);
  assert.match(rendered,/खाते बदलायचे आहे/);
});

test('desktop sidebar and inner workspace tabs respond to arrows and Enter',()=>{
  const listeners=new Map(),focused=[],clicked=[];
  const element=(id, attributes={}, dataset={})=>({
    id,dataset,disabled:false,classList:{contains:name=>name==='active'&&id==='home'},
    matches:selector=>selector==='button',getClientRects:()=>[{}],
    getAttribute:name=>attributes[name]||null,hasAttribute:name=>!!attributes[name],
    closest:selector=>selector.includes('#sideNav')?(id==='home'||id==='feed'?{id:'sideNav'}:null):
      selector.includes('#view')?(id==='stock'||id==='sales'?tabGroup:null):null,
    focus(){focused.push(id)},click(){clicked.push(id)}
  });
  const home=element('home',{}, {page:'home'}),feed=element('feed',{}, {page:'feed'});
  const stock=element('stock',{}, {action:'feedTab',value:'stock'});
  const sales=element('sales',{'aria-selected':'true'}, {action:'feedTab',value:'sales'});
  const tabGroup={querySelectorAll:()=>[stock,sales],contains:node=>node===stock||node===sales,getClientRects:()=>[{}]};
  const document={body:{},addEventListener:(event,fn)=>listeners.set(event,fn),
    querySelector:selector=>selector==='dialog[open]'?null:null,
    querySelectorAll:selector=>selector==='#sideNav button'?[home,feed]:
      selector==='#view [role="tablist"],#view .tabs'?[tabGroup]:[]};
  vm.runInNewContext(read('frontend/owner-keyboard-navigation.js'),{
    document,window:{matchMedia:()=>({matches:true})},MutationObserver:class{observe(){}}
  });
  const send=(target,key)=>{let prevented=false;listeners.get('keydown')({target,key,
    defaultPrevented:false,isComposing:false,ctrlKey:false,metaKey:false,altKey:false,shiftKey:false,
    preventDefault(){prevented=true;}});return prevented};
  assert.equal(send(home,'ArrowDown'),true);
  assert.equal(focused.at(-1),'feed');
  assert.equal(send(feed,'Enter'),true);
  assert.equal(clicked.at(-1),'feed');
  assert.equal(send(feed,'ArrowRight'),true);
  assert.equal(focused.at(-1),'sales');
  assert.equal(send(sales,'ArrowLeft'),true);
  assert.equal(clicked.at(-1),'stock');
  assert.equal(send(stock,'ArrowUp'),true);
  assert.equal(focused.at(-1),'home');
});

test('Marathi names produce local suggestions and corrected forms without network access',()=>{
  const storage=new Map();
  const window={};
  vm.runInNewContext(read('frontend/ecosystem/marathi-typing.js'),{
    window,localStorage:{getItem:key=>storage.get(key)||null,setItem:(key,val)=>storage.set(key,val)}
  });
  const mr=window.DairyMarathiTyping;
  assert.equal(mr.transliterate('Sarika Repale'),'सारिका रेपाळे');
  assert.equal(mr.transliterate('Saarika Nimghare'),'सारिका निमघरे');
  assert.equal(mr.transliterate('Sarika 12'),'सारिका 12');
  assert.ok(mr.suggest('sari').some(x=>x.marathi==='सारिका'));
  assert.equal(mr.learn('Sarik', 'सारिका'),true);
  assert.equal(mr.wordToMarathi('Sarik'),'सारिका');
  assert.ok([...storage.values()].join('').includes('सारिका'));
});

test('V371 service worker caches new assets and exposes updated version',()=>{
  assert.match(read('frontend/service-worker.js'),new RegExp('dairyai-shell-v'+release+'-'));
  assert.match(read('frontend/service-worker.js'),/"\/owner-keyboard-navigation\.js"/);
  assert.match(read('frontend/pwa-update.js'),new RegExp("RELEASE='"+release+"'"));
  assert.match(read('backend/app/main.py'),/'pwa_release': RELEASE/);
});
